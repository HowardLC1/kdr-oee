"""Idempotent re-import that preserves master decisions."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.db.models import MasterDecisionRow, StateRow, StopRow
from app.domain.records import Dataset
from app.services.import_service import ImportService

from .conftest import DATA_DIRS


def _count(session_factory, model):
    with session_factory() as s:
        return s.scalar(select(func.count()).select_from(model))


def _decide(session_factory, rid="S01-D0", category="иное"):
    with session_factory.begin() as s:
        s.add(MasterDecisionRow(machine_id="TPA-01", shift_id="S01", state_record_id=rid, category=category,
                                status="corrected", decided_at=datetime.now(timezone.utc)))


def test_import_all(session_factory):
    report = ImportService(session_factory).import_folders(DATA_DIRS)
    assert report.status == "ok", report.errors
    assert len(report.shifts) == 10
    assert report.rows["cycles"] == 720 + 7361
    assert _count(session_factory, StateRow) == 70
    assert _count(session_factory, StopRow) == 20


def test_reimport_is_idempotent_and_keeps_decisions(session_factory):
    service = ImportService(session_factory)
    service.import_folders(DATA_DIRS)
    _decide(session_factory)
    report = service.import_folders(DATA_DIRS)
    assert report.status == "ok"
    assert report.orphan_decisions == []
    assert _count(session_factory, StateRow) == 70
    assert _count(session_factory, StopRow) == 20
    with session_factory() as s:
        decision = s.scalars(
            select(MasterDecisionRow).filter_by(machine_id="TPA-01", shift_id="S01", state_record_id="S01-D0")
        ).one_or_none()
        assert decision is not None and decision.category == "иное"


def test_partial_upload_replaces_only_supplied_tables(session_factory, dataset):
    service = ImportService(session_factory)
    service.import_folders(DATA_DIRS)
    s01 = dataset.filter_keys({dataset.shifts[0].key})
    notes = [replace(n, comment=n.comment + " (уточнено)") for n in s01.notes]
    report = service.import_dataset(Dataset(notes=notes, present={"notes"}), source="upload")
    assert report.status == "ok"
    assert _count(session_factory, StateRow) == 70  # states untouched


def test_orphan_decision_reported(session_factory, dataset):
    service = ImportService(session_factory)
    service.import_folders(DATA_DIRS)
    _decide(session_factory, rid="S01-D9")
    report = service.import_folders(DATA_DIRS)
    assert report.orphan_decisions == ["TPA-01/S01/S01-D9"]


def test_invalid_upload_is_rejected_without_writes(session_factory):
    service = ImportService(session_factory)
    report = service.import_dataset(Dataset(), source="empty")
    assert report.status == "rejected"
    assert _count(session_factory, StateRow) == 0
