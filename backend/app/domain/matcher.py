"""Stop matcher: STOP interval ↔ controller messages ↔ master notes.

Для жюри: так остановка станка связывается с сообщением контроллера и заметкой мастера —
именно эти две записи потом читает ИИ. Длительность всегда берётся из данных станка, а не из заметки.

Rules (README): a message belongs to a STOP when its time lies inside [start, end);
a note belongs to a STOP when the intervals intersect. Duration always comes from STOP.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from .aggregate import ShiftAggregate
from .records import MachineState, MessageRec, NoteRec, ShiftKey
from .timeutil import in_interval, overlaps


class MatchStatus(StrEnum):
    MATCHED = "matched"
    MESSAGE_ONLY = "message_only"
    NOTE_ONLY = "note_only"
    UNEXPLAINED = "unexplained"


@dataclass(frozen=True, slots=True)
class MatchedStop:
    key: ShiftKey
    record_id: str
    start: datetime
    end: datetime | None
    duration_s: float
    is_open: bool
    messages: tuple[MessageRec, ...]
    notes: tuple[NoteRec, ...]
    status: MatchStatus


def _status(has_message: bool, has_note: bool) -> MatchStatus:
    if has_message and has_note:
        return MatchStatus.MATCHED
    if has_message:
        return MatchStatus.MESSAGE_ONLY
    if has_note:
        return MatchStatus.NOTE_ONLY
    return MatchStatus.UNEXPLAINED


def match_stops(agg: ShiftAggregate, at: datetime | None = None) -> list[MatchedStop]:
    at = at or agg.now
    result: list[MatchedStop] = []
    for interval in agg.intervals:
        if interval.state != MachineState.STOP or interval.start > at:
            continue
        end = interval.end_or(at)
        messages = tuple(
            sorted(
                (m for m in agg.messages if in_interval(m.time, interval.start, end)),
                key=lambda m: m.time,
            )
        )
        notes = tuple(
            sorted(
                (n for n in agg.notes if overlaps(n.start, n.end, interval.start, end)),
                key=lambda n: n.start,
            )
        )
        result.append(
            MatchedStop(
                key=agg.key,
                record_id=interval.record_id,
                start=interval.start,
                end=interval.end,
                duration_s=max((end - interval.start).total_seconds(), 0.0),
                is_open=interval.is_open,
                messages=messages,
                notes=notes,
                status=_status(bool(messages), bool(notes)),
            )
        )
    return result
