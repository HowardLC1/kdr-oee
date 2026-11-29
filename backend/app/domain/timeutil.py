"""Interval helpers. All intervals are half-open: [start, end)."""
from __future__ import annotations

from datetime import datetime


def overlap_s(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> float:
    start = max(a_start, b_start)
    end = min(a_end, b_end)
    return max((end - start).total_seconds(), 0.0)


def in_interval(t: datetime, start: datetime, end: datetime) -> bool:
    return start <= t < end


def overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end
