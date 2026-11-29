from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.services.pilot_service import PilotMetrics, pilot_metrics
from app.services.review_service import ReviewService

router = APIRouter(prefix="/api/pilot", tags=["pilot"])


@router.get("/metrics")
def metrics(request: Request, session: Session = Depends(get_session)) -> PilotMetrics:
    """Baseline for the pilot: OEE and minutes by reason per shift, AI acceptance, material waits."""
    return pilot_metrics(session, ReviewService(request.app.state.ai))
