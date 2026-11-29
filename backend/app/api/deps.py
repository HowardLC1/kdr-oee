from __future__ import annotations

from typing import Iterator

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from app.domain.aggregate import ShiftAggregate
from app.domain.records import ShiftKey
from app.services import shift_service


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


def require_aggregate(session: Session, machine_id: str, shift_id: str) -> ShiftAggregate:
    agg = shift_service.load_aggregate(session, ShiftKey(machine_id, shift_id))
    if agg is None:
        raise HTTPException(status_code=404, detail=f"Смена {machine_id}/{shift_id} не найдена")
    return agg
