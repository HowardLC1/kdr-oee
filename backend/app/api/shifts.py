from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.policy import Permission as P
from app.auth.security import Identity, require
from app.api.deps import get_session, require_aggregate
from app.domain.forecast import Forecast, forecast
from app.domain.matcher import MatchedStop
from app.services import shift_service
from app.services.tooling_service import confirmed_cavities
from app.services.shift_service import CyclesView, ShiftListItem, ShiftSummary, Timeline

router = APIRouter(prefix="/api/shifts", tags=["shifts"])


@router.get("", dependencies=[Depends(require(P.SHIFT_LIST))])
def list_shifts(session: Session = Depends(get_session)) -> list[ShiftListItem]:
    return shift_service.list_shifts(session)


@router.get("/{machine_id}/{shift_id}", dependencies=[Depends(require(P.SHIFT))])
def get_shift(machine_id: str, shift_id: str, session: Session = Depends(get_session)) -> ShiftSummary:
    return shift_service.summary(require_aggregate(session, machine_id, shift_id))


@router.get("/{machine_id}/{shift_id}/timeline")
def get_timeline(machine_id: str, shift_id: str, session: Session = Depends(get_session),
                 user: Identity = Depends(require(P.SHIFT))) -> Timeline:
    timeline = shift_service.timeline(require_aggregate(session, machine_id, shift_id))
    return timeline if P.REVIEW in user.permissions else replace(timeline, messages=(), notes=())


@router.get("/{machine_id}/{shift_id}/stops", dependencies=[Depends(require(P.REVIEW))])
def get_stops(machine_id: str, shift_id: str, session: Session = Depends(get_session)) -> list[MatchedStop]:
    return shift_service.stops(require_aggregate(session, machine_id, shift_id))


@router.get("/{machine_id}/{shift_id}/cycles", dependencies=[Depends(require(P.CYCLES))])
def get_cycles(machine_id: str, shift_id: str, session: Session = Depends(get_session)) -> CyclesView:
    return shift_service.cycles(require_aggregate(session, machine_id, shift_id))


@router.get("/{machine_id}/{shift_id}/forecast", dependencies=[Depends(require(P.LIVE))])
def get_forecast(machine_id: str, shift_id: str, at: datetime | None = None, restart_at: datetime | None = None,
                 session: Session = Depends(get_session)) -> Forecast:
    """Forecast from the data received so far — the real-time counterpart of the emulator's forecast.

    `at` defaults to the current time (clamped to the shift), so for a shift in progress fed by /api/ingest the
    master sees the reachable output now; `restart_at` shows what a later restart of a stopped machine costs.
    """
    for value in (at, restart_at):
        if value is not None and value.tzinfo is None:
            raise HTTPException(422, "Время должно содержать часовой пояс, например 2026-11-01T14:05:00+05:00")
    agg = require_aggregate(session, machine_id, shift_id)
    now = at or datetime.now(agg.shift.start.tzinfo)
    now = max(agg.shift.start, min(now, agg.shift.end))
    schedule = confirmed_cavities(session, agg.key)
    cavities = next((value for start, value in reversed(schedule) if start <= now), None)
    return forecast(agg, now, restart_at, active_cavities=cavities)
