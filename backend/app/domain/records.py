"""Typed source records — one dataclass per CSV table.

Both the CSV reader and the DB repository produce these records, so the rest
of the pipeline never depends on where the data came from.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Iterable


class MachineState(StrEnum):
    RUN = "RUN"
    STOP = "STOP"
    BREAK = "BREAK"
    NO_SIGNAL = "NO_SIGNAL"


class QualityScope(StrEnum):
    WHOLE_SHIFT = "whole_shift"
    OBSERVED_CYCLES_ONLY = "observed_cycles_only"


@dataclass(frozen=True, slots=True, order=True)
class ShiftKey:
    machine_id: str
    shift_id: str

    def __str__(self) -> str:
        return f"{self.machine_id}/{self.shift_id}"


@dataclass(frozen=True, slots=True)
class ShiftRec:
    key: ShiftKey
    product: str
    start: datetime
    end: datetime
    planned_seconds: int
    ideal_cycle_s: float
    active_cavities: int
    target_good: int

    @property
    def ideal_s_per_item(self) -> float:
        return self.ideal_cycle_s / self.active_cavities


@dataclass(frozen=True, slots=True)
class BreakRec:
    key: ShiftKey
    start: datetime
    end: datetime


@dataclass(frozen=True, slots=True)
class StateRec:
    key: ShiftKey
    record_id: str
    start: datetime
    end: datetime
    state: MachineState


@dataclass(frozen=True, slots=True)
class MessageRec:
    key: ShiftKey
    record_id: str
    time: datetime
    text: str


@dataclass(frozen=True, slots=True)
class NoteRec:
    key: ShiftKey
    record_id: str
    start: datetime
    end: datetime
    comment: str


@dataclass(frozen=True, slots=True)
class CycleRec:
    key: ShiftKey
    cycle_no: int
    end: datetime
    duration_s: float
    produced: int

    @property
    def start(self) -> datetime:
        return self.end - timedelta(seconds=self.duration_s)


@dataclass(frozen=True, slots=True)
class QualityRec:
    key: ShiftKey
    scope: QualityScope
    produced: int
    rejected: int

    @property
    def good(self) -> int:
        return self.produced - self.rejected


TABLE_NAMES: tuple[str, ...] = (
    "shifts",
    "planned_breaks",
    "states",
    "messages",
    "notes",
    "cycles",
    "quality",
)


@dataclass
class Dataset:
    """A bag of source records plus the set of tables that were actually supplied."""

    shifts: list[ShiftRec] = field(default_factory=list)
    planned_breaks: list[BreakRec] = field(default_factory=list)
    states: list[StateRec] = field(default_factory=list)
    messages: list[MessageRec] = field(default_factory=list)
    notes: list[NoteRec] = field(default_factory=list)
    cycles: list[CycleRec] = field(default_factory=list)
    quality: list[QualityRec] = field(default_factory=list)
    present: set[str] = field(default_factory=set)

    def table(self, name: str) -> list:
        return getattr(self, name)

    def keys(self) -> set[ShiftKey]:
        return {rec.key for name in TABLE_NAMES for rec in self.table(name)}

    def filter_keys(self, keys: Iterable[ShiftKey]) -> Dataset:
        wanted = set(keys)
        return Dataset(
            **{name: [r for r in self.table(name) if r.key in wanted] for name in TABLE_NAMES},
            present=set(self.present),
        )

    def concat(self, other: Dataset) -> Dataset:
        return Dataset(
            **{name: [*self.table(name), *other.table(name)] for name in TABLE_NAMES},
            present=self.present | other.present,
        )

    def override(self, other: Dataset) -> Dataset:
        """Return self with every table supplied in `other` replaced for the keys `other` touches."""
        touched = other.keys()
        tables = {}
        for name in TABLE_NAMES:
            if name in other.present:
                kept = [r for r in self.table(name) if r.key not in touched]
                tables[name] = [*kept, *other.table(name)]
            else:
                tables[name] = list(self.table(name))
        return Dataset(**tables, present=self.present | other.present)

    def counts(self) -> dict[str, int]:
        return {name: len(self.table(name)) for name in TABLE_NAMES}
