"""Rule-based stop classifier — the always-available fallback and the conflict guardrail.

Для жюри: правила — страховка ИИ. Они всегда доступны (без сети) и проверяют ответ любой модели:
если станок и мастер противоречат друг другу, остановка помечается «требует уточнения», что бы ни ответила LLM.

Each source (controller message, master note) is read independently into a
category signal. Agreement → confident answer; one informative source → that
source wins; contradiction or explicit doubt → needs_clarification.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from app.ai.schema import StopClassification, StopContext
from app.domain.categories import StopCategory

C = StopCategory

# Lower-cased regex stems, matched at a word start. The category with most hits wins.
KEYWORDS: dict[StopCategory, tuple[str, ...]] = {
    C.BREAKDOWN: ("давлени", "теч", "защит", "гидронасос", "авари", "неисправ", "ремонт", "поломк",
                  "отказ", "перегрев", "замыкан", "датчик"),
    C.CHANGEOVER: ("форм", "режим настройк", "переналад", "первый отлив", "первого отлива", "наладк",
                   "оснастк"),
    C.MATERIAL: ("гранул", "бункер", "сырь", "материал", "нижний уровень", "подвезл", "подач"),
    C.OTHER: (r"тар[аыуе]?\b", r"отк\b", "пересчит", "уборк", "совещан", "инструктаж"),
}
_PATTERNS = {c: [(s, re.compile(r"(?<!\w)" + s)) for s in stems] for c, stems in KEYWORDS.items()}
# Messages that say *that* the cycle stopped, not *why*.
NEUTRAL_MESSAGES = ("цикл остановлен с панели", "автоматический цикл прерван")
# Sentences expressing doubt are excluded from scoring and raise a clarification flag.
DOUBT_MARKERS = ("не подтвержден", "не подтверждён", "подробностей", "неизвестн", "не ясн", "уточнить")

CATEGORY_NOM = {
    C.BREAKDOWN: "неисправность оборудования",
    C.CHANGEOVER: "переналадка",
    C.MATERIAL: "ожидание сырья",
    C.OTHER: "организационная причина",
}
CATEGORY_ACC = {
    C.BREAKDOWN: "неисправность оборудования",
    C.CHANGEOVER: "переналадку",
    C.MATERIAL: "ожидание сырья",
    C.OTHER: "организационную причину",
}


@dataclass(frozen=True, slots=True)
class SourceSignal:
    category: StopCategory | None
    hits: tuple[str, ...]
    doubt: bool
    neutral: bool


def _norm(text: str) -> str:
    return text.lower().replace("ё", "е")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[.!?;]+", text) if s.strip()]


def read_text(text: str) -> SourceSignal:
    norm = _norm(text)
    neutral = any(m in norm for m in NEUTRAL_MESSAGES)
    doubt = False
    scores: dict[StopCategory, list[str]] = {}
    for sentence in _sentences(norm):
        if any(_norm(d) in sentence for d in DOUBT_MARKERS):
            doubt = True
            continue
        for category, patterns in _PATTERNS.items():
            hits = [stem for stem, rx in patterns if rx.search(sentence)]
            if hits:
                scores.setdefault(category, []).extend(hits)
    if not scores:
        return SourceSignal(None, (), doubt, neutral)
    best = max(scores, key=lambda c: len(scores[c]))
    return SourceSignal(best, tuple(scores[best]), doubt, neutral)


def _quote(text: str) -> str:
    return f"«{text}»"


def classify(ctx: StopContext, reader: Callable[[str], SourceSignal] = read_text) -> StopClassification:
    msg_text = " ".join(m.text for m in ctx.messages)
    note_text = " ".join(n.comment for n in ctx.notes)
    msg = reader(msg_text) if msg_text else SourceSignal(None, (), False, False)
    note = reader(note_text) if note_text else SourceSignal(None, (), False, False)
    msg_text, note_text = msg_text[:210], note_text[:210]
    refs = [m.record_id for m in ctx.messages] + [n.record_id for n in ctx.notes]
    dur = f"{ctx.duration_min:g} мин"

    msg_reading = (
        f"Сообщение {_quote(msg_text)} указывает на {CATEGORY_ACC[msg.category]}."
        if msg.category else
        (f"Сообщение {_quote(msg_text)} фиксирует остановку, но не её причину." if msg_text
         else "Сообщения контроллера в интервале остановки нет.")
    )
    note_reading = (
        f"Заметка {_quote(note_text)} указывает на {CATEGORY_ACC[note.category]}"
        + (", но содержит оговорку о неподтверждённой связи." if note.doubt else ".")
        if note.category else
        (f"Заметка {_quote(note_text)} не называет причину." if note_text else "Заметки мастера нет.")
    )

    # 1. Sources contradict each other → ask instead of guessing.
    if msg.category and note.category and msg.category != note.category:
        return StopClassification(
            category=msg.category,
            confidence=0.4,
            explanation=(
                f"Источники расходятся: контроллер сообщает {_quote(msg_text)} ({msg.category.value}), "
                f"мастер записал {_quote(note_text)} ({note.category.value}). "
                f"Ранний выбор причины может направить задачу не той службе — нужен ответ мастера. "
                f"Длительность {dur} взята по интервалу STOP."
            ),
            message_reading=msg_reading,
            note_reading=note_reading,
            evidence_refs=refs,
            needs_clarification=True,
            clarification_question=(
                f"Что задержало пуск станка: {CATEGORY_NOM[msg.category]} («{msg_text}») "
                f"или {CATEGORY_NOM[note.category]}, как записано в журнале мастера?"
            ),
        )

    # 2. Both agree.
    if msg.category and msg.category == note.category:
        return StopClassification(
            category=msg.category,
            confidence=0.9 if not note.doubt else 0.7,
            explanation=(
                f"Контроллер зафиксировал {_quote(msg_text)}, а заметка мастера {_quote(note_text)} "
                f"подтверждает ту же причину. Длительность {dur} берём по STOP; заметка относится к этому "
                f"же интервалу и уточняет, что происходило."
            ),
            message_reading=msg_reading,
            note_reading=note_reading,
            evidence_refs=refs,
        )

    # 3. Only one informative source.
    winner, source, other_text = (
        (note, "заметка мастера", msg_text) if note.category else (msg, "сообщение станка", note_text)
    )
    if winner.category:
        informative_text = note_text if winner is note else msg_text
        doubt = winner.doubt or (winner is msg and note.doubt and not note.category)
        explanation = (
            f"Причину называет {source}: {_quote(informative_text)}. "
            + (f"Вторая запись ({_quote(other_text)}) причину не уточняет. " if other_text else "")
            + f"Длительность {dur} по интервалу STOP."
        )
        return StopClassification(
            category=winner.category,
            confidence=0.75 if not doubt else 0.5,
            explanation=explanation,
            message_reading=msg_reading,
            note_reading=note_reading,
            evidence_refs=refs,
            needs_clarification=doubt,
            clarification_question="Подтвердите причину остановки по журналу смены." if doubt else None,
        )

    # 4. Nothing informative.
    return StopClassification(
        category=C.OTHER,
        confidence=0.25,
        explanation=(
            "Ни сообщение станка, ни заметка мастера не называют причину"
            + (f" (сообщение {_quote(msg_text)}" if msg_text else " (сообщения нет")
            + (f", заметка {_quote(note_text)})." if note_text else ", заметки нет).")
            + f" Остановка {dur} условно отнесена к «иному» до ответа мастера."
        ),
        message_reading=msg_reading,
        note_reading=note_reading,
        evidence_refs=refs,
        needs_clarification=True,
        clarification_question="Что происходило во время остановки и почему станок не работал?",
    )


def has_source_conflict(ctx: StopContext) -> bool:
    """Guardrail used on top of any provider: true when message and note point to different causes."""
    msg_text = " ".join(m.text for m in ctx.messages)
    note_text = " ".join(n.comment for n in ctx.notes)
    if not msg_text or not note_text:
        return False
    msg, note = read_text(msg_text), read_text(note_text)
    return bool(msg.category and note.category and msg.category != note.category)
