"""Slow-cycle detection (idea 03): runs of consecutive cycles longer than the ideal."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .records import CycleRec


@dataclass(frozen=True, slots=True)
class SlowSeries:
    first_cycle_no: int
    last_cycle_no: int
    count: int
    start: datetime
    end: datetime
    duration_s: float
    extra_s: float
    lost_items: float


@dataclass(frozen=True, slots=True)
class CycleStats:
    total: int
    slow: int
    extra_s: float
    lost_items: float
    series: tuple[SlowSeries, ...]


def _series(run: list[CycleRec], ideal_cycle_s: float, ideal_s_per_item: float) -> SlowSeries:
    extra = sum(c.duration_s - ideal_cycle_s for c in run)
    return SlowSeries(
        first_cycle_no=run[0].cycle_no,
        last_cycle_no=run[-1].cycle_no,
        count=len(run),
        start=run[0].start,
        end=run[-1].end,
        duration_s=sum(c.duration_s for c in run),
        extra_s=extra,
        lost_items=extra / ideal_s_per_item,
    )


def analyze_cycles(
    cycles: list[CycleRec], ideal_cycle_s: float, active_cavities: int, min_series_len: int = 5
) -> CycleStats:
    ipi = ideal_cycle_s / active_cavities
    ordered = sorted(cycles, key=lambda c: c.cycle_no)
    slow = [c for c in ordered if c.duration_s > ideal_cycle_s]
    extra = sum(c.duration_s - ideal_cycle_s for c in slow)

    series: list[SlowSeries] = []
    run: list[CycleRec] = []
    for cycle in ordered:
        if cycle.duration_s > ideal_cycle_s and (not run or cycle.cycle_no == run[-1].cycle_no + 1):
            run.append(cycle)
            continue
        if len(run) >= min_series_len:
            series.append(_series(run, ideal_cycle_s, ipi))
        run = [cycle] if cycle.duration_s > ideal_cycle_s else []
    if len(run) >= min_series_len:
        series.append(_series(run, ideal_cycle_s, ipi))

    return CycleStats(
        total=len(ordered),
        slow=len(slow),
        extra_s=extra,
        lost_items=extra / ipi,
        series=tuple(series),
    )
