"""CSV reader with schema validation. Produces a Dataset plus a list of issues.

Format (README.txt): UTF-8 with BOM, comma separator, ISO-8601 timestamps with an
explicit offset (+05:00). Unknown files are ignored; extra columns are warnings.
"""
from __future__ import annotations

import csv
import io
import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Literal

from app.domain.records import (
    TABLE_NAMES,
    BreakRec,
    CycleRec,
    Dataset,
    MachineState,
    MessageRec,
    NoteRec,
    QualityRec,
    QualityScope,
    ShiftKey,
    ShiftRec,
    StateRec,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ParseIssue:
    file: str
    line: int | None
    column: str | None
    message: str
    level: Literal["error", "warning"] = "error"


def parse_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value.strip())
    if dt.tzinfo is None:
        raise ValueError(f"время без смещения часового пояса: {value!r}")
    return dt


def _int(value: str, *, minimum: int = 0) -> int:
    number = int(value.strip())
    if number < minimum:
        raise ValueError(f"значение {number} меньше {minimum}")
    return number


def _float(value: str, *, positive: bool = False) -> float:
    number = float(value.strip())
    if positive and number <= 0:
        raise ValueError(f"значение {number} должно быть > 0")
    return number


def _key(row: dict[str, str]) -> ShiftKey:
    machine, shift = row["machine_id"].strip(), row["shift_id"].strip()
    if not machine or not shift:
        raise ValueError("пустой machine_id или shift_id")
    return ShiftKey(machine, shift)


def _interval(row: dict[str, str]) -> tuple[datetime, datetime]:
    start, end = parse_dt(row["start"]), parse_dt(row["end"])
    if end <= start:
        raise ValueError("end должен быть позже start")
    return start, end


def _shift(row: dict[str, str]) -> ShiftRec:
    start, end = _interval(row)
    return ShiftRec(
        key=_key(row),
        product=row["product"].strip(),
        start=start,
        end=end,
        planned_seconds=_int(row["planned_seconds"], minimum=1),
        ideal_cycle_s=_float(row["ideal_cycle_s"], positive=True),
        active_cavities=_int(row["active_cavities"], minimum=1),
        target_good=_int(row["target_good"]),
    )


def _break(row: dict[str, str]) -> BreakRec:
    start, end = _interval(row)
    return BreakRec(_key(row), start, end)


def _state(row: dict[str, str]) -> StateRec:
    start, end = _interval(row)
    raw_state = row["state"].strip()
    try:
        state = MachineState(raw_state)
    except ValueError as exc:
        raise ValueError(f"неизвестное состояние {raw_state!r}") from exc
    return StateRec(_key(row), row["record_id"].strip(), start, end, state)


def _message(row: dict[str, str]) -> MessageRec:
    return MessageRec(_key(row), row["record_id"].strip(), parse_dt(row["time"]), row["message"].strip())


def _note(row: dict[str, str]) -> NoteRec:
    start, end = _interval(row)
    return NoteRec(_key(row), row["record_id"].strip(), start, end, row["comment"].strip())


def _cycle(row: dict[str, str]) -> CycleRec:
    return CycleRec(
        key=_key(row),
        cycle_no=_int(row["cycle_no"], minimum=1),
        end=parse_dt(row["end"]),
        duration_s=_float(row["duration_s"], positive=True),
        produced=_int(row["produced"]),
    )


def _quality(row: dict[str, str]) -> QualityRec:
    raw_scope = row["scope"].strip()
    try:
        scope = QualityScope(raw_scope)
    except ValueError as exc:
        raise ValueError(f"неизвестная область учёта {raw_scope!r}") from exc
    produced, rejected = _int(row["produced"]), _int(row["rejected"])
    if rejected > produced:
        raise ValueError("rejected больше produced")
    return QualityRec(_key(row), scope, produced, rejected)


@dataclass(frozen=True, slots=True)
class TableSpec:
    name: str
    columns: tuple[str, ...]
    build: Callable[[dict[str, str]], object]

    @property
    def filename(self) -> str:
        return f"{self.name}.csv"


SPECS: dict[str, TableSpec] = {
    spec.name: spec
    for spec in (
        TableSpec("shifts", ("machine_id", "shift_id", "product", "start", "end", "planned_seconds",
                             "ideal_cycle_s", "active_cavities", "target_good"), _shift),
        TableSpec("planned_breaks", ("machine_id", "shift_id", "start", "end"), _break),
        TableSpec("states", ("machine_id", "shift_id", "record_id", "start", "end", "state"), _state),
        TableSpec("messages", ("machine_id", "shift_id", "record_id", "time", "message"), _message),
        TableSpec("notes", ("machine_id", "shift_id", "record_id", "start", "end", "comment"), _note),
        TableSpec("cycles", ("machine_id", "shift_id", "cycle_no", "end", "duration_s", "produced"), _cycle),
        TableSpec("quality", ("machine_id", "shift_id", "scope", "produced", "rejected"), _quality),
    )
}
assert tuple(SPECS) == TABLE_NAMES


def decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        log.warning("CSV is not UTF-8, falling back to cp1251")
        return raw.decode("cp1251")


def parse_table(spec: TableSpec, text: str, label: str | None = None) -> tuple[list, list[ParseIssue]]:
    label = label or spec.filename
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip() for h in (reader.fieldnames or [])]
    reader.fieldnames = header
    missing = [c for c in spec.columns if c not in header]
    if missing:
        return [], [ParseIssue(label, 1, ",".join(missing), f"нет обязательных колонок: {', '.join(missing)}")]
    issues = [
        ParseIssue(label, 1, col, "лишняя колонка, игнорируется", "warning")
        for col in header
        if col not in spec.columns
    ]
    records = []
    for line_no, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        try:
            records.append(spec.build(row))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            issues.append(ParseIssue(label, line_no, None, str(exc)))
    return records, issues


def read_files(
    files: dict[str, bytes] | Iterable[tuple[str, bytes]],
) -> tuple[Dataset, list[ParseIssue]]:
    """Parse uploaded files. The table is taken from the file name ('…/advanced/states.csv' → states);
    several files of the same table (e.g. from two folders) are concatenated."""
    ds = Dataset()
    issues: list[ParseIssue] = []
    pairs = files.items() if isinstance(files, dict) else files
    for filename, raw in pairs:
        name = Path(filename).name.lower().removesuffix(".csv")
        spec = SPECS.get(name)
        if spec is None:
            issues.append(ParseIssue(filename, None, None, "неизвестный файл, пропущен", "warning"))
            continue
        records, table_issues = parse_table(spec, decode(raw), filename)
        issues += table_issues
        ds.table(name).extend(records)
        ds.present.add(name)
    return ds, issues


def read_folder(folder: Path) -> tuple[Dataset, list[ParseIssue]]:
    folder = Path(folder)
    if not folder.is_dir():
        return Dataset(), [ParseIssue(str(folder), None, None, "папка не найдена")]
    files = {p.name: p.read_bytes() for p in sorted(folder.glob("*.csv"))}
    return read_files(files)
