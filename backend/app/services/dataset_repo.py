"""Persist / load Datasets and derived stops. The only module that maps rows ↔ records."""
from __future__ import annotations

from typing import Iterable

from sqlalchemy import delete, select, tuple_
from sqlalchemy.orm import Session

from app.db.models import (
    RAW_TABLE_MODELS,
    CycleRow,
    MasterDecisionRow,
    MessageRow,
    NoteRow,
    PlannedBreakRow,
    QualityRow,
    ShiftRow,
    StateRow,
    StopRow,
)
from app.domain.matcher import MatchedStop
from app.domain.records import (
    TABLE_NAMES,
    BreakRec,
    CycleRec,
    Dataset,
    MachineState,
    MessageRec,
    NoteRec,
    QualityRec,
    QualityScope,
    ShiftKey,
    ShiftRec,
    StateRec,
)


def _key_filter(model, keys: Iterable[ShiftKey]):
    pairs = [(k.machine_id, k.shift_id) for k in keys]
    return tuple_(model.machine_id, model.shift_id).in_(pairs)


def _select(session: Session, model, keys: list[ShiftKey] | None):
    stmt = select(model)
    if keys is not None:
        stmt = stmt.where(_key_filter(model, keys))
    return session.scalars(stmt).all()


def _k(row) -> ShiftKey:
    return ShiftKey(row.machine_id, row.shift_id)


def list_shift_keys(session: Session) -> list[ShiftKey]:
    rows = session.execute(select(ShiftRow.machine_id, ShiftRow.shift_id)).all()
    return sorted(ShiftKey(m, s) for m, s in rows)


def load_dataset(session: Session, keys: Iterable[ShiftKey] | None = None) -> Dataset:
    keys = list(keys) if keys is not None else None
    ds = Dataset(present=set(TABLE_NAMES))
    ds.shifts = [
        ShiftRec(_k(r), r.product, r.start_ts, r.end_ts, r.planned_seconds, r.ideal_cycle_s,
                 r.active_cavities, r.target_good)
        for r in _select(session, ShiftRow, keys)
    ]
    ds.planned_breaks = [BreakRec(_k(r), r.start_ts, r.end_ts) for r in _select(session, PlannedBreakRow, keys)]
    ds.states = [
        StateRec(_k(r), r.record_id, r.start_ts, r.end_ts, MachineState(r.state))
        for r in _select(session, StateRow, keys)
    ]
    ds.messages = [MessageRec(_k(r), r.record_id, r.ts, r.message) for r in _select(session, MessageRow, keys)]
    ds.notes = [NoteRec(_k(r), r.record_id, r.start_ts, r.end_ts, r.comment) for r in _select(session, NoteRow, keys)]
    ds.cycles = [
        CycleRec(_k(r), r.cycle_no, r.end_ts, r.duration_s, r.produced) for r in _select(session, CycleRow, keys)
    ]
    ds.quality = [
        QualityRec(_k(r), QualityScope(r.scope), r.produced, r.rejected) for r in _select(session, QualityRow, keys)
    ]
    return ds


def _to_row(name: str, rec) -> dict:
    base = {"machine_id": rec.key.machine_id, "shift_id": rec.key.shift_id}
    match name:
        case "shifts":
            return base | dict(product=rec.product, start_ts=rec.start, end_ts=rec.end,
                               planned_seconds=rec.planned_seconds, ideal_cycle_s=rec.ideal_cycle_s,
                               active_cavities=rec.active_cavities, target_good=rec.target_good)
        case "planned_breaks":
            return base | dict(start_ts=rec.start, end_ts=rec.end)
        case "states":
            return base | dict(record_id=rec.record_id, start_ts=rec.start, end_ts=rec.end, state=str(rec.state))
        case "messages":
            return base | dict(record_id=rec.record_id, ts=rec.time, message=rec.text)
        case "notes":
            return base | dict(record_id=rec.record_id, start_ts=rec.start, end_ts=rec.end, comment=rec.comment)
        case "cycles":
            return base | dict(cycle_no=rec.cycle_no, end_ts=rec.end, duration_s=rec.duration_s,
                               produced=rec.produced)
        case "quality":
            return base | dict(scope=str(rec.scope), produced=rec.produced, rejected=rec.rejected)
    raise ValueError(name)


def replace_raw(session: Session, ds: Dataset, keys: set[ShiftKey]) -> None:
    """Delete-then-insert every raw table for `keys` — idempotent and removes stale rows."""
    if not keys:
        return
    scoped = ds.filter_keys(keys)
    for name in TABLE_NAMES:
        model = RAW_TABLE_MODELS[name]
        session.execute(delete(model).where(_key_filter(model, keys)))
        rows = [_to_row(name, rec) for rec in scoped.table(name)]
        if rows:
            session.execute(model.__table__.insert(), rows)


def replace_stops(session: Session, key: ShiftKey, stops: list[MatchedStop]) -> None:
    session.execute(delete(StopRow).where(_key_filter(StopRow, [key])))
    session.add_all(
        StopRow(
            machine_id=key.machine_id,
            shift_id=key.shift_id,
            state_record_id=stop.record_id,
            start_ts=stop.start,
            end_ts=stop.end,
            duration_s=stop.duration_s,
            message_ids=[m.record_id for m in stop.messages],
            note_ids=[n.record_id for n in stop.notes],
            match_status=str(stop.status),
        )
        for stop in stops
    )


def orphan_decisions(session: Session, keys: set[ShiftKey]) -> list[str]:
    """Master decisions whose STOP no longer exists after an import."""
    if not keys:
        return []
    keys_list = list(keys)
    stops = {(r.machine_id, r.shift_id, r.state_record_id) for r in _select(session, StopRow, keys_list)}
    return sorted(
        f"{d.machine_id}/{d.shift_id}/{d.state_record_id}"
        for d in _select(session, MasterDecisionRow, keys_list)
        if (d.machine_id, d.shift_id, d.state_record_id) not in stops
    )
