"""Idea 10 — a shift with lost telemetry: request a reconciliation, close it with confirmed data, keep versions.

The confirmed data itself arrives through the normal import — CSV or POST /api/ingest (states without NO_SIGNAL,
cycles of the gap, OTK result for the whole shift); every import batch stores the shift's
figures, so the report history shows «Предварительно 2 757 → сверено N» with its source.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLogRow, ImportBatchRow
from app.domain.aggregate import ShiftAggregate
from app.domain.oee import Coverage, compute_oee
from app.domain.records import MachineState, ShiftKey

CheckSource = Literal["архив контроллера", "независимый счётчик", "контрольный подсчёт ОТК"]


class CoverageCheckIn(BaseModel):
    interval_record_id: str | None = Field(default=None, max_length=64)
    source: CheckSource = "архив контроллера"
    comment: str | None = Field(default=None, max_length=500)
    actor: str = Field(default="master", max_length=64)


@dataclass(frozen=True, slots=True)
class CoverageGap:
    record_id: str
    start: datetime
    end: datetime | None
    minutes: float


@dataclass(frozen=True, slots=True)
class CoverageCheck:
    id: int
    created_at: datetime
    interval_record_id: str | None
    source: str
    comment: str | None
    actor: str
    status: Literal["requested", "resolved"]
    resolved_by_batch: int | None


@dataclass(frozen=True, slots=True)
class ReportVersion:
    batch_id: int
    imported_at: datetime
    source: str
    good: int | None
    oee: float | None
    preliminary: bool


@dataclass(frozen=True, slots=True)
class CoverageStatus:
    key: ShiftKey
    coverage: Coverage
    gaps: tuple[CoverageGap, ...]
    checks: tuple[CoverageCheck, ...]
    versions: tuple[ReportVersion, ...]


def _versions(session: Session, key: ShiftKey) -> list[ReportVersion]:
    out = []
    for b in session.scalars(select(ImportBatchRow).order_by(ImportBatchRow.id)):
        for change in (b.report or {}).get("changes", []):
            if change.get("shift") == str(key):
                after = change.get("after") or {}
                out.append(ReportVersion(b.id, b.started_at, b.source, after.get("good"), after.get("oee"),
                                         bool(after.get("preliminary"))))
    return out


def coverage_status(session: Session, agg: ShiftAggregate) -> CoverageStatus:
    key = agg.key
    res = compute_oee(agg)
    gaps = tuple(
        CoverageGap(i.record_id, i.start, i.end, ((i.end or agg.shift.end) - i.start).total_seconds() / 60)
        for i in agg.intervals if i.state == MachineState.NO_SIGNAL
    )
    versions = _versions(session, key)
    rows = session.scalars(
        select(AuditLogRow)
        .where(AuditLogRow.entity == "coverage_check", AuditLogRow.entity_key == str(key))
        .order_by(AuditLogRow.id.desc())
    )
    checks = []
    for r in rows:
        a = r.after or {}
        resolving = None
        if not res.coverage.preliminary:
            resolving = next((v.batch_id for v in versions if v.imported_at >= r.ts and not v.preliminary), None)
        checks.append(CoverageCheck(
            id=r.id, created_at=r.ts, interval_record_id=a.get("interval_record_id"), source=a.get("source", ""),
            comment=a.get("comment"), actor=r.actor,
            status="requested" if res.coverage.preliminary else "resolved",
            resolved_by_batch=resolving,
        ))
    return CoverageStatus(key=key, coverage=res.coverage, gaps=gaps, checks=tuple(checks), versions=tuple(versions))


def request_check(session: Session, agg: ShiftAggregate, body: CoverageCheckIn) -> CoverageStatus:
    session.add(AuditLogRow(
        ts=datetime.now(timezone.utc), actor=body.actor, action="coverage.request", entity="coverage_check",
        entity_key=str(agg.key), before=None, after=body.model_dump(),
    ))
    session.commit()
    return coverage_status(session, agg)
