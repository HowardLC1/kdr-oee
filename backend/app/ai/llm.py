"""OpenAI-compatible chat-completions provider with structured JSON output."""
from __future__ import annotations

import json
import logging

import httpx
from pydantic import ValidationError

from app.ai.schema import StopClassification, StopContext, json_schema_for_llm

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
- explanation: 1–3 предложения по-русски, обязательно сошлись на обе записи (процитируй их кратко).
- message_reading / note_reading: что именно следует из каждой записи (по одному предложению).
- evidence_refs: record_id использованных записей.
- confidence: 0..1.
Ответ — только JSON по схеме."""


class LLMError(Exception):
    pass


class OpenAICompatProvider:
    name = "llm"

    def __init__(self, base_url: str, api_key: str, model: str, timeout_s: float,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.model = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        self._timeout = timeout_s
        self._transport = transport

    def _payload(self, ctx: StopContext, strict: bool) -> dict:
        response_format = (
            {"type": "json_schema",
             "json_schema": {"name": "stop_classification", "strict": True, "schema": json_schema_for_llm()}}
            if strict else {"type": "json_object"}
        )
        user = "Остановка для разбора (JSON):\n" + ctx.model_dump_json(indent=2)
        if not strict:
            user += "\n\nВерни JSON с полями: " + ", ".join(json_schema_for_llm()["required"])
        return {
            "model": self.model,
            "temperature": 0,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}],
            "response_format": response_format,
        }

    def classify(self, ctx: StopContext) -> StopClassification:
        with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
            resp = client.post(self._url, headers=self._headers, json=self._payload(ctx, strict=True))
            if resp.status_code == 400:
                # Some OpenAI-compatible servers do not support json_schema — retry with json_object.
                log.info("json_schema rejected by provider, retrying with json_object")
                resp = client.post(self._url, headers=self._headers, json=self._payload(ctx, strict=False))
            if resp.status_code >= 400:
                raise LLMError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        try:
            content = resp.json()["choices"][0]["message"]["content"]
            return StopClassification.model_validate(json.loads(content))
        except (KeyError, IndexError, TypeError, json.JSONDecodeError, ValidationError) as exc:
            raise LLMError(f"invalid model output: {exc}") from exc
