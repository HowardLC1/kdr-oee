"""OpenAI-compatible chat-completions provider with structured JSON output.

Works with OpenAI, Gemini (generativelanguage.googleapis.com/v1beta/openai), OpenRouter, Ollama, vLLM.
Master decisions are passed as worked examples (in-context learning): the model follows the master's
logic on similar stops without changing its weights.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Sequence

import httpx
from pydantic import ValidationError

from app.ai.schema import LabeledExample, StopClassification, StopContext, json_schema_for_llm

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """Ты — помощник мастера участка литья пластмасс (термопластавтоматы, ТПА).
По одной остановке станка определи вероятную причину. Категории строго из списка:
«поломка» (неисправность оборудования, авария, ремонт), «переналадка» (смена формы, настройка,
первый отлив), «ожидание сырья» (гранула, бункер, материал), «иное» (организационные причины и всё прочее).

Правила:
- Используй ТОЛЬКО переданные записи: сообщение контроллера (messages) и заметку мастера (notes).
- Длительность остановки берётся из интервала STOP (duration_min), а не из заметки.
- Заметка мастера может начинаться позже и описывает тот же интервал; она уточняет причину.
- Сообщения «Цикл остановлен с панели» / «Автоматический цикл прерван» говорят, ЧТО станок остановлен, но не ПОЧЕМУ.
- Если сообщение и заметка указывают на разные причины или в заметке есть оговорка
  («не подтверждена», «подробностей нет») — needs_clarification=true и задай мастеру короткий
  конкретный вопрос, который поможет выбрать между вариантами.
- Если переданы решения мастера по похожим остановкам — это эталон цеха: следуй их логике,
  особенно там, где мастер исправил прежний ответ модели.
- explanation: 1–3 предложения по-русски, обязательно сошлись на обе записи (процитируй их кратко).
- message_reading / note_reading: что именно следует из каждой записи (по одному предложению).
- evidence_refs: record_id использованных записей.
- confidence: 0..1.
Ответ — только JSON по схеме."""

RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}


class LLMError(Exception):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def examples_block(examples: Sequence[LabeledExample]) -> str:
    lines = ["Решения мастера по похожим остановкам (обучающие примеры цеха):"]
    for i, ex in enumerate(examples, 1):
        msg = "; ".join(m.text for m in ex.context.messages) or "—"
        note = "; ".join(n.comment for n in ex.context.notes) or "—"
        verdict = f"мастер: «{ex.category.value}»"
        if ex.corrected_from and ex.corrected_from != ex.category.value:
            verdict += f" (исправил ответ модели «{ex.corrected_from}»)"
        if ex.comment:
            verdict += f", комментарий: «{ex.comment}»"
        lines.append(f"{i}. Станок: «{msg}». Заметка: «{note}» → {verdict}.")
    return "\n".join(lines)


class OpenAICompatProvider:
    name = "llm"

    def __init__(self, base_url: str, api_key: str, model: str | Sequence[str], timeout_s: float,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.models = [model] if isinstance(model, str) else list(model)
        self.model = self.models[0]
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        self._timeout = timeout_s
        self._transport = transport
        self.retries = 1  # one short retry on 429/5xx before switching to a fallback model
        self.retry_delay_s = 2.0

    def _payload(self, model: str, ctx: StopContext, examples: Sequence[LabeledExample], strict: bool) -> dict:
        response_format = (
            {"type": "json_schema",
             "json_schema": {"name": "stop_classification", "strict": True, "schema": json_schema_for_llm()}}
            if strict else {"type": "json_object"}
        )
        user = ""
        if examples:
            user += examples_block(examples) + "\n\n"
        user += "Остановка для разбора (JSON):\n" + ctx.model_dump_json(indent=2)
        if not strict:
            user += "\n\nВерни JSON с полями: " + ", ".join(json_schema_for_llm()["required"])
        return {
            "model": model,
            "temperature": 0,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}],
            "response_format": response_format,
        }

    def _call(self, client: httpx.Client, model: str, ctx: StopContext,
              examples: Sequence[LabeledExample]) -> StopClassification:
        resp = client.post(self._url, headers=self._headers, json=self._payload(model, ctx, examples, strict=True))
        if resp.status_code == 400:
            # Some OpenAI-compatible servers do not support json_schema — retry with json_object.
            log.info("json_schema rejected by %s, retrying with json_object", model)
            resp = client.post(self._url, headers=self._headers, json=self._payload(model, ctx, examples, strict=False))
        if resp.status_code >= 400:
            raise LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}", resp.status_code)
        try:
            content = resp.json()["choices"][0]["message"]["content"]
            return StopClassification.model_validate(json.loads(content))
        except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValidationError) as exc:
            raise LLMError(f"invalid model output: {exc}") from exc

    def classify_with_model(self, ctx: StopContext,
                            examples: Sequence[LabeledExample] = ()) -> tuple[StopClassification, str]:
        """Tries the main model, then the fallbacks on overload/timeout. Returns the answer and the model used."""
        last: Exception | None = None
        with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
            for model in self.models:
                for attempt in range(1 + self.retries):
                    if attempt:
                        time.sleep(self.retry_delay_s * attempt)
                    try:
                        return self._call(client, model, ctx, examples), model
                    except httpx.TimeoutException as exc:
                        last = exc
                        break  # a slow model stays slow — go to the next one
                    except LLMError as exc:
                        if exc.status not in RETRYABLE_STATUS:
                            raise
                        last = exc
                log.warning("LLM %s unavailable (%s), trying next model", model, " ".join(str(last).split())[:120])
        assert last is not None
        raise last

    def classify(self, ctx: StopContext, examples: Sequence[LabeledExample] = ()) -> StopClassification:
        return self.classify_with_model(ctx, examples)[0]
