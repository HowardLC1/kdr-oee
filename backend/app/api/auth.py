from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.api.deps import get_session
from app.auth.policy import ROLE_LABELS
from app.auth.security import COOKIE, DUMMY_PASSWORD_HASH, Identity, current_user, identity, session_key, verify_password
from app.db.models import AccountRow, LoginSessionRow

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class DemoLogin(BaseModel):
    role: str = Field(max_length=32)


@router.get("/options")
def options(request: Request) -> dict[str, dict[str, str]]:
    return {"demo_roles": ROLE_LABELS if request.app.state.settings.demo_mode else {}}


@router.get("/me")
def me(user: Identity = Depends(current_user)) -> Identity:
    return user


def _close_session(request: Request, db: Session) -> None:
    token = request.cookies.get(COOKIE)
    if token and len(token) <= 128:
        db.execute(delete(LoginSessionRow).where(LoginSessionRow.token_hash == session_key(token)))


def _start_session(request: Request, response: Response, db: Session, user: Identity) -> Identity:
    now = datetime.now(timezone.utc)
    seconds = request.app.state.settings.session_hours * 3600
    raw = token_urlsafe(32)
    _close_session(request, db)
    db.execute(delete(LoginSessionRow).where(LoginSessionRow.expires_at <= now))
    db.add(LoginSessionRow(token_hash=session_key(raw), username=user.username,
                           demo_role=user.role if user.demo else None, expires_at=now + timedelta(seconds=seconds)))
    db.commit()
    response.set_cookie(COOKIE, raw, max_age=seconds, httponly=True, samesite="lax",
                        secure=request.app.state.settings.secure_cookie or request.url.scheme == "https")
    return user


@router.post("/login")
def login(body: Login, request: Request, response: Response,
          db: Session = Depends(get_session)) -> Identity:
    account = db.get(AccountRow, body.username.strip().lower())
    valid = verify_password(body.password, account.password_hash if account else DUMMY_PASSWORD_HASH)
    if not (account and account.active and valid):
        raise HTTPException(401, "Неверный логин или пароль")
    return _start_session(request, response, db, identity(account.username, account.name, account.role))


@router.post("/demo")
def demo(body: DemoLogin, request: Request, response: Response,
         db: Session = Depends(get_session)) -> Identity:
    if not request.app.state.settings.demo_mode or body.role not in ROLE_LABELS:
        raise HTTPException(404, "Роль демонстрации недоступна")
    return _start_session(request, response, db,
                          identity(f"demo-{body.role}", ROLE_LABELS[body.role], body.role, demo=True))


@router.post("/logout")
async def logout(request: Request, response: Response, db: Session = Depends(get_session)) -> dict[str, bool]:
    token = request.cookies.get(COOKIE)
    if token:
        await request.app.state.live.delete_owner(session_key(token))
    _close_session(request, db)
    db.commit()
    response.delete_cookie(COOKIE)
    return {"ok": True}
