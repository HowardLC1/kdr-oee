"""CSV schema validation, event ordering and interval boundary rules."""
from __future__ import annotations

from app.domain.events import CycleCompleted, StateEnded, StateStarted
from app.domain.matcher import match_stops
from app.engine.engine import EventEngine
from app.engine.ordering import dataset_to_events
from app.ingest.csv_reader import read_files
from app.ingest.validate import check_consistency, check_duplicates

from .conftest import at

SHIFT = (
    "﻿machine_id,shift_id,product,start,end,planned_seconds,ideal_cycle_s,active_cavities,target_good\n"
    "M1,X1,Деталь,2026-11-01T08:00:00+05:00,2026-11-01T09:00:00+05:00,3600,30,2,200\n"
)
STATES = (
    "machine_id,shift_id,record_id,start,end,state\n"
    "M1,X1,R0,2026-11-01T08:00:00+05:00,2026-11-01T08:30:00+05:00,RUN\n"
    "M1,X1,D0,2026-11-01T08:30:00+05:00,2026-11-01T08:40:00+05:00,STOP\n"
    "M1,X1,R1,2026-11-01T08:40:00+05:00,2026-11-01T09:00:00+05:00,RUN\n"
)
MESSAGES = (
    "machine_id,shift_id,record_id,time,message\n"
    "M1,X1,A0,2026-11-01T08:30:07+05:00,inside\n"
    "M1,X1,A1,2026-11-01T08:40:00+05:00,exactly at end\n"
)
NOTES = (
    "machine_id,shift_id,record_id,start,end,comment\n"
    "M1,X1,N0,2026-11-01T08:25:00+05:00,2026-11-01T08:31:00+05:00,partial overlap\n"
    "M1,X1,N1,2026-11-01T08:40:00+05:00,2026-11-01T08:45:00+05:00,touches end only\n"
)


def _files(**overrides):
    base = {"shifts.csv": SHIFT, "states.csv": STATES, "messages.csv": MESSAGES, "notes.csv": NOTES}
    base.update(overrides)
    return {k: v.encode("utf-8") for k, v in base.items()}


def test_bom_and_parse():
    ds, issues = read_files(_files())
    assert not issues
    assert ds.shifts[0].product == "Деталь"
    assert ds.shifts[0].start.utcoffset().total_seconds() == 5 * 3600
    assert ds.present == {"shifts", "states", "messages", "notes"}


def test_missing_column_is_error():
    bad = "machine_id,shift_id,record_id,start,state\nM1,X1,R0,2026-11-01T08:00:00+05:00,RUN\n"
    _, issues = read_files(_files(**{"states.csv": bad}))
    assert any(i.level == "error" and "end" in i.message for i in issues)


def test_naive_datetime_and_bad_state_are_errors():
    bad = (
        "machine_id,shift_id,record_id,start,end,state\n"
        "M1,X1,R0,2026-11-01T08:00:00,2026-11-01T08:30:00+05:00,RUN\n"
        "M1,X1,R1,2026-11-01T08:30:00+05:00,2026-11-01T09:00:00+05:00,IDLE\n"
    )
    _, issues = read_files(_files(**{"states.csv": bad}))
    assert [i.line for i in issues if i.level == "error"] == [2, 3]


def test_extra_column_and_unknown_file_are_warnings():
    extra = STATES.replace("state\n", "state,extra\n", 1).replace(",RUN\n", ",RUN,x\n").replace(",STOP\n", ",STOP,x\n")
    _, issues = read_files(_files(**{"states.csv": extra, "readme.csv": "a\n1\n"}))
    assert issues and all(i.level == "warning" for i in issues)


def test_duplicates_and_missing_shift():
    dup = STATES + "M1,X1,R0,2026-11-01T08:00:00+05:00,2026-11-01T08:30:00+05:00,RUN\n"
    ds, _ = read_files(_files(**{"states.csv": dup}))
    assert any("дубликат" in i.message for i in check_duplicates(ds))
    ds2, _ = read_files(_files(**{"shifts.csv": SHIFT.replace("X1", "X2")}))
    assert any("нет сменного задания" in i.message for i in check_consistency(ds2))


def test_event_order_at_same_timestamp(dataset):
    events = [e for e in dataset_to_events(dataset) if e.key.shift_id == "S01" and e.ts == at(1, 9, 40)]
    kinds = [type(e) for e in events]
    assert kinds == [CycleCompleted, StateEnded, StateStarted]


def test_half_open_boundaries():
    ds, _ = read_files(_files())
    engine = EventEngine()
    engine.apply_all(dataset_to_events(ds))
    (stop,) = match_stops(engine.get(ds.shifts[0].key))
    assert [m.record_id for m in stop.messages] == ["A0"]  # message at end is excluded
    assert [n.record_id for n in stop.notes] == ["N0"]  # note touching only the end is excluded
