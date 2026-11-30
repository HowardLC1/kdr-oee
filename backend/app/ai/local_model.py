"""Small, offline character n-gram Naive Bayes model for short Russian notes.

Training examples describe typical shop-floor language. They are synthetic and
independent of the case CSV. Unknown or ambiguous inputs are left for review.
"""
from collections import Counter
from math import log
import re

from app.ai.rules import DOUBT_MARKERS, NEUTRAL_MESSAGES, SourceSignal
from app.domain.categories import StopCategory as C

TRAINING = {
    C.BREAKDOWN: (
        "падение давления в гидравлическом контуре", "сработала защита гидронасоса",
        "устраняли течь масла после разрыва шланга", "заменили неисправный датчик",
        "перегрев двигателя авария привода", "ремонт оборудования из за отказа насоса",
        "протечка гидравлики понизила давление", "отремонтировали насос и проверили пуск",
    ),
    C.CHANGEOVER: (
        "меняли пресс форму для новой партии", "установка другой формы и оснастки",
        "режим настройки после смены формы", "переналадка на другое изделие",
        "наладчик регулирует новую оснастку", "форма заменена проверили первый отлив",
        "готовили оборудование к следующему заказу", "первый отлив после замены формы",
    ),
    C.MATERIAL: (
        "низкий уровень гранулы в бункере", "ожидание доставки сырья со склада",
        "гранулу подвезли к концу простоя", "ждали материал для продолжения выпуска",
        "опустел бункер нет сырья", "нижний уровень материала потребовалась подача гранул",
        "машина ждёт пополнение бункера", "на складе задержали подачу материала",
    ),
    C.OTHER: (
        "пересчитывали тару по просьбе отдела ОТК", "ожидали свободные ящики и упаковку",
        "учёт тары во время остановки", "уборка цеха и рабочего места", "проводили инструктаж",
        "внеплановое совещание бригады", "инвентаризация упаковки для ОТК", "пауза для пересчёта тары",
    ),
}


def _features(text: str) -> set[str]:
    words = re.findall(r"[^\W\d_]+", text.lower().replace("ё", "е"))
    return {word[i:i + size] for word in words for size in (3, 4, 5)
            for i in range(len(word) - size + 1)}


def _train() -> dict[C, dict[str, float]]:
    counts = {category: Counter(feature for text in texts for feature in _features(text))
              for category, texts in TRAINING.items()}
    vocab = set().union(*counts.values())
    return {category: {feature: log((counter[feature] + 1) / (counter.total() + len(vocab)))
                       for feature in vocab}
            for category, counter in counts.items()}


MODEL = _train()
VOCAB = set(next(iter(MODEL.values())))


def classify_source(text: str) -> SourceSignal:
    normalized = text.lower().replace("ё", "е")
    sentences = re.split(r"[.!?;]+", normalized)
    doubtful = [s for s in sentences if any(marker.replace("ё", "е") in s for marker in DOUBT_MARKERS)]
    neutral = any(phrase in normalized for phrase in NEUTRAL_MESSAGES)
    evidence = " ".join(s for s in sentences if s not in doubtful)
    for phrase in NEUTRAL_MESSAGES:
        evidence = evidence.replace(phrase, "")
    features = sorted(_features(evidence) & VOCAB)
    if len(features) < 4:
        return SourceSignal(None, (), bool(doubtful), neutral)
    scores = sorted(
        ((sum(weights[f] for f in features), category) for category, weights in MODEL.items()),
        reverse=True,
    )
    gap = scores[0][0] - scores[1][0]
    return SourceSignal(scores[0][1] if gap >= 1.8 else None, (), bool(doubtful), neutral)
