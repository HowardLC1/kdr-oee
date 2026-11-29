"""Idea 05 — history of similar repairs: same controller signal + similar master note on one machine (pure)."""
from __future__ import annotations

from app.ai.rules import read_text
from app.analytics.notes_cluster import TextItem, TextCluster, cluster_texts
from app.domain.categories import StopCategory


def is_repair_signal(message: str | None) -> bool:
    """A controller message that points to an equipment fault (pressure drop, pump protection…)."""
    return bool(message) and read_text(message).category == StopCategory.BREAKDOWN


def signature(message: str, note: str) -> str:
    return f"{message} | {note}"


def cluster_repairs(items: list[tuple[str, str, str]], machine_id: str) -> list[TextCluster]:
    """items: (ref, message, note). Episodes cluster only if message *and* note are alike."""
    return cluster_texts([TextItem(ref, signature(m, n)) for ref, m, n in items], threshold=0.75,
                         scope=f"repair:{machine_id}")
