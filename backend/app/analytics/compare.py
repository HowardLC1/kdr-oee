"""Idea 08 — explain the difference in good output between two shifts (pure).

Losses are expressed in item-equivalents from the OEE waterfall:
  stops (incl. unknown/no-signal), speed (slow cycles), rejects.
A positive contribution means shift B lost fewer items on that factor than shift A.
For the same product and planned time the contributions sum exactly to Δgood.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.domain.oee import OEEResult


@dataclass(frozen=True, slots=True)
class FactorContribution:
    factor: str
    label: str
    loss_a: float
    loss_b: float
    contribution: float  # loss_a − loss_b


@dataclass(frozen=True, slots=True)
class Comparison:
    comparable: bool
    reason: str | None
    good_a: int | None
    good_b: int | None
    delta_good: int | None
    factors: tuple[FactorContribution, ...]
    residual: float  # Δgood − Σ contributions (≠ 0 only when theoretical maxima differ)


LABELS = {"stops": "Из-за остановок", "speed": "Из-за медленных циклов", "rejects": "Из-за брака"}


def _losses(res: OEEResult) -> dict[str, float]:
    steps = {s.key: s.value_pcs for s in res.waterfall}
    return {
        "stops": -(steps.get("stop_loss", 0.0) + steps.get("unknown_loss", 0.0)),
        "speed": -steps.get("speed_loss", 0.0),
        "rejects": -steps.get("reject_loss", 0.0),
    }


def compare(a: OEEResult, b: OEEResult, product_a: str, product_b: str) -> Comparison:
    reason = None
    if product_a != product_b:
        reason = f"Разные изделия ({product_a} и {product_b}) — сравнение в штуках условно"
    elif a.norms.ideal_s_per_item != b.norms.ideal_s_per_item:
        reason = "Разный норматив цикла — сравнение в штуках условно"
    elif a.coverage.preliminary or b.coverage.preliminary:
        reason = "В одной из смен неполные данные — итог предварительный"
    la, lb = _losses(a), _losses(b)
    factors = tuple(
        FactorContribution(k, LABELS[k], la[k], lb[k], la[k] - lb[k]) for k in ("stops", "speed", "rejects")
    )
    ga, gb = a.output.good_pcs, b.output.good_pcs
    delta = gb - ga if ga is not None and gb is not None else None
    residual = (delta - sum(f.contribution for f in factors)) if delta is not None else 0.0
    return Comparison(
        comparable=reason is None,
        reason=reason,
        good_a=ga,
        good_b=gb,
        delta_good=delta,
        factors=factors,
        residual=residual,
    )
