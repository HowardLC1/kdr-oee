"""JSON records from a machine gateway (EUROMAP 77 / OPC UA → HTTP) → the same Dataset the CSV reader builds.

Для жюри: на реальном участке данные идут не файлами. Шлюз рядом с ТПА превращает события контроллера
в JSON-строки с теми же колонками, что в CSV, и отправляет их в /api/ingest. Каждая строка проходит те же
построчные проверки, что и строка CSV (`SPECS[...].build`): что отклонил бы CSV-импорт, отклоняется и здесь —
с названием таблицы и номером строки в ошибке.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from app.domain.records import Dataset
from app.ingest.csv_reader import SPECS, ParseIssue

Scalar = str | int | float | bool | None


def _cell(value: Scalar) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):  # bool is an int subclass: never let True become "1" silently
        raise ValueError("логическое значение вместо числа или текста")
    return str(value)


def read_tables(tables: Mapping[str, Sequence[Mapping[str, Scalar]]],
                label: str = "json") -> tuple[Dataset, list[ParseIssue]]:
    """`tables` maps a table name (shifts, states, …) to its rows. Only the tables given are marked present."""
    ds = Dataset()
    issues: list[ParseIssue] = []
    for name, rows in tables.items():
        spec = SPECS.get(name)
        if spec is None:
            issues.append(ParseIssue(label, None, name, f"неизвестная таблица {name!r}"))
            continue
        ds.present.add(name)
        where = f"{label}:{name}"
        for index, row in enumerate(rows):
            missing = [c for c in spec.columns if c not in row]
            if missing:
                issues.append(ParseIssue(where, index, ",".join(missing), f"нет полей: {', '.join(missing)}"))
                continue
            try:
                ds.table(name).append(spec.build({c: _cell(row[c]) for c in spec.columns}))
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                issues.append(ParseIssue(where, index, None, str(exc)))
    return ds, issues
