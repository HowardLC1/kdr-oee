"""Dataset-level validation: duplicates, references and cross-table consistency."""
from __future__ import annotations

from collections import Counter, defaultdict

from app.domain.records import Dataset, ShiftKey
from app.ingest.csv_reader import ParseIssue

NATURAL_KEYS = {
    "shifts": lambda r: (r.key,),
    "planned_breaks": lambda r: (r.key, r.start),
    "states": lambda r: (r.key, r.record_id),
    "messages": lambda r: (r.key, r.record_id),
    "notes": lambda r: (r.key, r.record_id),
    "cycles": lambda r: (r.key, r.cycle_no),
    "quality": lambda r: (r.key, r.scope),
}


def check_duplicates(ds: Dataset) -> list[ParseIssue]:
    issues = []
    for name, key_fn in NATURAL_KEYS.items():
        counts = Counter(key_fn(r) for r in ds.table(name))
        for natural_key, n in counts.items():
            if n > 1:
                shown = " / ".join(str(part) for part in natural_key)
                issues.append(ParseIssue(f"{name}.csv", None, None, f"дубликат ключа {shown} ({n} раз)"))
    return issues


def check_consistency(ds: Dataset) -> list[ParseIssue]:
    issues: list[ParseIssue] = []
    shift_keys = {s.key for s in ds.shifts}
    for key in sorted(ds.keys() - shift_keys):
        issues.append(ParseIssue("shifts.csv", None, None, f"нет сменного задания для {key}"))

    states_by_key: dict[ShiftKey, list] = defaultdict(list)
    for st in ds.states:
        states_by_key[st.key].append(st)
    for key, states in states_by_key.items():
        states.sort(key=lambda s: s.start)
        for prev, cur in zip(states, states[1:]):
            if cur.start < prev.end:
                issues.append(ParseIssue("states.csv", None, None,
                                         f"{key}: интервалы {prev.record_id} и {cur.record_id} пересекаются"))
            elif cur.start > prev.end:
                issues.append(ParseIssue("states.csv", None, None,
                                         f"{key}: разрыв между {prev.record_id} и {cur.record_id}", "warning"))

    cycles_sum: Counter = Counter()
    for c in ds.cycles:
        cycles_sum[c.key] += c.produced
    for q in ds.quality:
        if q.key in cycles_sum and cycles_sum[q.key] != q.produced:
            issues.append(ParseIssue("quality.csv", None, None,
                                     f"{q.key}: produced={q.produced}, а сумма по циклам {cycles_sum[q.key]}",
                                     "warning"))
    return issues
