"""EventEngine — routes ordered domain events to per-shift aggregates.

Для жюри: единый «конвейер событий». CSV-файл, JSON от шлюза станка и ускоренный повтор смены
превращаются в одну и ту же последовательность событий — поэтому цифры совпадают во всех режимах.

The same engine type serves bulk CSV import (events applied as fast as
possible) and the live emulator (events applied as virtual time advances).
"""
from __future__ import annotations

from typing import Iterable

from app.domain.aggregate import ShiftAggregate
from app.domain.errors import DomainError
from app.domain.events import DomainEvent, ShiftOpened
from app.domain.records import ShiftKey


class EventEngine:
    def __init__(self) -> None:
        self._shifts: dict[ShiftKey, ShiftAggregate] = {}

    def apply(self, event: DomainEvent) -> ShiftAggregate:
        if isinstance(event, ShiftOpened):
            agg = ShiftAggregate(event.shift)
            self._shifts[event.key] = agg
            return agg
        agg = self._shifts.get(event.key)
        if agg is None:
            raise DomainError(f"event {event.event_type} for unknown shift {event.key}")
        agg.apply(event)
        return agg

    def apply_all(self, events: Iterable[DomainEvent]) -> None:
        for event in events:
            self.apply(event)

    def get(self, key: ShiftKey) -> ShiftAggregate | None:
        return self._shifts.get(key)

    def keys(self) -> list[ShiftKey]:
        return sorted(self._shifts)
