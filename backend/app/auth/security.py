"""Password and opaque session primitives. Persist only hashes."""
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request

from app.auth.policy import ROLE_LABELS, ROLE_PERMISSIONS, Permission
from app.db.models import AccountRow, LoginSessionRow

COOKIE = "kdr_session"


@dataclass(frozen=True, slots=True)
class Identity:
    username: str
    name: str
    role: str
    role_label: str
    permissions: list[Permission]
    demo: bool


def identity(username: str, name: str, role: str, *, demo: bool = False) -> Identity:
    return Identity(username, name, role, ROLE_LABELS[role], sorted(ROLE_PERMISSIONS[role]), demo)


def session_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    return f"{salt}.{_derive(password, salt).hex()}"


def _derive(password: str, salt: str) -> bytes:
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1,
                          maxmem=64 * 1024 * 1024)


def verify_password(password: str, stored: str) -> bool:
    salt, sep, digest = stored.partition(".")
    try:
        derived = _derive(password, salt).hex()
    except ValueError:  # damaged hash in the DB: refuse the login instead of a 500
        return False
    return bool(sep) and hmac.compare_digest(derived, digest)


DUMMY_PASSWORD_HASH = hash_password(secrets.token_hex(32))


def current_user(request: Request) -> Identity:
    token = request.cookies.get(COOKIE)
    if not token or len(token) > 128:
        raise HTTPException(401, "Войдите в систему")
    with request.app.state.session_factory() as db:
        login = db.get(LoginSessionRow, session_key(token))
        if login and login.expires_at > datetime.now(timezone.utc):
            if login.demo_role:
                if request.app.state.settings.demo_mode and login.demo_role in ROLE_PERMISSIONS:
                    return identity(login.username, ROLE_LABELS[login.demo_role], login.demo_role, demo=True)
            else:
                account = db.get(AccountRow, login.username)
                if account and account.active and account.role in ROLE_PERMISSIONS:
                    return identity(account.username, account.name, account.role)
    raise HTTPException(401, "Сеанс завершён. Войдите в систему")


def require(permission: Permission):
    def check(user: Identity = Depends(current_user)) -> Identity:
        if permission not in user.permissions:
            raise HTTPException(403, "Для этой операции недостаточно прав")
        return user

    return check
