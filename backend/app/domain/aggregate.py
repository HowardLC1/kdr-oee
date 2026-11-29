"""ShiftAggregate — the in-memory state of one machine shift, built only from events."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .errors import DomainError
from .events import (
    BreakScheduled,
    CycleCompleted,
    DomainEvent,
    MessageReceived,
    NoteAdded,
    QualityReported,
    ShiftClosed,
    ShiftOpened,
    StateEnded,
    StateStarted,
)
from .records import BreakRec, CycleRec, MachineState, MessageRec, NoteRec, QualityRec, ShiftRec


@dataclass(slots=True)
class Interval:
    record_id: str
    state: MachineState
    start: datetime
    end: datetime | None = None

    def end_or(self, at: datetime) -> datetime:
        return self.end if self.end is not None else at

    @property
    def is_open(self) -> bool:
        return self.end is None


class ShiftAggregate:
    def __init__(self, shift: ShiftRec) -> None:
        self.shift = shift
        self.breaks: list[BreakRec] = []
        self.intervals: list[Interval] = []
        self.cycles: list[CycleRec] = []
        self.messages: list[MessageRec] = []
        self.notes: list[NoteRec] = []
        self.quality: QualityRec | None = None
        self.closed = False
        self.now: datetime = shift.start

    @property
    def key(self):
        return self.shift.key

    @property
    def current_interval(self) -> Interval | None:
        for interval in reversed(self.intervals):
            if interval.is_open:
                return interval
        return None

    def apply(self, event: DomainEvent) -> None:
        if event.key != self.key:
            raise DomainError(f"event for {event.key} applied to {self.key}")
        if event.ts > self.now:
            self.now = event.ts

        match event:
            case ShiftOpened():
                raise DomainError(f"shift {self.key} already opened")
            case BreakScheduled(brk=brk):
                self.breaks.append(brk)
            case StateStarted(record_id=rid, state=state, ts=ts):
                self._close_open(ts)
                self.intervals.append(Interval(rid, state, ts))
            case StateEnded(record_id=rid, ts=ts):
                interval = next(
                    (i for i in reversed(self.intervals) if i.record_id == rid and i.is_open), None
                )
                if interval is None:
                    raise DomainError(f"{self.key}: state {rid} ended without being started")
                interval.end = ts
            case CycleCompleted(cycle=cycle):
                self.cycles.append(cycle)
            case MessageReceived(message=message):
                self.messages.append(message)
            case NoteAdded(note=note):
                self.notes.append(note)
            case QualityReported(quality=quality):
                self.quality = quality
            case ShiftClosed(ts=ts):
                self._close_open(ts)
                self.closed = True
            case _:
                raise DomainError(f"unsupported event {event.event_type}")

    def _close_open(self, ts: datetime) -> None:
        for interval in self.intervals:
            if interval.is_open:
                interval.end = ts
