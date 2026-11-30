"""Import pipeline: Dataset → validation → events → EventEngine → persistence.

Re-import is idempotent: raw rows of touched shifts are replaced, derived stops
are recomputed, master decisions and AI analyses are left untouched.
`dry_run=True` runs the exact same pipeline inside a transaction and rolls it back,
so the master can preview what an upload would change.
"""
from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import ImportBatchRow, MasterDecisionRow
from app.domain.errors import DomainError
from app.domain.matcher import match_stops
from app.domain.oee import compute_oee
from app.domain.records import Dataset, ShiftKey
from app.engine.engine import EventEngine
from app.engine.ordering import dataset_to_events
from app.ingest.csv_reader import ParseIssue, read_folder
from app.ingest.validate import check_consistency, check_duplicates
from app.services import dataset_repo

from app.services.workflow import audit

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ShiftFigures:
    good: int | None
    oee: float | None
    stop_min: float
    stops: int
    preliminary: bool


@dataclass(frozen=True, slots=True)
class ShiftChange:
    shift: str
    product: str
    existed: bool
    before: ShiftFigures | None
    after: ShiftFigures


@dataclass
class ImportReport:
    status: Literal["ok", "rejected"]
    source: str
    dry_run: bool = False
    batch_id: int | None = None
    shifts: list[str] = field(default_factory=list)
    rows: dict[str, int] = field(default_factory=dict)
    tables: list[str] = field(default_factory=list)
    issues: list[ParseIssue] = field(default_factory=list)
    changes: list[ShiftChange] = field(default_factory=list)
    decisions_kept: int = 0
    orphan_decisions: list[str] = field(default_factory=list)

    @property
    def errors(self) -> list[ParseIssue]:
        return [i for i in self.issues if i.level == "error"]


def _figures(engine: EventEngine, key: ShiftKey) -> ShiftFigures | None:
    agg = engine.get(key)
    if agg is None:
        return None
    res = compute_oee(agg)
    return ShiftFigures(res.output.good_pcs, res.ratios.oee, res.times.stop_min, len(match_stops(agg)),
                        res.coverage.preliminary)


class ImportService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def import_dataset(
        self, ds: Dataset, source: str, parse_issues: list[ParseIssue] | None = None, dry_run: bool = False,
        actor: str | None = None,
    ) -> ImportReport:
        issues = list(parse_issues or []) + check_duplicates(ds)
        keys = ds.keys()
        report = ImportReport(
            status="ok", source=source, dry_run=dry_run, shifts=sorted(str(k) for k in keys),
            rows=ds.counts(), tables=sorted(ds.present), issues=issues,
        )
        if not keys:
            issues.append(ParseIssue(source, None, None, "нет данных для импорта: ни одной строки в известных файлах"))
        if report.errors:
            report.status = "rejected"
            return report

        started = datetime.now(timezone.utc)
        session = self._session_factory()
        try:
            existing = dataset_repo.load_dataset(session, keys)
            before = EventEngine()
            before.apply_all(dataset_to_events(existing))

            merged = existing.override(ds)
            issues += check_consistency(merged)
            if report.errors:
                report.status = "rejected"
                return report

            engine = EventEngine()
            try:
                engine.apply_all(dataset_to_events(merged))
            except DomainError as exc:
                issues.append(ParseIssue(source, None, None, str(exc)))
                report.status = "rejected"
                return report

            existing_keys = {s.key for s in existing.shifts}
            for key in sorted(keys):
                after = _figures(engine, key)
                if after is not None:
                    report.changes.append(ShiftChange(
                        shift=str(key), product=engine.get(key).shift.product, existed=key in existing_keys,
                        before=_figures(before, key), after=after,
                    ))

            dataset_repo.replace_raw(session, merged, keys)
            for key in keys:
                agg = engine.get(key)
                if agg is not None:
                    dataset_repo.replace_stops(session, key, match_stops(agg))
            session.flush()
            pairs = [(k.machine_id, k.shift_id) for k in keys]
            report.decisions_kept = session.scalar(
                select(func.count()).select_from(MasterDecisionRow)
                .where(tuple_(MasterDecisionRow.machine_id, MasterDecisionRow.shift_id).in_(pairs))
            ) or 0
            report.orphan_decisions = dataset_repo.orphan_decisions(session, keys)
            report.decisions_kept -= len(report.orphan_decisions)

            if dry_run:
                session.rollback()
                return report

            batch = ImportBatchRow(
                source=source,
                started_at=started,
                finished_at=datetime.now(timezone.utc),
                status=report.status,
                report={
                    "shifts": report.shifts,
                    "rows": report.rows,
                    "tables": report.tables,
                    "issues": [asdict(i) for i in issues],
                    "decisions_kept": report.decisions_kept,
                    "orphan_decisions": report.orphan_decisions,
                    "changes": [asdict(c) for c in report.changes],
                },
            )
            session.add(batch)
            session.flush()
            if actor:
                audit(session, actor, "import.commit", str(batch.id), {"source": source, "shifts": report.shifts})
            session.commit()
            report.batch_id = batch.id
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

        log.info("import %s: %s shifts, %s", source, len(keys), report.rows)
        return report

    def import_folders(self, folders: list[Path], *, actor: str | None = None) -> ImportReport:
        combined = Dataset()
        issues: list[ParseIssue] = []
        for folder in folders:
            ds, folder_issues = read_folder(folder)
            combined = combined.concat(ds)
            issues += folder_issues
        return self.import_dataset(combined, source=";".join(str(f) for f in folders), parse_issues=issues, actor=actor)
