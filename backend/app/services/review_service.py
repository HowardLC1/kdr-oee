"""Stop review: AI proposal + master decision + minutes by reason.

Для жюри: экран «Разбор смены». Решение мастера всегда важнее предложения ИИ, а сумма минут по
причинам всегда равна времени остановок — категория меняет объяснение, но не OEE.

Effective category of a stop = master decision if present, else the AI proposal.
Stops still awaiting clarification are counted in a separate bucket, so the total
always equals the STOP minutes of the shift and OEE never changes.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import training
from app.ai.schema import AnalysisResult, StopContext
from app.ai.service import AIService
from app.db.models import AuditLogRow, MasterDecisionRow
from app.domain.aggregate import ShiftAggregate
from app.domain.categories import DecisionStatus, StopCategory
from app.domain.matcher import MatchedStop, match_stops
from app.domain.oee import Ratios, compute_oee
from app.domain.records import ShiftKey

ReviewStatus = Literal["unreviewed", "ai_proposal", "needs_clarification", "confirmed", "corrected"]
CLARIFY_BUCKET = "требует уточнения"
UNREVIEWED_BUCKET = "не разобрано"


class ReviewError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class DecisionRequest(BaseModel):
    action: Literal["confirm", "correct", "clarify"]
    category: StopCategory | None = None
    comment: str | None = Field(default=None, max_length=1000)
    actor: str = Field(default="master", max_length=64)


@dataclass(frozen=True, slots=True)
class DecisionView:
    category: str
    status: str
    comment: str | None
    ai_category: str | None
    decided_by: str
    decided_at: datetime


@dataclass(frozen=True, slots=True)
class StopReview:
    stop: MatchedStop
    analysis: AnalysisResult | None
    decision: DecisionView | None
    status: ReviewStatus
    effective_category: str | None
    bucket: str


@dataclass(frozen=True, slots=True)
class ReasonBucket:
    key: str
    minutes: float
    stops: int


@dataclass(frozen=True, slots=True)
class ReasonSummary:
    buckets: tuple[ReasonBucket, ...]
    total_min: float
    decided_min: float
    pending_min: float


@dataclass(frozen=True, slots=True)
class ShiftReview:
    key: ShiftKey
    stops: tuple[StopReview, ...]
    reasons: ReasonSummary
    ratios: Ratios
    ai_provider: str
    ai_model: str


def _decision_view(row: MasterDecisionRow | None) -> DecisionView | None:
    if row is None:
        return None
    return DecisionView(row.category, row.status, row.comment, row.ai_category, row.decided_by, row.decided_at)


def _decisions(session: Session, key: ShiftKey) -> dict[str, MasterDecisionRow]:
    rows = session.scalars(
        select(MasterDecisionRow).filter_by(machine_id=key.machine_id, shift_id=key.shift_id)
    ).all()
    return {r.state_record_id: r for r in rows}


def _review(stop: MatchedStop, analysis: AnalysisResult | None, row: MasterDecisionRow | None) -> StopReview:
    decision = _decision_view(row)
    status: ReviewStatus
    if decision is not None:
        status = decision.status  # type: ignore[assignment]
        effective: str | None = decision.category
        bucket = CLARIFY_BUCKET if status == DecisionStatus.NEEDS_CLARIFICATION else decision.category
    elif analysis is not None:
        effective = analysis.classification.category.value
        if analysis.classification.needs_clarification:
            status, bucket = "needs_clarification", CLARIFY_BUCKET
        else:
            status, bucket = "ai_proposal", effective
    else:
        status, effective, bucket = "unreviewed", None, UNREVIEWED_BUCKET
    return StopReview(stop, analysis, decision, status, effective, bucket)


def summarize(reviews: list[StopReview]) -> ReasonSummary:
    categories = [c.value for c in StopCategory]
    order = categories + [CLARIFY_BUCKET, UNREVIEWED_BUCKET]
    minutes = {k: 0.0 for k in order}
    counts = {k: 0 for k in order}
    for r in reviews:
        minutes[r.bucket] += r.stop.duration_s / 60
        counts[r.bucket] += 1
    pending = minutes[CLARIFY_BUCKET] + minutes[UNREVIEWED_BUCKET]
    total = sum(minutes.values())
    buckets = tuple(ReasonBucket(k, minutes[k], counts[k]) for k in order if k in categories or counts[k])
    return ReasonSummary(buckets=buckets, total_min=total, decided_min=total - pending, pending_min=pending)


class ReviewService:
    def __init__(self, ai: AIService) -> None:
        self.ai = ai

    @staticmethod
    def _find_stop(agg: ShiftAggregate, record_id: str) -> MatchedStop:
        for stop in match_stops(agg):
            if stop.record_id == record_id:
                return stop
        raise ReviewError(404, f"Остановка {record_id} не найдена в смене {agg.key}")

    def shift_review(self, session: Session, agg: ShiftAggregate, *, use_llm: bool = True) -> ShiftReview:
        """Builds the journal. Stops without an analysis are sent to the LLM in parallel (offline model if it is down)."""
        decisions = _decisions(session, agg.key)
        stops = list(match_stops(agg))
        analyses = self.ai.analyze_many(session, [StopContext.from_stop(agg.shift, stop) for stop in stops],
                                        use_llm=use_llm)
        reviews = [_review(stop, analysis, decisions.get(stop.record_id)) for stop, analysis in zip(stops, analyses)]
        session.commit()
        return ShiftReview(
            key=agg.key,
            stops=tuple(reviews),
            reasons=summarize(reviews),
            ratios=compute_oee(agg).ratios,
            ai_provider=self.ai.provider,
            ai_model=self.ai.model,
        )

    def analyze(self, session: Session, agg: ShiftAggregate, record_id: str, force: bool) -> StopReview:
        stop = self._find_stop(agg, record_id)
        analysis = self.ai.analyze(session, StopContext.from_stop(agg.shift, stop), force=force)
        session.commit()
        return _review(stop, analysis, _decisions(session, agg.key).get(record_id))

    def decide(self, session: Session, agg: ShiftAggregate, record_id: str, req: DecisionRequest) -> ShiftReview:
        self.record_decision(session, agg, record_id, req)
        return self.shift_review(session, agg)

    def record_decision(self, session: Session, agg: ShiftAggregate, record_id: str, req: DecisionRequest) -> None:
        """Stage a decision and audit entry in the caller's transaction."""
        stop = self._find_stop(agg, record_id)
        ctx = StopContext.from_stop(agg.shift, stop)
        analysis = self.ai.cached(session, ctx) or self.ai.analyze(session, ctx)
        ai_category = analysis.classification.category.value if analysis else None

        if req.action == "clarify":
            category = req.category.value if req.category else (ai_category or StopCategory.OTHER.value)
            status = DecisionStatus.NEEDS_CLARIFICATION
        else:
            if req.action == "correct" and req.category is None:
                raise ReviewError(422, "Для исправления нужна категория")
            category = req.category.value if req.category else ai_category
            if category is None:
                raise ReviewError(422, "Нет предложения модели — укажите категорию")
            status = DecisionStatus.CONFIRMED if category == ai_category else DecisionStatus.CORRECTED

        key = agg.key
        row = _decisions(session, key).get(record_id)
        before = _row_dict(row)
        if row is None:
            row = MasterDecisionRow(machine_id=key.machine_id, shift_id=key.shift_id, state_record_id=record_id)
            session.add(row)
        row.category = category
        row.status = status.value
        row.comment = req.comment
        row.ai_category = ai_category
        row.ai_input_hash = analysis.input_hash if analysis else None
        row.decided_by = req.actor
        row.decided_at = datetime.now(timezone.utc)
        # Firm decisions teach the LLM (few-shot examples); "needs clarification" is not a label yet.
        if status == DecisionStatus.NEEDS_CLARIFICATION:
            training.remove_example(session, key.machine_id, key.shift_id, record_id)
        else:
            training.record_example(session, ctx, category, ai_category, req.comment, req.actor)
        _audit(session, req.actor, f"decision.{req.action}", key, record_id, before, _row_dict(row))

    def reset(self, session: Session, agg: ShiftAggregate, record_id: str, actor: str = "master") -> ShiftReview:
        self._find_stop(agg, record_id)
        row = _decisions(session, agg.key).get(record_id)
        if row is not None:
            _audit(session, actor, "decision.reset", agg.key, record_id, _row_dict(row), None)
            session.delete(row)
            training.remove_example(session, agg.key.machine_id, agg.key.shift_id, record_id)
            session.commit()
        return self.shift_review(session, agg)


def _audit(session: Session, actor: str, action: str, key: ShiftKey, record_id: str,
           before: dict | None, after: dict | None) -> None:
    session.add(AuditLogRow(
        ts=datetime.now(timezone.utc), actor=actor, action=action, entity="stop",
        entity_key=f"{key.machine_id}/{key.shift_id}/{record_id}", before=before, after=after,
    ))


def _row_dict(row: MasterDecisionRow | None) -> dict | None:
    if row is None:
        return None
    return {"category": row.category, "status": row.status, "comment": row.comment, "ai_category": row.ai_category}
