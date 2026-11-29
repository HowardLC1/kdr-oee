"""Live emulator API: REST for control, SSE for the snapshot stream."""
from __future__ import annotations

import asyncio
from datetime import datetime, time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.domain.forecast import Forecast, forecast
from app.domain.records import ShiftKey
from app.live.emulator import MAX_SPEED, MIN_SPEED, EmulatorSession, LiveSnapshot
from app.live.manager import LiveManager

router = APIRouter(prefix="/api/live", tags=["live"])
HEARTBEAT_S = 15


class CreateSession(BaseModel):
    machine_id: str = "TPA-01"
    shift_id: str = "S01"
    speed: float = Field(default=60, ge=MIN_SPEED, le=MAX_SPEED)
    autoplay: bool = False


class Control(BaseModel):
    action: Literal["play", "pause", "seek", "speed"]
    t: str | None = Field(default=None, description="HH:MM[:SS] (shift-local) or ISO timestamp")
    speed: float | None = Field(default=None, ge=MIN_SPEED, le=MAX_SPEED)


def _manager(request: Request) -> LiveManager:
    return request.app.state.live


def _session(request: Request, session_id: str) -> EmulatorSession:
    session = _manager(request).get(session_id)
    if session is None:
        raise HTTPException(404, "Сессия эмулятора не найдена")
    return session


def parse_shift_time(session: EmulatorSession, value: str) -> datetime:
    """Accept '14:05' on the shift date (shift timezone) or a full ISO timestamp with offset."""
    try:
        if len(value) <= 8:
            t = time.fromisoformat(value)
            return session.shift.start.replace(hour=t.hour, minute=t.minute, second=t.second, microsecond=0)
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            raise ValueError("naive")
        return dt
    except ValueError as exc:
        raise HTTPException(422, f"Неверное время: {value!r}") from exc


@router.post("/sessions")
async def create_session(body: CreateSession, request: Request) -> LiveSnapshot:
    session = await _manager(request).create(ShiftKey(body.machine_id, body.shift_id), body.speed)
    if session is None:
        raise HTTPException(404, f"Смена {body.machine_id}/{body.shift_id} не найдена")
    if body.autoplay:
        session.play()
    return session.snapshot()


# Endpoints that touch an EmulatorSession are `async def` on purpose: they then run on the event loop,
# the same thread as the emulator task, so seek/play/publish never interleave with a tick.
@router.get("/sessions/{session_id}")
async def get_snapshot(session_id: str, request: Request) -> LiveSnapshot:
    return _session(request, session_id).snapshot()


@router.post("/sessions/{session_id}/control")
async def control(session_id: str, body: Control, request: Request) -> LiveSnapshot:
    session = _session(request, session_id)
    match body.action:
        case "play":
            session.play()
        case "pause":
            session.pause()
        case "seek":
            if not body.t:
                raise HTTPException(422, "Для перехода нужно время t")
            session.seek(parse_shift_time(session, body.t))
        case "speed":
            if body.speed is None:
                raise HTTPException(422, "Нужна скорость")
            session.set_speed(body.speed)
    session.publish()
    return session.snapshot()


@router.get("/sessions/{session_id}/forecast")
async def get_forecast(session_id: str, request: Request, restart_at: str | None = None) -> Forecast:
    session = _session(request, session_id)
    restart = parse_shift_time(session, restart_at) if restart_at else None
    return forecast(session.aggregate, session.virtual_now, restart)


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str, request: Request) -> dict:
    if not await _manager(request).delete(session_id):
        raise HTTPException(404, "Сессия эмулятора не найдена")
    return {"deleted": session_id}


@router.get("/sessions/{session_id}/stream")
async def stream(session_id: str, request: Request) -> StreamingResponse:
    """Server-Sent Events: a `snapshot` message on every tick while playing, comments as heartbeat."""
    session = _session(request, session_id)
    queue = session.subscribe()

    async def events():
        try:
            yield f"event: snapshot\ndata: {session.payload()}\n\n"
            while not await request.is_disconnected():
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_S)
                except TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                yield f"event: snapshot\ndata: {data}\n\n"
        finally:
            session.unsubscribe(queue)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
