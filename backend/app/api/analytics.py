from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.auth.policy import Permission as P
from app.auth.security import Identity, require
from app.api.deps import get_session
from app.services import analytics_service
from app.domain.records import ShiftKey
from app.services.analytics_service import (
    AnalyticsService,
    RepairHistory,
    RepairLinkIn,
    ShiftComparison,
    ClusterConfirm,
    Improvement,
    ImprovementIn,
    LossCluster,
    PlanReport,
    RecurringLosses,
)
from app.services.review_service import ReviewService

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


def get_analytics(request: Request) -> AnalyticsService:
    return AnalyticsService(ReviewService(request.app.state.ai))


@router.get("/recurring-losses", dependencies=[Depends(require(P.LOSSES))])
def recurring_losses(machine_id: str | None = None, session: Session = Depends(get_session),
                     svc: AnalyticsService = Depends(get_analytics)) -> RecurringLosses:
    """Idea 04: similar master notes grouped per machine, with minutes and share of STOP time."""
    return svc.recurring_losses(session, machine_id)


@router.post("/recurring-losses/{cluster_id}/confirm")
def confirm_cluster(cluster_id: str, body: ClusterConfirm, session: Session = Depends(get_session),
                    svc: AnalyticsService = Depends(get_analytics),
                 user: Identity = Depends(require(P.DECIDE))) -> LossCluster:
    cluster = svc.confirm_cluster(session, cluster_id, body.model_copy(update={"actor": user.username}))
    if cluster is None:
        raise HTTPException(404, "Кластер не найден")
    return cluster


@router.get("/plan", dependencies=[Depends(require(P.PLAN))])
def plan(session: Session = Depends(get_session), svc: AnalyticsService = Depends(get_analytics)) -> PlanReport:
    """Ideas 06/07: plan vs OTK-accepted output per product and day."""
    return svc.plan(session)


@router.post("/improvements")
def create_improvement(body: ImprovementIn, session: Session = Depends(get_session),
                 user: Identity = Depends(require(P.IMPROVEMENTS))) -> Improvement:
    return analytics_service.create_improvement(session, body, user.username)


@router.get("/improvements", dependencies=[Depends(require(P.LOSSES))])
def list_improvements(machine_id: str | None = None, session: Session = Depends(get_session)) -> list[Improvement]:
    return analytics_service.list_improvements(session, machine_id)


@router.get("/repairs", dependencies=[Depends(require(P.REPAIRS))])
def repairs(machine_id: str | None = None, session: Session = Depends(get_session),
            svc: AnalyticsService = Depends(get_analytics)) -> list[RepairHistory]:
    """Idea 05: repeated fault signal + similar repair note on one machine."""
    return analytics_service.repair_histories(svc, session, machine_id)


@router.get("/repairs/for-stop/{machine_id}/{shift_id}/{record_id}", dependencies=[Depends(require(P.REPAIRS))])
def repairs_for_stop(machine_id: str, shift_id: str, record_id: str, session: Session = Depends(get_session),
                     svc: AnalyticsService = Depends(get_analytics)) -> RepairHistory | None:
    return analytics_service.repair_history_for_stop(svc, session, ShiftKey(machine_id, shift_id), record_id)


@router.post("/repairs/{cluster_id}/link")
def link_repairs(cluster_id: str, body: RepairLinkIn, session: Session = Depends(get_session),
                 svc: AnalyticsService = Depends(get_analytics),
                 user: Identity = Depends(require(P.LINK_REPAIRS))) -> RepairHistory:
    history = analytics_service.link_repairs(svc, session, cluster_id, body.model_copy(update={"actor": user.username}))
    if history is None:
        raise HTTPException(404, "История ремонтов не найдена")
    return history


def _key(value: str) -> ShiftKey:
    machine, _, shift = value.partition("/")
    if not machine or not shift:
        raise HTTPException(422, f"Ожидается machine_id/shift_id, получено {value!r}")
    return ShiftKey(machine, shift)


@router.get("/compare", dependencies=[Depends(require(P.COMPARE))])
def compare_shifts(a: str, b: str, session: Session = Depends(get_session),
                   svc: AnalyticsService = Depends(get_analytics)) -> ShiftComparison:
    """Idea 08: Δgood between shifts A and B split into stops, speed and rejects (item-equivalents)."""
    result = analytics_service.compare_shifts(svc, session, _key(a), _key(b))
    if result is None:
        raise HTTPException(404, "Смена не найдена")
    return result
