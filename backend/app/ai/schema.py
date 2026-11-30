"""AI contract: what goes into a stop classifier and what must come out."""
from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.categories import StopCategory
from app.domain.matcher import MatchedStop
from app.domain.records import ShiftRec

PROMPT_VERSION = "v1"


class EvidenceMessage(BaseModel):
    record_id: str
    time: str
    text: str


class EvidenceNote(BaseModel):
    record_id: str
    start: str
    end: str
    comment: str


class StopContext(BaseModel):
    """Everything the model may see about one stop. Its canonical JSON is the cache key."""

    machine_id: str
    shift_id: str
    product: str
    stop_record_id: str
    stop_start: str
    stop_end: str | None
    duration_min: float
    messages: list[EvidenceMessage]
    notes: list[EvidenceNote]

    @classmethod
    def from_stop(cls, shift: ShiftRec, stop: MatchedStop) -> StopContext:
        return cls(
            machine_id=stop.key.machine_id,
            shift_id=stop.key.shift_id,
            product=shift.product,
            stop_record_id=stop.record_id,
            stop_start=stop.start.isoformat(),
            stop_end=stop.end.isoformat() if stop.end else None,
            duration_min=round(stop.duration_s / 60, 2),
            messages=[EvidenceMessage(record_id=m.record_id, time=m.time.isoformat(), text=m.text)
                      for m in stop.messages],
            notes=[EvidenceNote(record_id=n.record_id, start=n.start.isoformat(), end=n.end.isoformat(),
                                comment=n.comment) for n in stop.notes],
        )

    def evidence_ids(self) -> set[str]:
        return {m.record_id for m in self.messages} | {n.record_id for n in self.notes}

    def input_hash(self) -> str:
        canonical = json.dumps(self.model_dump(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(f"{PROMPT_VERSION}|{canonical}".encode()).hexdigest()


class StopClassification(BaseModel):
    """Structured output required from any provider (LLM or rules)."""

    category: StopCategory
    confidence: float = Field(ge=0, le=1)
    explanation: str = Field(min_length=1, max_length=800)
    message_reading: str = Field(default="", max_length=400)
    note_reading: str = Field(default="", max_length=400)
    evidence_refs: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str | None = None


ProviderName = Literal["llm", "local", "rules"]


class AnalysisResult(BaseModel):
    """A classification plus provenance — what the UI shows on the AI card."""

    stop_record_id: str
    provider: ProviderName
    model: str
    latency_ms: int
    cached: bool
    input_hash: str
    created_at: str
    classification: StopClassification
    guardrails: list[str] = Field(default_factory=list)
    fallback_reason: str | None = None
    examples_used: int = 0  # master decisions shown to the LLM as worked examples


class LabeledExample(BaseModel):
    """A stop the master has already decided — a training example for the LLM (few-shot)."""

    context: StopContext
    category: StopCategory
    corrected_from: str | None = None  # model's earlier proposal when the master overrode it
    comment: str | None = None

    def evidence_text(self) -> str:
        return " | ".join([m.text for m in self.context.messages] + [n.comment for n in self.context.notes])


def json_schema_for_llm() -> dict:
    """Strict JSON schema (OpenAI structured outputs compatible)."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "category", "confidence", "explanation", "message_reading", "note_reading",
            "evidence_refs", "needs_clarification", "clarification_question",
        ],
        "properties": {
            "category": {"type": "string", "enum": [c.value for c in StopCategory]},
            "confidence": {"type": "number"},
            "explanation": {"type": "string"},
            "message_reading": {"type": "string"},
            "note_reading": {"type": "string"},
            "evidence_refs": {"type": "array", "items": {"type": "string"}},
            "needs_clarification": {"type": "boolean"},
            "clarification_question": {"type": ["string", "null"]},
        },
    }
