from __future__ import annotations

from dataclasses import dataclass

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_session

router = APIRouter(prefix="/api", tags=["system"])


@dataclass(frozen=True, slots=True)
class Health:
    status: str
    db: bool
    llm_configured: bool
    llm_model: str | None
    ai_provider: str


@router.get("/health")
def health(request: Request, session: Session = Depends(get_session)) -> Health:
    settings = request.app.state.settings
    session.execute(text("SELECT 1"))
    return Health(
        status="ok",
        db=True,
        llm_configured=settings.llm_configured,
        llm_model=settings.llm_model if settings.llm_configured else None,
        ai_provider="llm" if settings.llm_configured else "rules",
    )
