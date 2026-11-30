"""Pilot effect metrics computed from the data the system already holds (baseline for the pilot)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import MasterDecisionRow, MaterialRequestRow
from app.domain.categories import StopCategory
from app.domain.oee import compute_oee
from app.services import shift_service
from app.services.review_service import CLARIFY_BUCKET, ReviewService


@dataclass(frozen=True, slots=True)
class MachineBaseline:
    machine_id: str
    shifts: int
    avg_oee: float | None
    avg_stop_min: float
    avg_minutes_by_reason: dict[str, float]


@dataclass(frozen=True, slots=True)
class AiQuality:
    stops_total: int
    proposals_needing_clarification: int
    conflict_share: float
    decisions_total: int
    decisions_accepted: int
    acceptance_rate: float | None


@dataclass(frozen=True, slots=True)
class MaterialMetrics:
    requests_total: int
    delivered: int
    avg_wait_min: float | None
    avg_delay_vs_expected_min: float | None


@dataclass(frozen=True, slots=True)
class PilotMetrics:
    machines: tuple[MachineBaseline, ...]
    ai: AiQuality
    material: MaterialMetrics


def _avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def pilot_metrics(session: Session, review: ReviewService) -> PilotMetrics:
    engine = shift_service.load_aggregates(session)
    per_machine: dict[str, list] = defaultdict(list)
    stops_total = clarify = 0
    for key in engine.keys():
        agg = engine.get(key)
        res = compute_oee(agg)
        minutes: dict[str, float] = defaultdict(float)
        for r in review.shift_review(session, agg, use_llm=False).stops:
            stops_total += 1
            if r.analysis and r.analysis.classification.needs_clarification:
                clarify += 1
            minutes[r.bucket] += r.stop.duration_s / 60
        per_machine[key.machine_id].append((res, minutes))

    reasons = [c.value for c in StopCategory] + [CLARIFY_BUCKET]
    machines = tuple(
        MachineBaseline(
            machine_id=mid,
            shifts=len(rows),
            avg_oee=_avg([r.ratios.oee for r, _ in rows if r.ratios.oee is not None]),
            avg_stop_min=_avg([r.times.stop_min for r, _ in rows]) or 0.0,
            avg_minutes_by_reason={k: sum(m.get(k, 0.0) for _, m in rows) / len(rows) for k in reasons},
        )
        for mid, rows in sorted(per_machine.items())
    )

    final = [
        d for d in session.scalars(select(MasterDecisionRow))
        if d.status != "needs_clarification" and d.ai_category
    ]
    accepted = sum(1 for d in final if d.category == d.ai_category)

    requests = session.scalars(select(MaterialRequestRow)).all()
    delivered = [r for r in requests if r.delivered_at]
    return PilotMetrics(
        machines=machines,
        ai=AiQuality(
            stops_total=stops_total,
            proposals_needing_clarification=clarify,
            conflict_share=clarify / stops_total if stops_total else 0.0,
            decisions_total=len(final),
            decisions_accepted=accepted,
            acceptance_rate=accepted / len(final) if final else None,
        ),
        material=MaterialMetrics(
            requests_total=len(requests),
            delivered=len(delivered),
            avg_wait_min=_avg([(r.delivered_at - r.requested_at).total_seconds() / 60 for r in delivered]),
            avg_delay_vs_expected_min=_avg([
                (r.delivered_at - r.expected_at).total_seconds() / 60 for r in delivered if r.expected_at
            ]),
        ),
    )
