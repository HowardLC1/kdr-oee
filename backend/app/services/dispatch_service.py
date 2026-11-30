from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.models import DispatchTaskRow, ShiftRow, StateRow
from app.domain.concurrent_stops import ConcurrentStops, summarize
from app.domain.matcher import match_stops
from app.domain.records import MachineState, ShiftKey
from app.services.shift_service import ShiftListItem, load_aggregates
from app.services.workflow import WorkflowError, audit

Assignee = Literal["operator", "mechanic", "technologist", "quality"]
Status = Literal["assigned", "accepted", "done"]


class AssignTask(BaseModel):
    assignee_role: Assignee
    note: str = Field(default="", max_length=500)


class TaskProgress(BaseModel):
    status: Literal["accepted", "done"]


@dataclass(frozen=True, slots=True)
class Task:
    machine_id: str
    shift_id: str
    record_id: str
    assignee_role: Assignee
    status: Status
    note: str
    updated_at: datetime

    @classmethod
    def from_row(cls, row: DispatchTaskRow) -> "Task":
        return cls(row.machine_id, row.shift_id, row.record_id, row.assignee_role,
                   row.status, row.note, row.updated_at)


@dataclass(frozen=True, slots=True)
class Dispatch:
    dates: list[date]
    day: date | None
    result: ConcurrentStops
    tasks: list[Task]


@dataclass(frozen=True, slots=True)
class Overview:
    dispatch: Dispatch
    shifts: list[ShiftListItem]
    pending_material_requests: int


def read_dispatch(session: Session, requested: date | None, task_role: str | None = None) -> Dispatch:
    shifts = session.execute(select(ShiftRow.machine_id, ShiftRow.shift_id, ShiftRow.start_ts)).all()
    dates = sorted({s.start_ts.date() for s in shifts})
    day = requested or (dates[0] if dates else None)
    keys = [ShiftKey(s.machine_id, s.shift_id) for s in shifts if s.start_ts.date() == day]
    if not keys:
        return Dispatch(dates, day, summarize([]), [])
    engine = load_aggregates(session, keys)
    stops = [stop for key in keys for stop in match_stops(engine.get(key))]
    tasks = []
    for stop in stops:
        row = session.get(DispatchTaskRow, _identity(stop.key.machine_id, stop.key.shift_id, stop.record_id))
        if row and (task_role is None or task_role == row.assignee_role):
            tasks.append(Task.from_row(row))
    return Dispatch(dates, day, summarize(stops), tasks)


def _identity(machine: str, shift: str, record: str) -> dict[str, str]:
    return {"machine_id": machine, "shift_id": shift, "record_id": record}


def assign(session: Session, machine: str, shift: str, record: str, body: AssignTask, actor: str) -> Task:
    key = _identity(machine, shift, record)
    stop = session.get(StateRow, key)
    if not stop or stop.state != MachineState.STOP:
        raise WorkflowError(404, "Остановка не найдена")
    row = session.get(DispatchTaskRow, key)
    if row:
        raise WorkflowError(409, "Для этой остановки уже назначена задача")
    row = DispatchTaskRow(machine_id=machine, shift_id=shift, record_id=record,
                          assignee_role=body.assignee_role, note=body.note, status="assigned",
                          updated_at=datetime.now(timezone.utc))
    session.add(row)
    audit(session, actor, "dispatch.assign", f"{machine}/{shift}/{record}", body.model_dump())
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise WorkflowError(409, "Для этой остановки уже назначена задача") from exc
    return Task.from_row(row)


def progress(session: Session, machine: str, shift: str, record: str, status: Status,
             actor: str, allowed_role: str | None) -> Task:
    key = _identity(machine, shift, record)
    row = session.get(DispatchTaskRow, key)
    if row is None or (allowed_role is not None and row.assignee_role != allowed_role):
        raise WorkflowError(404, "Задача не найдена")
    previous = row.status
    expected = {"accepted": "assigned", "done": "accepted"}[status]
    if previous == status:
        return Task.from_row(row)
    if previous != expected:
        raise WorkflowError(409, "Сначала примите задачу в работу")
    changed = session.execute(update(DispatchTaskRow).where(
        DispatchTaskRow.machine_id == machine, DispatchTaskRow.shift_id == shift,
        DispatchTaskRow.record_id == record, DispatchTaskRow.status == expected,
    ).values(status=status, updated_at=datetime.now(timezone.utc)))
    if changed.rowcount != 1:
        raise WorkflowError(409, "Статус уже изменился. Обновите список")
    audit(session, actor, "dispatch.progress", f"{machine}/{shift}/{record}", {"status": status}, {"status": previous})
    session.commit()
    session.refresh(row)
    return Task.from_row(row)
