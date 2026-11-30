from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.policy import Permission as P
from app.auth.security import Identity, require
from app.api.deps import get_session, require_aggregate
from app.services.coverage_service import CoverageCheckIn, CoverageStatus, coverage_status, request_check

router = APIRouter(prefix="/api/shifts", tags=["coverage"])


@router.get("/{machine_id}/{shift_id}/coverage", dependencies=[Depends(require(P.COVERAGE))])
def get_coverage(machine_id: str, shift_id: str, session: Session = Depends(get_session)) -> CoverageStatus:
    """Idea 10: data coverage, gaps without signal, reconciliation requests and report versions."""
    return coverage_status(session, require_aggregate(session, machine_id, shift_id))


@router.post("/{machine_id}/{shift_id}/coverage-checks")
def create_check(machine_id: str, shift_id: str, body: CoverageCheckIn,
                 session: Session = Depends(get_session),
                 user: Identity = Depends(require(P.CHECK_COVERAGE))) -> CoverageStatus:
    return request_check(session, require_aggregate(session, machine_id, shift_id), body.model_copy(update={"actor": user.username}))
