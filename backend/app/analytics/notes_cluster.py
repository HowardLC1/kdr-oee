"""Idea 04 — group similar master notes into recurring loss clusters (pure, no I/O).

Similarity = max(character-level ratio of normalised text, Jaccard over word stems).
Notes are free text, so near-duplicates ("Пересчитывали тару по просьбе ОТК" vs
"пересчитали тару для ОТК") must land in one cluster while different causes stay apart.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher

THRESHOLD = 0.6
STEM_LEN = 5
STOPWORDS = {"по", "и", "в", "на", "к", "с", "до", "после", "только", "для", "не", "нет", "от"}


def normalize(text: str) -> str:
    text = text.lower().replace("ё", "е")
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def stems(text: str) -> frozenset[str]:
    return frozenset(w[:STEM_LEN] for w in normalize(text).split() if len(w) > 2 and w not in STOPWORDS)


def similarity(a: str, b: str) -> float:
    na, nb = normalize(a), normalize(b)
    if na == nb:
        return 1.0
    sa, sb = stems(a), stems(b)
    jaccard = len(sa & sb) / len(sa | sb) if sa | sb else 0.0
    return max(SequenceMatcher(None, na, nb).ratio(), jaccard)


@dataclass(frozen=True, slots=True)
class TextItem:
    """Anything with a free-text comment and an identity (the caller maps it back)."""

    ref: str
    text: str


@dataclass(frozen=True, slots=True)
class TextCluster:
    cluster_id: str
    label: str
    refs: tuple[str, ...]


def cluster_texts(items: list[TextItem], threshold: float = THRESHOLD, scope: str = "") -> list[TextCluster]:
    """Single-link agglomeration over a small set of notes (O(n²) is fine for a shop's history).

    `scope` (e.g. machine id) is mixed into the cluster id so the same text on two machines
    yields two distinct, stable ids.
    """
    parent = list(range(len(items)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if similarity(items[i].text, items[j].text) >= threshold:
                parent[find(i)] = find(j)

    groups: dict[int, list[TextItem]] = {}
    for i, item in enumerate(items):
        groups.setdefault(find(i), []).append(item)

    clusters = []
    for members in groups.values():
        label = Counter(m.text.strip().rstrip(".") for m in members).most_common(1)[0][0]
        digest = hashlib.sha1(f"{scope}|{normalize(label)}".encode()).hexdigest()[:10]
        clusters.append(TextCluster(cluster_id=digest, label=label, refs=tuple(m.ref for m in members)))
    return clusters
