"""Idea 01 — «Сколько времени осталось на реакцию».

Для жюри: прогноз «успеем ли план». Работает и в эмуляторе, и на реальных данных:
GET /api/shifts/{станок}/{смена}/forecast считает его по записям, пришедшим на текущий момент.

At moment `at`, given what was produced so far, estimate output by shift end
for a chosen restart time under two assumptions: the current pace
(produced / RUN minutes) and the ideal rate (cavities / ideal cycle). Both assume
continuous running from restart to the end of the shift (minus planned breaks).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .aggregate import ShiftAggregate
from .records import MachineState
from .timeutil import overlap_s


@dataclass(frozen=True, slots=True)
class ForecastPoint:
    restart_at: datetime
    remaining_run_min: float
    pace_total_pcs: float | None
    ideal_total_pcs: float


@dataclass(frozen=True, slots=True)
class Forecast:
    at: datetime
    produced_pcs: int
    run_min: float
    pace_per_min: float | None
    ideal_per_min: float
    active_cavities: int
    target_good_pcs: int
    is_stopped: bool
    stopped_since: datetime | None
    selected: ForecastPoint
    curve: tuple[ForecastPoint, ...]
    deadline_ideal: datetime | None
    deadline_pace: datetime | None
    minutes_left_ideal: float | None


def _remaining_run_s(agg: ShiftAggregate, restart: datetime) -> float:
    end = agg.shift.end
    if restart >= end:
        return 0.0
    total = (end - restart).total_seconds()
    breaks = sum(overlap_s(b.start, b.end, restart, end) for b in agg.breaks)
    return max(total - breaks, 0.0)


def _point(agg: ShiftAggregate, produced: int, pace: float | None, ideal: float, restart: datetime) -> ForecastPoint:
    remaining_min = _remaining_run_s(agg, restart) / 60
    return ForecastPoint(
        restart_at=restart,
        remaining_run_min=remaining_min,
        pace_total_pcs=produced + pace * remaining_min if pace is not None else None,
        ideal_total_pcs=produced + ideal * remaining_min,
    )


def _deadline(agg: ShiftAggregate, produced: int, rate: float | None, at: datetime, target: int) -> datetime | None:
    """Latest restart (minute resolution) at which `rate` still reaches `target`."""
    if rate is None:
        return None
    t, best = at, None
    while t <= agg.shift.end:
        if produced + rate * _remaining_run_s(agg, t) / 60 >= target - 1e-9:
            best = t
        t += timedelta(minutes=1)
    return best


def forecast(agg: ShiftAggregate, at: datetime, restart_at: datetime | None = None,
             horizon_min: int = 20, step_min: int = 1, *, active_cavities: int | None = None) -> Forecast:
    shift = agg.shift
    at = max(shift.start, min(at, shift.end))
    produced = sum(c.produced for c in agg.cycles if c.end <= at)
    run_s = sum(
        overlap_s(i.start, i.end_or(at), shift.start, at) for i in agg.intervals if i.state == MachineState.RUN
    )
    run_min = run_s / 60
    pace = produced / run_min if run_min > 0 else None
    cavities = active_cavities or shift.active_cavities
    ideal = 60 * cavities / shift.ideal_cycle_s
    if pace is not None:
        pace *= cavities / shift.active_cavities

    current = next((i for i in reversed(agg.intervals) if i.start <= at and (i.end is None or i.end > at)), None)
    is_stopped = current is not None and current.state == MachineState.STOP
    restart = max(at, min(restart_at or at, shift.end))

    curve = []
    t = at
    while t <= min(at + timedelta(minutes=horizon_min), shift.end):
        curve.append(_point(agg, produced, pace, ideal, t))
        t += timedelta(minutes=step_min)

    deadline_ideal = _deadline(agg, produced, ideal, at, shift.target_good)
    return Forecast(
        at=at,
        produced_pcs=produced,
        run_min=run_min,
        pace_per_min=pace,
        ideal_per_min=ideal,
        active_cavities=cavities,
        target_good_pcs=shift.target_good,
        is_stopped=is_stopped,
        stopped_since=current.start if is_stopped and current else None,
        selected=_point(agg, produced, pace, ideal, restart),
        curve=tuple(curve),
        deadline_ideal=deadline_ideal,
        deadline_pace=_deadline(agg, produced, pace, at, shift.target_good),
        minutes_left_ideal=(deadline_ideal - at).total_seconds() / 60 if deadline_ideal else None,
    )
