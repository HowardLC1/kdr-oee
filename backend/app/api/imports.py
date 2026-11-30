"""CSV upload: validate (dry run) or import; history of batches; expected schema."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.db.models import ImportBatchRow
from app.ingest.csv_reader import SPECS, read_files
from app.services.import_service import ImportReport, ImportService

from app.auth.policy import Permission as P
from app.auth.security import Identity, require

router = APIRouter(prefix="/api/imports", tags=["imports"], dependencies=[Depends(require(P.IMPORT))])

MAX_FILES = 40
MAX_TOTAL_BYTES = 25 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class TableSchema:
    file: str
    columns: tuple[str, ...]
    key: str
    description: str


SCHEMA_NOTES = {
    "shifts": ("machine_id, shift_id", "Сменное задание: изделие, план годных, норматив цикла, гнёзда"),
    "planned_breaks": ("machine_id, shift_id, start", "Плановые перерывы"),
    "states": ("machine_id, shift_id, record_id", "Интервалы RUN / STOP / BREAK / NO_SIGNAL"),
    "messages": ("machine_id, shift_id, record_id", "Сообщения контроллера"),
    "notes": ("machine_id, shift_id, record_id", "Заметки мастера"),
    "cycles": ("machine_id, shift_id, cycle_no", "Завершённые циклы"),
    "quality": ("machine_id, shift_id, scope", "Сводка ОТК: выпуск и брак"),
}


@dataclass(frozen=True, slots=True)
class ImportBatch:
    id: int
    source: str
    started_at: datetime
    status: str
    shifts: list[str]
    rows: dict[str, Any]
    issues_count: int
    decisions_kept: int | None


@router.get("/schema")
def schema() -> list[TableSchema]:
    return [TableSchema(spec.filename, spec.columns, *SCHEMA_NOTES[name]) for name, spec in SPECS.items()]


@router.post("")
async def upload(
    request: Request,
    files: list[UploadFile] = File(..., description="CSV-файлы; имя файла определяет таблицу"),
    dry_run: bool = Query(False, description="только проверить, ничего не записывать"),
    user: Identity = Depends(require(P.IMPORT)),
) -> ImportReport:
    if len(files) > MAX_FILES:
        raise HTTPException(413, f"Слишком много файлов: {len(files)} > {MAX_FILES}")
    payload: list[tuple[str, bytes]] = []
    remaining = MAX_TOTAL_BYTES
    for f in files:
        # Read at most the remaining budget + 1 byte: an oversized upload is rejected without loading it whole.
        raw = await f.read(remaining + 1)
        if len(raw) > remaining:
            raise HTTPException(413, "Суммарный размер файлов больше 25 МБ")
        remaining -= len(raw)
        payload.append((f.filename or "без имени.csv", raw))
    source = "upload: " + ", ".join(name for name, _ in payload)

    def run() -> ImportReport:
        ds, issues = read_files(payload)
        return ImportService(request.app.state.session_factory).import_dataset(
            ds, source=source[:480], parse_issues=issues, dry_run=dry_run, actor=user.username,
        )

    # Parsing and recomputing shifts is CPU work: keep it off the event loop so live SSE streams keep ticking.
    return await run_in_threadpool(run)


@router.post("/default")
def reimport_default(request: Request, user: Identity = Depends(require(P.IMPORT))) -> ImportReport:
    """Re-import the bundled CSV folders (KDR_OEE_Teams). Master decisions are preserved."""
    return ImportService(request.app.state.session_factory).import_folders(request.app.state.settings.data_dirs, actor=user.username)


@router.get("")
def history(limit: int = Query(20, ge=1, le=200), session: Session = Depends(get_session)) -> list[ImportBatch]:
    rows = session.scalars(select(ImportBatchRow).order_by(ImportBatchRow.id.desc()).limit(limit))
    return [
        ImportBatch(
            id=r.id, source=r.source, started_at=r.started_at, status=r.status,
            shifts=r.report.get("shifts", []), rows=r.report.get("rows", {}),
            issues_count=len(r.report.get("issues", [])), decisions_kept=r.report.get("decisions_kept"),
        )
        for r in rows
    ]
