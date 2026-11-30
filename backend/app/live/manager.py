"""Registry of live emulator sessions (in-memory, per server process)."""
from __future__ import annotations

import uuid
from collections import OrderedDict

from sqlalchemy.orm import Session, sessionmaker

from app.domain.records import ShiftKey
from app.engine.ordering import dataset_to_events
from app.live.emulator import EmulatorSession
from app.services import dataset_repo
from app.services.tooling_service import confirmed_cavities

MAX_SESSIONS = 16
MAX_PER_OWNER = 3  # one user opening tabs evicts only their own oldest sessions, never someone else's


class LiveManager:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._sessions: OrderedDict[str, tuple[str, EmulatorSession]] = OrderedDict()

    async def create(self, key: ShiftKey, speed: float, owner: str) -> EmulatorSession | None:
        with self._session_factory() as db:
            ds = dataset_repo.load_dataset(db, [key])
            schedule = confirmed_cavities(db, key)
        if not ds.shifts:
            return None
        session = EmulatorSession(uuid.uuid4().hex[:12], ds.shifts[0], dataset_to_events(ds), speed, schedule)
        own = [sid for sid, (who, _) in self._sessions.items() if who == owner]
        for sid in own[: max(0, len(own) - MAX_PER_OWNER + 1)]:
            await self.delete(sid)
        while len(self._sessions) >= MAX_SESSIONS:
            _, (_, oldest) = self._sessions.popitem(last=False)
            await oldest.stop()
        self._sessions[session.id] = (owner, session)
        session.start()
        return session

    def get(self, session_id: str, owner: str) -> EmulatorSession | None:
        found = self._sessions.get(session_id)
        return found[1] if found and found[0] == owner else None

    async def delete(self, session_id: str) -> bool:
        session = self._sessions.pop(session_id, None)
        if session is None:
            return False
        await session[1].stop()
        return True

    async def delete_owner(self, owner: str) -> None:
        for key, (registered_owner, _) in list(self._sessions.items()):
            if registered_owner == owner:
                await self.delete(key)

    async def shutdown(self) -> None:
        for session_id in list(self._sessions):
            await self.delete(session_id)
