from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth.policy import Permission as P
from app.auth.security import Identity, require
from app.api.deps import get_session
from app.services import material_service
from app.services.material_service import MaterialRequestIn, MaterialRequestPatch, MaterialRequestView

router = APIRouter(prefix="/api/material-requests", tags=["materials"])


@router.post("")
def create_request(body: MaterialRequestIn, session: Session = Depends(get_session),
                 user: Identity = Depends(require(P.REQUEST_MATERIAL))) -> MaterialRequestView:
    return material_service.create(session, body.model_copy(update={"actor": user.username}))


@router.patch("/{request_id}")
def update_request(request_id: int, body: MaterialRequestPatch,
                   session: Session = Depends(get_session),
                 user: Identity = Depends(require(P.DELIVER_MATERIAL))) -> MaterialRequestView:
    view = material_service.update(session, request_id, body.model_copy(update={"actor": user.username}))
    if view is None:
        raise HTTPException(404, "Заявка не найдена")
    return view


@router.get("", dependencies=[Depends(require(P.MATERIALS))])
def list_requests(machine_id: str | None = None, shift_id: str | None = None,
                  session: Session = Depends(get_session)) -> list[MaterialRequestView]:
    return material_service.list_for(session, machine_id, shift_id)
