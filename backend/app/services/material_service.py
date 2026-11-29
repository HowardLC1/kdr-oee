"""Idea 02 — material (granule) request to the warehouse: requested → confirmed → delivered."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLogRow, MaterialRequestRow

RequestStatus = Literal["requested", "confirmed", "delivered", "cancelled"]


def _require_tz(*values: datetime | None) -> None:
    for value in values:
        if value is not None and value.tzinfo is None:
            raise ValueError("время должно содержать часовой пояс")


class MaterialRequestIn(BaseModel):
    machine_id: str = Field(max_length=32)
    shift_id: str = Field(max_length=32)
    state_record_id: str | None = Field(default=None, max_length=64)
    material: str = Field(default="Гранула", max_length=120)
    requested_at: datetime
    expected_at: datetime | None = None
    comment: str | None = Field(default=None, max_length=1000)
    actor: str = Field(default="master", max_length=64)

    @model_validator(mode="after")
    def _aware(self) -> MaterialRequestIn:
        _require_tz(self.requested_at, self.expected_at)
        return self


class MaterialRequestPatch(BaseModel):
    status: RequestStatus | None = None
    expected_at: datetime | None = None
    delivered_at: datetime | None = None
    comment: str | None = Field(default=None, max_length=1000)
    actor: str = Field(default="warehouse", max_length=64)

    @model_validator(mode="after")
    def _aware(self) -> MaterialRequestPatch:
        _require_tz(self.expected_at, self.delivered_at)
        return self


@dataclass(frozen=True, slots=True)
class MaterialRequestView:
    id: int
    machine_id: str
    shift_id: str
    state_record_id: str | None
    material: str
    status: str
    requested_at: datetime
    expected_at: datetime | None
    delivered_at: datetime | None
    comment: str | None
    wait_min: float | None
    delay_vs_expected_min: float | None


def _view(row: MaterialRequestRow) -> MaterialRequestView:
    wait = (row.delivered_at - row.requested_at).total_seconds() / 60 if row.delivered_at else None
    delay = (
        (row.delivered_at - row.expected_at).total_seconds() / 60
        if row.delivered_at and row.expected_at else None
    )
    return MaterialRequestView(row.id, row.machine_id, row.shift_id, row.state_record_id, row.material, row.status,
                               row.requested_at, row.expected_at, row.delivered_at, row.comment, wait, delay)


def _snapshot(row: MaterialRequestRow) -> dict:
    return {
        "status": row.status,
        "expected_at": row.expected_at.isoformat() if row.expected_at else None,
        "delivered_at": row.delivered_at.isoformat() if row.delivered_at else None,
    }


def _audit(session: Session, actor: str, action: str, row: MaterialRequestRow, before: dict | None) -> None:
    session.add(AuditLogRow(ts=datetime.now(timezone.utc), actor=actor, action=action, entity="material_request",
                            entity_key=f"{row.machine_id}/{row.shift_id}/{row.id}", before=before,
                            after=_snapshot(row)))


def create(session: Session, req: MaterialRequestIn) -> MaterialRequestView:
    row = MaterialRequestRow(
        machine_id=req.machine_id, shift_id=req.shift_id, state_record_id=req.state_record_id,
        material=req.material, status="confirmed" if req.expected_at else "requested",
        requested_at=req.requested_at, expected_at=req.expected_at, comment=req.comment,
    )
    session.add(row)
    session.flush()
    _audit(session, req.actor, "material.create", row, None)
    session.commit()
    return _view(row)


def update(session: Session, request_id: int, patch: MaterialRequestPatch) -> MaterialRequestView | None:
    row = session.get(MaterialRequestRow, request_id)
    if row is None:
        return None
    before = _snapshot(row)
    if patch.expected_at is not None:
        row.expected_at = patch.expected_at
        if row.status == "requested":
            row.status = "confirmed"
    if patch.delivered_at is not None:
        row.delivered_at = patch.delivered_at
        row.status = "delivered"
    if patch.status is not None:
        row.status = patch.status
    if patch.comment is not None:
        row.comment = patch.comment
    _audit(session, patch.actor, "material.update", row, before)
    session.commit()
    return _view(row)


def list_for(session: Session, machine_id: str | None, shift_id: str | None) -> list[MaterialRequestView]:
    stmt = select(MaterialRequestRow).order_by(MaterialRequestRow.id.desc())
    if machine_id:
        stmt = stmt.where(MaterialRequestRow.machine_id == machine_id)
    if shift_id:
        stmt = stmt.where(MaterialRequestRow.shift_id == shift_id)
    return [_view(r) for r in session.scalars(stmt)]
