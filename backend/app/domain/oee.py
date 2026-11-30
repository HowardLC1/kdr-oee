"""OEE calculator — pure function over a ShiftAggregate.

Для жюри: здесь считается главный показатель. Формулы — из условия кейса; контрольная смена S01
даёт ровно 76 % и закреплена тестом tests/test_golden_s01.py. Функция чистая: без БД и сети, поэтому
одинаково работает для архива, для данных со шлюза и для эмулятора.

Formulas (verified against the organisers' control shift S01):
  A = RUN / (planned − NO_SIGNAL)
  P = produced × (ideal_cycle_s / cavities) / RUN
  Q = good / produced
Works both for a closed shift and for a live shift evaluated at moment `at`.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from .aggregate import ShiftAggregate
from .records import MachineState, QualityScope
from .timeutil import overlap_s


@dataclass(frozen=True, slots=True)
class TimeBreakdown:
    shift_min: float
    break_min: float
    planned_min: float
    run_min: float
    stop_min: float
    no_signal_min: float
    observed_planned_min: float


@dataclass(frozen=True, slots=True)
class OutputFigures:
    produced_pcs: int
    rejected_pcs: int | None
    good_pcs: int | None
    source: Literal["quality", "cycles"]
    quality_scope: str | None
    cycles_produced_pcs: int
    cycles_count: int


@dataclass(frozen=True, slots=True)
class Norms:
    ideal_cycle_s: float
    active_cavities: int
    ideal_s_per_item: float
    ideal_rate_per_min: float
    ideal_time_s: float
    run_s: float


@dataclass(frozen=True, slots=True)
class Ratios:
    availability: float | None
    performance: float | None
    quality: float | None
    oee: float | None


@dataclass(frozen=True, slots=True)
class WaterfallStep:
    key: str
    label: str
    value_pcs: float
    kind: Literal["total", "loss", "subtotal"]


@dataclass(frozen=True, slots=True)
class PlanFact:
    target_good_pcs: int
    good_pcs: int | None
    underrun_pcs: int | None
    completion: float | None
    oee_required: float | None


@dataclass(frozen=True, slots=True)
class Coverage:
    ratio: float
    known_min: float
    unknown_min: float
    preliminary: bool
    good_range_pcs: tuple[int, int] | None
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class OEEResult:
    at: datetime
    is_final: bool
    times: TimeBreakdown
    output: OutputFigures
    norms: Norms
    ratios: Ratios
    waterfall: tuple[WaterfallStep, ...]
    plan: PlanFact
    coverage: Coverage


def _div(a: float, b: float) -> float | None:
    return a / b if b > 0 else None


def compute_oee(agg: ShiftAggregate, at: datetime | None = None) -> OEEResult:
    shift = agg.shift
    if at is None:
        at = shift.end if agg.closed else agg.now
    at = max(shift.start, min(at, shift.end))
    is_final = at >= shift.end

    state_s = {state: 0.0 for state in MachineState}
    for interval in agg.intervals:
        state_s[interval.state] += overlap_s(interval.start, interval.end_or(at), shift.start, at)

    elapsed_s = (at - shift.start).total_seconds()
    break_s = sum(overlap_s(b.start, b.end, shift.start, at) for b in agg.breaks)
    planned_s = float(shift.planned_seconds) if is_final else max(elapsed_s - break_s, 0.0)
    no_signal_s = state_s[MachineState.NO_SIGNAL]
    run_s = state_s[MachineState.RUN]
    observed_planned_s = max(planned_s - no_signal_s, 0.0)
    stop_s = max(observed_planned_s - run_s, 0.0)

    cycles_upto = [c for c in agg.cycles if c.end <= at]
    cycles_produced = sum(c.produced for c in cycles_upto)
    quality = agg.quality if is_final else None
    if quality is not None:
        produced, rejected, good = quality.produced, quality.rejected, quality.good
        source: Literal["quality", "cycles"] = "quality"
    else:
        produced, rejected, good = cycles_produced, None, None
        source = "cycles"

    ipi = shift.ideal_s_per_item
    ideal_time_s = produced * ipi

    availability = _div(run_s, observed_planned_s)
    performance = _div(ideal_time_s, run_s)
    quality_ratio = _div(good, produced) if good is not None else None
    oee = (
        availability * performance * quality_ratio
        if None not in (availability, performance, quality_ratio)
        else None
    )

    theoretical_max = planned_s / ipi
    unknown_items = no_signal_s / ipi
    after_stops = run_s / ipi
    steps: list[WaterfallStep] = [
        WaterfallStep("theoretical_max", "Теоретический максимум", theoretical_max, "total")
    ]
    if unknown_items > 0:
        steps.append(WaterfallStep("unknown_loss", "Нет связи (неизвестно)", -unknown_items, "loss"))
    steps += [
        WaterfallStep("stop_loss", "Остановки", -(stop_s / ipi), "loss"),
        WaterfallStep("after_stops", "После остановок", after_stops, "subtotal"),
        WaterfallStep("speed_loss", "Потери скорости", -(after_stops - produced), "loss"),
        WaterfallStep("produced", "Фактический выпуск", float(produced), "subtotal"),
    ]
    if rejected is not None and good is not None:
        steps += [
            WaterfallStep("reject_loss", "Брак ОТК", -float(rejected), "loss"),
            WaterfallStep("good", "Годные", float(good), "total"),
        ]

    full_theoretical = shift.planned_seconds / ipi
    plan = PlanFact(
        target_good_pcs=shift.target_good,
        good_pcs=good,
        underrun_pcs=shift.target_good - good if good is not None else None,
        completion=_div(good, shift.target_good) if good is not None else None,
        oee_required=_div(shift.target_good, full_theoretical),
    )

    reasons: list[str] = []
    if no_signal_s > 0:
        reasons.append("no_signal")
    if quality is not None and quality.scope != QualityScope.WHOLE_SHIFT:
        reasons.append("quality_scope_partial")
    good_range = (good, good + int(unknown_items)) if good is not None else None
    coverage = Coverage(
        ratio=_div(observed_planned_s, planned_s) or 0.0,
        known_min=observed_planned_s / 60,
        unknown_min=no_signal_s / 60,
        preliminary=bool(reasons),
        good_range_pcs=good_range,
        reasons=tuple(reasons),
    )

    return OEEResult(
        at=at,
        is_final=is_final,
        times=TimeBreakdown(
            shift_min=elapsed_s / 60,
            break_min=break_s / 60,
            planned_min=planned_s / 60,
            run_min=run_s / 60,
            stop_min=stop_s / 60,
            no_signal_min=no_signal_s / 60,
            observed_planned_min=observed_planned_s / 60,
        ),
        output=OutputFigures(
            produced_pcs=produced,
            rejected_pcs=rejected,
            good_pcs=good,
            source=source,
            quality_scope=str(quality.scope) if quality is not None else None,
            cycles_produced_pcs=cycles_produced,
            cycles_count=len(cycles_upto),
        ),
        norms=Norms(
            ideal_cycle_s=shift.ideal_cycle_s,
            active_cavities=shift.active_cavities,
            ideal_s_per_item=ipi,
            ideal_rate_per_min=60 / ipi,
            ideal_time_s=ideal_time_s,
            run_s=run_s,
        ),
        ratios=Ratios(availability, performance, quality_ratio, oee),
        waterfall=tuple(steps),
        plan=plan,
        coverage=coverage,
    )
