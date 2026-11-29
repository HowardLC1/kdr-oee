"""Stop reason categories fixed by the case statement."""
from enum import StrEnum


class StopCategory(StrEnum):
    BREAKDOWN = "поломка"
    CHANGEOVER = "переналадка"
    MATERIAL = "ожидание сырья"
    OTHER = "иное"


class DecisionStatus(StrEnum):
    CONFIRMED = "confirmed"
    CORRECTED = "corrected"
    NEEDS_CLARIFICATION = "needs_clarification"
