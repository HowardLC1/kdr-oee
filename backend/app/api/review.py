from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.schema import StopContext
from app.auth.policy import Permission as P
from app.auth.security import Identity, require
from app.api.deps import get_session, require_aggregate
from app.db.models import AuditLogRow
from app.domain.matcher import match_stops
from app.services import shift_service
from app.services.review_service import (
    DecisionRequest,
    ReviewError,
    ReviewService,
    ShiftReview,
    StopReview,
)

router = APIRouter(prefix="/api", tags=["review"])


def get_review_service(request: Request) -> ReviewService:
    return ReviewService(request.app.state.ai)


def _call(fn, *args):
    try:
        return fn(*args)
    except ReviewError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.get("/shifts/{machine_id}/{shift_id}/review", dependencies=[Depends(require(P.REVIEW))])
def get_review(machine_id: str, shift_id: str, session: Session = Depends(get_session),
               svc: ReviewService = Depends(get_review_service)) -> ShiftReview:
    return svc.shift_review(session, require_aggregate(session, machine_id, shift_id))


@router.post("/shifts/{machine_id}/{shift_id}/stops/{record_id}/analyze", dependencies=[Depends(require(P.DECIDE))])
def analyze_stop(machine_id: str, shift_id: str, record_id: str, force: bool = Query(True),
                 session: Session = Depends(get_session),
                 svc: ReviewService = Depends(get_review_service)) -> StopReview:
    """Run the configured model (LLM, or rules without a key) on one stop."""
    agg = require_aggregate(session, machine_id, shift_id)
    return _call(svc.analyze, session, agg, record_id, force)


@router.put("/shifts/{machine_id}/{shift_id}/stops/{record_id}/decision")
def put_decision(machine_id: str, shift_id: str, record_id: str, body: DecisionRequest,
                 session: Session = Depends(get_session),
                 svc: ReviewService = Depends(get_review_service),
                 user: Identity = Depends(require(P.DECIDE))) -> ShiftReview:
    agg = require_aggregate(session, machine_id, shift_id)
    return _call(svc.decide, session, agg, record_id, body.model_copy(update={"actor": user.username}))


@router.delete("/shifts/{machine_id}/{shift_id}/stops/{record_id}/decision")
def delete_decision(machine_id: str, shift_id: str, record_id: str, session: Session = Depends(get_session),
                    svc: ReviewService = Depends(get_review_service),
                 user: Identity = Depends(require(P.DECIDE))) -> ShiftReview:
    agg = require_aggregate(session, machine_id, shift_id)
    return _call(svc.reset, session, agg, record_id, user.username)


@dataclass(frozen=True, slots=True)
class WarmupResult:
    provider: str
    model: str
    analyzed: int
    by_provider: dict[str, int]


@router.post("/ai/warmup", dependencies=[Depends(require(P.AUDIT))])
def warmup(request: Request, session: Session = Depends(get_session)) -> WarmupResult:
    """Pre-fill the analysis cache for every stop (run before the demo)."""
    ai = request.app.state.ai
    engine = shift_service.load_aggregates(session)
    by_provider: dict[str, int] = {}
    for key in engine.keys():
        agg = engine.get(key)
        for stop in match_stops(agg):
            result = ai.analyze(session, StopContext.from_stop(agg.shift, stop))
            by_provider[result.provider] = by_provider.get(result.provider, 0) + 1
    session.commit()
    return WarmupResult(ai.provider, ai.model, sum(by_provider.values()), by_provider)


@dataclass(frozen=True, slots=True)
class AuditEntry:
    id: int
    ts: datetime
    actor: str
    action: str
    entity_key: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None


@router.get("/audit", dependencies=[Depends(require(P.AUDIT))])
def get_audit(entity_key: str | None = None, limit: int = Query(100, le=1000),
              session: Session = Depends(get_session)) -> list[AuditEntry]:
    stmt = select(AuditLogRow).order_by(AuditLogRow.id.desc()).limit(limit)
    if entity_key:
        stmt = stmt.where(AuditLogRow.entity_key == entity_key)
    return [AuditEntry(r.id, r.ts, r.actor, r.action, r.entity_key, r.before, r.after)
            for r in session.scalars(stmt)]
