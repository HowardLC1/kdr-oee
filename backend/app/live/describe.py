"""Human-readable view of domain events for the live feed."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.domain.events import (
    BreakScheduled,
    CycleCompleted,
    DomainEvent,
    MessageReceived,
    NoteAdded,
    QualityReported,
    ShiftClosed,
    ShiftOpened,
    StateEnded,
    StateStarted,
)

STATE_RU = {"RUN": "Работа", "STOP": "Остановка", "BREAK": "Перерыв", "NO_SIGNAL": "Нет связи"}


@dataclass(frozen=True, slots=True)
class EventView:
    seq: int
    ts: datetime
    type: str
    text: str
    record_id: str | None = None


def describe(e: DomainEvent) -> EventView:
    rid: str | None = None
    match e:
        case ShiftOpened(shift=s):
            text = f"Смена открыта: {s.product}, план {s.target_good} шт."
        case BreakScheduled(brk=b):
            text = f"Плановый перерыв {b.start:%H:%M}–{b.end:%H:%M}"
        case StateStarted(record_id=record_id, state=state):
            rid, text = record_id, f"Состояние → {STATE_RU.get(str(state), str(state))}"
        case StateEnded(record_id=record_id):
            rid, text = record_id, f"Интервал {record_id} завершён"
        case CycleCompleted(cycle=c):
            text = f"Цикл №{c.cycle_no}: {c.duration_s:g} с, +{c.produced} шт."
        case MessageReceived(message=m):
            rid, text = m.record_id, f"Контроллер: «{m.text}»"
        case NoteAdded(note=n):
            rid, text = n.record_id, f"Заметка мастера ({n.start:%H:%M}–{n.end:%H:%M}): «{n.comment}»"
        case QualityReported(quality=q):
            text = f"Итог ОТК: выпуск {q.produced}, брак {q.rejected}, годных {q.good}"
        case ShiftClosed():
            text = "Смена закрыта"
        case _:
            text = e.event_type
    return EventView(seq=e.seq, ts=e.ts, type=e.event_type, text=text, record_id=rid)
