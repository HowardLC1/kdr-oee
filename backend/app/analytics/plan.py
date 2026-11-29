"""Idea 06 (deficit per product inside a day total) and idea 07 (is the shift target reachable)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from app.domain.aggregate import ShiftAggregate
from app.domain.oee import compute_oee
from app.domain.records import ShiftKey


@dataclass(frozen=True, slots=True)
class PlanRow:
    key: ShiftKey
    product: str
    day: date
    target_good: int
    good: int | None
    deviation: int | None
    preliminary: bool
    good_range: tuple[int, int] | None
    oee: float | None


@dataclass(frozen=True, slots=True)
class DayPlan:
    day: date
    target_good: int
    good: int
    deviation: int
    rows: tuple[PlanRow, ...]
    short_products: tuple[str, ...]
    hidden_deficit: bool  # the day total looks fine while some product is short
    preliminary: bool


@dataclass(frozen=True, slots=True)
class ProductTargetCheck:
    product: str
    target_good: int
    theoretical_max: float
    oee_required: float
    shifts: int
    good_min: int | None
    good_max: int | None
    missed_target: int


def plan_rows(aggs: list[ShiftAggregate]) -> list[PlanRow]:
    rows = []
    for agg in aggs:
        res = compute_oee(agg)
        rows.append(
            PlanRow(
                key=agg.key,
                product=agg.shift.product,
                day=agg.shift.start.date(),
                target_good=agg.shift.target_good,
                good=res.output.good_pcs,
                deviation=(res.output.good_pcs - agg.shift.target_good) if res.output.good_pcs is not None else None,
                preliminary=res.coverage.preliminary,
                good_range=res.coverage.good_range_pcs if res.coverage.preliminary else None,
                oee=res.ratios.oee,
            )
        )
    return sorted(rows, key=lambda r: (r.day, r.product, r.key.shift_id))


def plan_by_day(aggs: list[ShiftAggregate]) -> list[DayPlan]:
    by_day: dict[date, list[PlanRow]] = defaultdict(list)
    for row in plan_rows(aggs):
        by_day[row.day].append(row)
    days = []
    for day, rows in sorted(by_day.items()):
        target = sum(r.target_good for r in rows)
        good = sum(r.good or 0 for r in rows)
        short = tuple(sorted({r.product for r in rows if r.deviation is not None and r.deviation < 0}))
        days.append(
            DayPlan(
                day=day,
                target_good=target,
                good=good,
                deviation=good - target,
                rows=tuple(rows),
                short_products=short,
                hidden_deficit=good >= target and bool(short),
                preliminary=any(r.preliminary for r in rows),
            )
        )
    return days


def target_checks(aggs: list[ShiftAggregate]) -> list[ProductTargetCheck]:
    by_product: dict[str, list[ShiftAggregate]] = defaultdict(list)
    for agg in aggs:
        by_product[agg.shift.product].append(agg)
    checks = []
    for product, group in sorted(by_product.items()):
        shift = group[0].shift
        theoretical = shift.planned_seconds / shift.ideal_s_per_item
        goods = [g for g in (compute_oee(a).output.good_pcs for a in group) if g is not None]
        checks.append(
            ProductTargetCheck(
                product=product,
                target_good=shift.target_good,
                theoretical_max=theoretical,
                oee_required=shift.target_good / theoretical,
                shifts=len(group),
                good_min=min(goods) if goods else None,
                good_max=max(goods) if goods else None,
                missed_target=sum(1 for g in goods if g < shift.target_good),
            )
        )
    return checks
