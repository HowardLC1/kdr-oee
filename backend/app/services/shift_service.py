"""Read-side service: rebuilds aggregates from the DB through the same event pipeline."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.domain.aggregate import ShiftAggregate
from app.domain.cycles import CycleStats, analyze_cycles
from app.domain.matcher import MatchedStop, match_stops
from app.domain.oee import OEEResult, compute_oee
from app.domain.records import BreakRec, MachineState, MessageRec, NoteRec, ShiftKey, ShiftRec
from app.engine.engine import EventEngine
from app.engine.ordering import dataset_to_events
from app.services import dataset_repo


@dataclass(frozen=True, slots=True)
class ShiftListItem:
    key: ShiftKey
    product: str
    start: datetime
    end: datetime
    target_good: int
    good: int | None
    underrun: int | None
    oee: float | None
    stop_min: float
    preliminary: bool


@dataclass(frozen=True, slots=True)
class ShiftSummary:
    shift: ShiftRec
    oee: OEEResult
    cycles: CycleStats
    stops_count: int


@dataclass(frozen=True, slots=True)
class TimelineInterval:
    record_id: str
    state: MachineState
    start: datetime
    end: datetime | None


@dataclass(frozen=True, slots=True)
class Timeline:
    key: ShiftKey
    start: datetime
    end: datetime
    intervals: tuple[TimelineInterval, ...]
    breaks: tuple[BreakRec, ...]
    messages: tuple[MessageRec, ...]
    notes: tuple[NoteRec, ...]


@dataclass(frozen=True, slots=True)
class CyclePoint:
    cycle_no: int
    end: datetime
    duration_s: float
    produced: int


@dataclass(frozen=True, slots=True)
class CyclesView:
    key: ShiftKey
    ideal_cycle_s: float
    points: tuple[CyclePoint, ...]
    stats: CycleStats


def load_aggregates(session: Session, keys: list[ShiftKey] | None = None) -> EventEngine:
    engine = EventEngine()
    engine.apply_all(dataset_to_events(dataset_repo.load_dataset(session, keys)))
    return engine


def load_aggregate(session: Session, key: ShiftKey) -> ShiftAggregate | None:
    return load_aggregates(session, [key]).get(key)


def _cycle_stats(agg: ShiftAggregate) -> CycleStats:
    return analyze_cycles(agg.cycles, agg.shift.ideal_cycle_s, agg.shift.active_cavities)


def list_shifts(session: Session) -> list[ShiftListItem]:
    engine = load_aggregates(session)
    items = []
    ordered = sorted(engine.keys(), key=lambda k: (engine.get(k).shift.start, k.shift_id))
    for key in ordered:
        agg = engine.get(key)
        assert agg is not None
        res = compute_oee(agg)
        items.append(
            ShiftListItem(
                key=key,
                product=agg.shift.product,
                start=agg.shift.start,
                end=agg.shift.end,
                target_good=agg.shift.target_good,
                good=res.output.good_pcs,
                underrun=res.plan.underrun_pcs,
                oee=res.ratios.oee,
                stop_min=res.times.stop_min,
                preliminary=res.coverage.preliminary,
            )
        )
    return items


def summary(agg: ShiftAggregate) -> ShiftSummary:
    return ShiftSummary(
        shift=agg.shift,
        oee=compute_oee(agg),
        cycles=_cycle_stats(agg),
        stops_count=len(match_stops(agg)),
    )


def timeline(agg: ShiftAggregate) -> Timeline:
    return Timeline(
        key=agg.key,
        start=agg.shift.start,
        end=agg.shift.end,
        intervals=tuple(TimelineInterval(i.record_id, i.state, i.start, i.end) for i in agg.intervals),
        breaks=tuple(agg.breaks),
        messages=tuple(sorted(agg.messages, key=lambda m: m.time)),
        notes=tuple(sorted(agg.notes, key=lambda n: n.start)),
    )


def stops(agg: ShiftAggregate) -> list[MatchedStop]:
    return match_stops(agg)


def cycles(agg: ShiftAggregate) -> CyclesView:
    ordered = sorted(agg.cycles, key=lambda c: c.cycle_no)
    return CyclesView(
        key=agg.key,
        ideal_cycle_s=agg.shift.ideal_cycle_s,
        points=tuple(CyclePoint(c.cycle_no, c.end, c.duration_s, c.produced) for c in ordered),
        stats=_cycle_stats(agg),
    )
