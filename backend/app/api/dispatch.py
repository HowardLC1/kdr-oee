from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.auth.policy import Permission as P
from app.auth.security import Identity, require
from app.db.models import MaterialRequestRow
from app.services import dispatch_service as svc
from app.services.shift_service import list_shifts

router = APIRouter(prefix="/api", tags=["dispatch"])


@router.get("/overview", dependencies=[Depends(require(P.OVERVIEW))])
def overview(day: date | None = None, db: Session = Depends(get_session)) -> svc.Overview:
    dispatch = svc.read_dispatch(db, day)
    shifts = [shift for shift in list_shifts(db) if shift.start.date() == dispatch.day]
    pending = db.scalar(select(func.count()).select_from(MaterialRequestRow).where(
        MaterialRequestRow.status.in_(("requested", "confirmed"))))
    return svc.Overview(dispatch, shifts, pending)


@router.get("/dispatch")
def dispatch(day: date | None = None, db: Session = Depends(get_session),
             user: Identity = Depends(require(P.COORDINATE))) -> svc.Dispatch:
    return svc.read_dispatch(db, day, None if P.ASSIGN in user.permissions else user.role)


@router.post("/dispatch/{machine}/{shift}/{record}/task")
def assign(machine: str, shift: str, record: str, body: svc.AssignTask, db: Session = Depends(get_session),
           user: Identity = Depends(require(P.ASSIGN))) -> svc.Task:
    return svc.assign(db, machine, shift, record, body, user.username)


@router.patch("/dispatch/{machine}/{shift}/{record}/task")
def progress(machine: str, shift: str, record: str, body: svc.TaskProgress, db: Session = Depends(get_session),
             user: Identity = Depends(require(P.TASK_STATUS))) -> svc.Task:
    return svc.progress(db, machine, shift, record, body.status, user.username,
                        None if P.ASSIGN in user.permissions else user.role)
