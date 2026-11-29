"""Convert a Dataset (CSV or DB rows) into the canonical, totally ordered event stream."""
from __future__ import annotations

from app.domain.errors import DomainError
from app.domain.events import (
    BreakScheduled,
    CycleCompleted,
    DomainEvent,
    MessageReceived,
    NoteAdded,
    QualityReported,
    ShiftClosed,
    ShiftOpened,
    StateEnded,
    StateStarted,
)
from app.domain.records import Dataset


def dataset_to_events(ds: Dataset) -> list[DomainEvent]:
    shifts = {s.key: s for s in ds.shifts}
    for key in ds.keys():
        if key not in shifts:
            raise DomainError(f"no shifts.csv row for {key}")

    events: list[DomainEvent] = []
    seq = 0

    def add(event_cls, **kwargs) -> None:
        nonlocal seq
        events.append(event_cls(seq=seq, **kwargs))
        seq += 1

    for shift in ds.shifts:
        add(ShiftOpened, ts=shift.start, key=shift.key, shift=shift)
    for brk in ds.planned_breaks:
        add(BreakScheduled, ts=shifts[brk.key].start, key=brk.key, brk=brk)
    for st in ds.states:
        add(StateStarted, ts=st.start, key=st.key, record_id=st.record_id, state=st.state)
        add(StateEnded, ts=st.end, key=st.key, record_id=st.record_id)
    for cycle in ds.cycles:
        add(CycleCompleted, ts=cycle.end, key=cycle.key, cycle=cycle)
    for msg in ds.messages:
        add(MessageReceived, ts=msg.time, key=msg.key, message=msg)
    for note in ds.notes:
        add(NoteAdded, ts=note.end, key=note.key, note=note)
    for q in ds.quality:
        add(QualityReported, ts=shifts[q.key].end, key=q.key, quality=q)
    for shift in ds.shifts:
        add(ShiftClosed, ts=shift.end, key=shift.key)

    events.sort(key=lambda e: e.sort_key)
    return events
