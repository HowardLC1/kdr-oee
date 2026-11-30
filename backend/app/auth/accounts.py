"""Run from backend: python -m app.auth.accounts --help."""
import argparse
import getpass
import re

from sqlalchemy import delete

from app.auth.policy import ROLE_LABELS
from app.auth.security import hash_password
from app.config import get_settings
from app.db.models import AccountRow, LoginSessionRow
from app.db.session import init_db, make_engine, make_session_factory


def main() -> None:
    parser = argparse.ArgumentParser(description="Управление учётными записями KDR OEE")
    sub = parser.add_subparsers(dest="action", required=True)
    upsert = sub.add_parser("set", help="Создать или обновить учётную запись")
    upsert.add_argument("username")
    upsert.add_argument("--name", required=True)
    upsert.add_argument("--role", choices=ROLE_LABELS, required=True)
    sub.add_parser("disable", help="Отключить запись и закрыть её сеансы").add_argument("username")
    args = parser.parse_args()
    username = args.username.lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,63}", username):
        parser.error("Логин должен содержать 3–64 латинских символа, цифры или ._-")
    if args.action == "set":
        if not args.name.strip() or len(args.name) > 100:
            parser.error("Введите имя длиной до 100 символов")
        password = getpass.getpass("Пароль (от 12 символов): ")
        if not 12 <= len(password) <= 256 or password != getpass.getpass("Повторите пароль: "):
            parser.error("Проверьте длину пароля и совпадение")
    engine = make_engine(get_settings().database_url)
    init_db(engine)
    factory = make_session_factory(engine)
    with factory.begin() as db:
        if args.action == "set":
            db.merge(AccountRow(username=username, name=args.name.strip(), role=args.role,
                                password_hash=hash_password(password), active=True))
        else:
            row = db.get(AccountRow, username)
            if row is None:
                parser.error("Учётная запись не найдена")
            row.active = False
        db.execute(delete(LoginSessionRow).where(LoginSessionRow.username == username,
                                                 LoginSessionRow.demo_role.is_(None)))
    print(f"Учётная запись {username} обновлена.")


if __name__ == "__main__":
    main()
