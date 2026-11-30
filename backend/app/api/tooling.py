from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.auth.policy import Permission as P
from app.auth.security import Identity, require
from app.domain.records import Dataset, QualityRec, ShiftKey
from app.services import tooling_service as svc
from app.services.import_service import ImportReport, ImportService
from app.services.workflow import WorkflowError

router = APIRouter(prefix="/api/tooling", tags=["tooling"], dependencies=[Depends(require(P.TOOLING))])


@router.get("/{machine}/{shift}")
def workbench(machine: str, shift: str, db: Session = Depends(get_session)) -> svc.Workbench:
    return svc.read(db, ShiftKey(machine, shift))


@router.post("/molds", status_code=201)
def add_mold(body: svc.Mold, db: Session = Depends(get_session), user: Identity = Depends(require(P.MOLD))) -> svc.Mold:
    return svc.add_mold(db, body, user.username)


@router.post("/{machine}/{shift}/setups", status_code=201)
def add_setup(machine: str, shift: str, body: svc.SetupIn, db: Session = Depends(get_session),
              user: Identity = Depends(require(P.MOLD))) -> svc.Setup:
    return svc.add_setup(db, ShiftKey(machine, shift), body, user.username)


@router.post("/{machine}/{shift}/counts", status_code=201)
def add_count(machine: str, shift: str, body: svc.CountIn, db: Session = Depends(get_session),
              user: Identity = Depends(require(P.MOLD))) -> svc.Count:
    return svc.add_count(db, ShiftKey(machine, shift), body, user.username)


@router.post("/{machine}/{shift}/changeovers/{record}", status_code=201)
def add_changeover(machine: str, shift: str, record: str, body: svc.ChangeoverIn, db: Session = Depends(get_session),
                   user: Identity = Depends(require(P.CHANGEOVER))) -> svc.Changeover:
    return svc.add_changeover(db, ShiftKey(machine, shift), record, body, user.username)


@router.post("/{machine}/{shift}/changeovers/{record}/accept")
def acceptance(machine: str, shift: str, record: str, body: svc.AcceptanceIn, db: Session = Depends(get_session),
               user: Identity = Depends(require(P.QUALITY))) -> svc.Changeover:
    return svc.accept(db, ShiftKey(machine, shift), record, body, user.username)


@router.post("/{machine}/{shift}/defects", status_code=201)
def add_defect(machine: str, shift: str, body: svc.DefectIn, db: Session = Depends(get_session),
               user: Identity = Depends(require(P.QUALITY))) -> svc.Defect:
    return svc.add_defect(db, ShiftKey(machine, shift), body, user.username)

@router.post("/{machine}/{shift}/quality-summary")
def save_quality_summary(machine: str, shift: str, body: svc.QualitySummaryIn, request: Request,
                         user: Identity = Depends(require(P.QUALITY))) -> ImportReport:
    key = ShiftKey(machine, shift)
    result = ImportService(request.app.state.session_factory).import_dataset(
        Dataset(quality=[QualityRec(key, body.scope, body.produced, body.rejected)], present={"quality"}),
        source=f"ОТК · {user.username} · {body.source}", actor=user.username, mode="append",
    )
    if result.status != "ok":
        raise WorkflowError(422, "Сводка ОТК отклонена. Проверьте данные смены и объём выпуска")
    return result
