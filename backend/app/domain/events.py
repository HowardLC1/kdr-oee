"""Domain events — the single language spoken by CSV import and the live emulator.

Events are totally ordered by (ts, KIND, seq). KIND encodes the tie-break for
events sharing a timestamp: a cycle finishing at 09:40:00 belongs to the RUN
interval that ends at 09:40:00, and that interval closes before the STOP opens.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from typing import ClassVar

from .records import (
    BreakRec,
    CycleRec,
    MachineState,
    MessageRec,
    NoteRec,
    QualityRec,
    ShiftKey,
    ShiftRec,
)


class EventKind(IntEnum):
    SHIFT_OPENED = 0
    BREAK_SCHEDULED = 1
    CYCLE_COMPLETED = 2
    STATE_ENDED = 3
    STATE_STARTED = 4
    MESSAGE_RECEIVED = 5
    NOTE_ADDED = 6
    QUALITY_REPORTED = 7
    SHIFT_CLOSED = 8


@dataclass(frozen=True, slots=True, kw_only=True)
class DomainEvent:
    KIND: ClassVar[EventKind]

    ts: datetime
    key: ShiftKey
    seq: int = 0

    @property
    def sort_key(self) -> tuple[datetime, int, int]:
        return (self.ts, int(self.KIND), self.seq)

    @property
    def event_type(self) -> str:
        return type(self).__name__


@dataclass(frozen=True, slots=True, kw_only=True)
class ShiftOpened(DomainEvent):
    KIND: ClassVar[EventKind] = EventKind.SHIFT_OPENED
    shift: ShiftRec


@dataclass(frozen=True, slots=True, kw_only=True)
class BreakScheduled(DomainEvent):
    KIND: ClassVar[EventKind] = EventKind.BREAK_SCHEDULED
    brk: BreakRec


@dataclass(frozen=True, slots=True, kw_only=True)
class CycleCompleted(DomainEvent):
    KIND: ClassVar[EventKind] = EventKind.CYCLE_COMPLETED
    cycle: CycleRec


@dataclass(frozen=True, slots=True, kw_only=True)
class StateEnded(DomainEvent):
    KIND: ClassVar[EventKind] = EventKind.STATE_ENDED
    record_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class StateStarted(DomainEvent):
    KIND: ClassVar[EventKind] = EventKind.STATE_STARTED
    record_id: str
    state: MachineState


@dataclass(frozen=True, slots=True, kw_only=True)
class MessageReceived(DomainEvent):
    KIND: ClassVar[EventKind] = EventKind.MESSAGE_RECEIVED
    message: MessageRec


@dataclass(frozen=True, slots=True, kw_only=True)
class NoteAdded(DomainEvent):
    """Emitted when the master's observation window ends (the note becomes available)."""

    KIND: ClassVar[EventKind] = EventKind.NOTE_ADDED
    note: NoteRec


@dataclass(frozen=True, slots=True, kw_only=True)
class QualityReported(DomainEvent):
    KIND: ClassVar[EventKind] = EventKind.QUALITY_REPORTED
    quality: QualityRec


@dataclass(frozen=True, slots=True, kw_only=True)
class ShiftClosed(DomainEvent):
    KIND: ClassVar[EventKind] = EventKind.SHIFT_CLOSED


AnyEvent = (
    ShiftOpened
    | BreakScheduled
    | CycleCompleted
    | StateEnded
    | StateStarted
    | MessageReceived
    | NoteAdded
    | QualityReported
    | ShiftClosed
)
