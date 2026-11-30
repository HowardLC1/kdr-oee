"""Sweep half-open intervals and count line minutes without double counting."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

from app.domain.matcher import MatchedStop


@dataclass(frozen=True, slots=True)
class StopWindow:
    start: datetime
    end: datetime
    minutes: float
    stops: tuple[MatchedStop, ...]


@dataclass(frozen=True, slots=True)
class ConcurrentStops:
    machine_minutes: float
    any_machine_minutes: float
    simultaneous_minutes: float
    windows: list[StopWindow]


def summarize(stops: list[MatchedStop]) -> ConcurrentStops:
    changes: dict[datetime, list[tuple[bool, MatchedStop]]] = defaultdict(list)
    machine_minutes = 0.0
    for stop in stops:
        if stop.end is None or stop.start >= stop.end:
            continue
        changes[stop.start].append((True, stop))
        changes[stop.end].append((False, stop))
        machine_minutes += (stop.end - stop.start).total_seconds() / 60

    active = {}
    windows = []
    previous = None
    any_minutes = simultaneous = 0.0
    for timestamp, events in sorted(changes.items()):
        if previous is not None and active:
            minutes = (timestamp - previous).total_seconds() / 60
            any_minutes += minutes
            if len({s.key.machine_id for s in active.values()}) >= 2:
                simultaneous += minutes
                windows.append(StopWindow(previous, timestamp, minutes, tuple(active.values())))
        for started, stop in events:
            key = stop.key, stop.record_id
            if started:
                active[key] = stop
            else:
                active.pop(key, None)
        previous = timestamp
    return ConcurrentStops(machine_minutes, any_minutes, simultaneous, windows)
