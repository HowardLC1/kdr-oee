"""TPA emulator: replays a shift's event stream in accelerated virtual time.

The emulator owns its own EventEngine and feeds it the *same* DomainEvents the
CSV import produces (state change at the transition, output at cycle end, note
when the observation ends, OTK result at shift close). Every snapshot is computed
with the same domain functions as the shift review screen.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from fastapi.encoders import jsonable_encoder

from app.domain.events import DomainEvent
from app.domain.forecast import Forecast, forecast
from app.domain.matcher import MatchedStop, match_stops
from app.domain.oee import OEEResult, compute_oee
from app.domain.records import ShiftKey, ShiftRec
from app.engine.engine import EventEngine
from app.live.describe import EventView, describe
from app.services.shift_service import Timeline, timeline

log = logging.getLogger(__name__)

Status = Literal["paused", "playing", "finished"]
TICK_S = 0.2
MIN_SPEED, MAX_SPEED = 1, 600


@dataclass(frozen=True, slots=True)
class LiveSnapshot:
    session_id: str
    key: ShiftKey
    status: Status
    speed: float
    virtual_now: datetime
    shift_start: datetime
    shift_end: datetime
    events_applied: int
    events_total: int
    current_state: str | None
    current_since: datetime | None
    oee: OEEResult
    timeline: Timeline
    stops: list[MatchedStop]
    forecast: Forecast
    recent_events: list[EventView]


class EmulatorSession:
    def __init__(self, session_id: str, shift: ShiftRec, events: list[DomainEvent], speed: float = 60,
                 cavity_schedule: list[tuple[datetime, int]] | None = None) -> None:
        self.id = session_id
        self.shift = shift
        self._cavity_schedule = cavity_schedule or []
        self._events = sorted(events, key=lambda e: e.sort_key)
        self.speed = self._check_speed(speed)
        self.status: Status = "paused"
        self._subscribers: set[asyncio.Queue[str]] = set()
        self._task: asyncio.Task | None = None
        self._reset()
        self._apply_until(shift.start)

    # ---------- core (synchronous, deterministic, unit-tested) ----------

    @staticmethod
    def _check_speed(speed: float) -> float:
        if not MIN_SPEED <= speed <= MAX_SPEED:
            raise ValueError(f"скорость должна быть от {MIN_SPEED} до {MAX_SPEED}")
        return float(speed)

    def _reset(self) -> None:
        self._engine = EventEngine()
        self._cursor = 0
        self.virtual_now = self.shift.start
        self._recent: deque[EventView] = deque(maxlen=40)

    def _apply_until(self, t: datetime) -> int:
        applied = 0
        while self._cursor < len(self._events) and self._events[self._cursor].ts <= t:
            event = self._events[self._cursor]
            self._engine.apply(event)
            self._recent.append(describe(event))
            self._cursor += 1
            applied += 1
        self.virtual_now = t
        if self._cursor >= len(self._events):
            self.status = "finished"
        return applied

    def advance_to(self, t: datetime) -> int:
        return self._apply_until(max(self.virtual_now, min(t, self.shift.end)))

    def seek(self, t: datetime) -> None:
        t = max(self.shift.start, min(t, self.shift.end))
        was_playing = self.status == "playing"
        self._reset()
        self.status = "paused"
        self._apply_until(t)
        if was_playing and self.status != "finished":
            self.status = "playing"

    def play(self) -> None:
        if self.status == "finished":
            self.seek(self.shift.start)
        self.status = "playing"

    def pause(self) -> None:
        if self.status == "playing":
            self.status = "paused"

    def set_speed(self, speed: float) -> None:
        self.speed = self._check_speed(speed)

    @property
    def aggregate(self):
        agg = self._engine.get(self.shift.key)
        assert agg is not None
        return agg

    def forecast(self, restart_at: datetime | None = None) -> Forecast:
        cavities = next((value for at, value in reversed(self._cavity_schedule) if at <= self.virtual_now), None)
        return forecast(self.aggregate, self.virtual_now, restart_at, active_cavities=cavities)

    def snapshot(self, restart_at: datetime | None = None) -> LiveSnapshot:
        agg = self.aggregate
        now = self.virtual_now
        current = agg.current_interval
        return LiveSnapshot(
            session_id=self.id,
            key=self.shift.key,
            status=self.status,
            speed=self.speed,
            virtual_now=now,
            shift_start=self.shift.start,
            shift_end=self.shift.end,
            events_applied=self._cursor,
            events_total=len(self._events),
            current_state=str(current.state) if current else None,
            current_since=current.start if current else None,
            oee=compute_oee(agg, now),
            timeline=timeline(agg),
            stops=match_stops(agg, now),
            forecast=self.forecast(restart_at),
            recent_events=list(reversed(self._recent)),
        )

    # ---------- async runtime ----------

    def payload(self) -> str:
        return json.dumps(jsonable_encoder(self.snapshot()), ensure_ascii=False)

    def subscribe(self) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=4)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[str]) -> None:
        self._subscribers.discard(queue)

    def publish(self) -> None:
        if not self._subscribers:
            return
        data = self.payload()
        for queue in list(self._subscribers):
            if queue.full():
                try:
                    queue.get_nowait()  # drop the stale snapshot, keep the newest
                except asyncio.QueueEmpty:
                    pass
            queue.put_nowait(data)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.get_running_loop().create_task(self._run(), name=f"emulator-{self.id}")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _run(self) -> None:
        try:
            while True:
                await asyncio.sleep(TICK_S)
                if self.status == "playing":
                    self.advance_to(self.virtual_now + timedelta(seconds=TICK_S * self.speed))
                    self.publish()
        except asyncio.CancelledError:
            raise
        except Exception:  # pragma: no cover - keep the server alive, surface in logs
            log.exception("emulator %s crashed", self.id)
