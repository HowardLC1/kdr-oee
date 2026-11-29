from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_aggregate
from app.domain.matcher import MatchedStop
from app.services import shift_service
from app.services.shift_service import CyclesView, ShiftListItem, ShiftSummary, Timeline

router = APIRouter(prefix="/api/shifts", tags=["shifts"])


@router.get("")
def list_shifts(session: Session = Depends(get_session)) -> list[ShiftListItem]:
    return shift_service.list_shifts(session)


@router.get("/{machine_id}/{shift_id}")
def get_shift(machine_id: str, shift_id: str, session: Session = Depends(get_session)) -> ShiftSummary:
    return shift_service.summary(require_aggregate(session, machine_id, shift_id))


@router.get("/{machine_id}/{shift_id}/timeline")
def get_timeline(machine_id: str, shift_id: str, session: Session = Depends(get_session)) -> Timeline:
    return shift_service.timeline(require_aggregate(session, machine_id, shift_id))


@router.get("/{machine_id}/{shift_id}/stops")
def get_stops(machine_id: str, shift_id: str, session: Session = Depends(get_session)) -> list[MatchedStop]:
    return shift_service.stops(require_aggregate(session, machine_id, shift_id))


@router.get("/{machine_id}/{shift_id}/cycles")
def get_cycles(machine_id: str, shift_id: str, session: Session = Depends(get_session)) -> CyclesView:
    return shift_service.cycles(require_aggregate(session, machine_id, shift_id))
