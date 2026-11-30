"""AI layer: rule classifier on all real stops, LLM provider contract, fallbacks, cache, guardrails."""
from __future__ import annotations

import json

import httpx
import pytest

from app.ai import rules
from app.ai.schema import StopContext
from app.ai.service import LOCAL_MODEL, AIService
from app.config import Settings
from app.domain.matcher import match_stops

EXPECTED = {
    # stop: (category, needs_clarification)
    "S01-D0": ("поломка", False), "S01-D2": ("ожидание сырья", False),
    "S02-D0": ("переналадка", False), "S02-D2": ("иное", False),
    "S03-D0": ("ожидание сырья", False), "S03-D2": ("иное", True),
    "S04-D0": ("иное", False), "S04-D2": ("поломка", True),
    "S05-D0": ("иное", True), "S05-D2": ("поломка", False),
    "S06-D0": ("поломка", True), "S06-D2": ("переналадка", False),
    "S07-D0": ("поломка", False), "S07-D2": ("ожидание сырья", False),
    "S08-D0": ("переналадка", False), "S08-D2": ("иное", False),
    "S09-D0": ("ожидание сырья", False), "S09-D2": ("иное", True),
    "S10-D0": ("иное", False), "S10-D2": ("поломка", True),
}


@pytest.fixture(scope="module")
def contexts(engine_all) -> dict[str, StopContext]:
    out = {}
    for key in engine_all.keys():
        agg = engine_all.get(key)
        for stop in match_stops(agg):
            out[stop.record_id] = StopContext.from_stop(agg.shift, stop)
    return out


@pytest.mark.parametrize("rid,expected", EXPECTED.items())
def test_rules_on_every_real_stop(contexts, rid, expected):
    cls = rules.classify(contexts[rid])
    assert (cls.category.value, cls.needs_clarification) == expected
    assert set(cls.evidence_refs) == contexts[rid].evidence_ids()


def test_rules_s01_explanation_links_both_records(contexts):
    cls = rules.classify(contexts["S01-D0"])
    assert "падение давления" in cls.explanation and "течь" in cls.explanation
    assert "30 мин" in cls.explanation
    assert cls.confidence >= 0.85


def test_rules_s04_asks_question(contexts):
    cls = rules.classify(contexts["S04-D2"])
    assert cls.clarification_question and "?" in cls.clarification_question
    assert "гидронасоса" in cls.explanation and "ожидание материала" in cls.explanation


def test_word_start_matching():
    assert rules.read_text("Отказ привода").category.value == "поломка"
    assert rules.read_text("Пересчитывали тару по просьбе ОТК").category.value == "иное"
    assert rules.read_text("Старт после обеда").category is None


# ---------- LLM provider via a stubbed OpenAI-compatible endpoint ----------

def _llm_reply(payload: dict, status: int = 200) -> httpx.Response:
    content = json.dumps(payload, ensure_ascii=False)
    return httpx.Response(status, json={"choices": [{"message": {"content": content}}]})


GOOD = {
    "category": "поломка", "confidence": 0.93,
    "explanation": "Контроллер: «падение давления», мастер: «устранили течь» — ремонт, 30 мин по STOP.",
    "message_reading": "Падение давления.", "note_reading": "Устранение течи.",
    "evidence_refs": ["S01-A0", "S01-N0", "BOGUS"], "needs_clarification": False, "clarification_question": None,
}


def _service(handler) -> AIService:
    settings = Settings(llm_api_key="test-key", llm_model="stub-model", llm_base_url="http://llm.local/v1",
                        auto_import=False, llm_retry_delay_s=0)
    return AIService(settings, transport=httpx.MockTransport(handler))


def test_llm_success_cached_and_refs_filtered(contexts, session_factory):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content))
        assert request.headers["Authorization"] == "Bearer test-key"
        return _llm_reply(GOOD)

    svc = _service(handler)
    with session_factory() as s:
        res = svc.analyze(s, contexts["S01-D0"])
        s.commit()
        assert (res.provider, res.model, res.cached) == ("llm", "stub-model", False)
        assert res.classification.category.value == "поломка"
        assert res.classification.evidence_refs == ["S01-A0", "S01-N0"]
        assert res.guardrails  # bogus ref removed
        assert calls[0]["response_format"]["type"] == "json_schema"
        again = svc.analyze(s, contexts["S01-D0"])
        assert again.cached and len(calls) == 1


def test_llm_conflict_guardrail(contexts, session_factory):
    svc = _service(lambda r: _llm_reply({**GOOD, "evidence_refs": ["S04-A2", "S04-N2"]}))
    with session_factory() as s:
        res = svc.analyze(s, contexts["S04-D2"])
    assert res.provider == "llm"
    assert res.classification.needs_clarification
    assert res.classification.clarification_question
    assert any("противоречат" in g for g in res.guardrails)


def test_llm_retries_without_json_schema(contexts, session_factory):
    formats = []

    def handler(request: httpx.Request) -> httpx.Response:
        fmt = json.loads(request.content)["response_format"]["type"]
        formats.append(fmt)
        return httpx.Response(400, json={"error": "unsupported"}) if fmt == "json_schema" else _llm_reply(GOOD)

    with session_factory() as s:
        res = _service(handler).analyze(s, contexts["S01-D0"])
    assert formats == ["json_schema", "json_object"] and res.provider == "llm"


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("timeout", request=request)


@pytest.mark.parametrize("handler", [
    lambda r: _llm_reply({"category": "непонятно"}),
    lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]}),
    lambda r: httpx.Response(500, text="boom"),
    _timeout,
], ids=["bad-category", "not-json", "http-500", "timeout"])
def test_llm_failure_falls_back_to_local_model(contexts, session_factory, handler):
    with session_factory() as s:
        res = _service(handler).analyze(s, contexts["S01-D0"])
    assert res.provider == "local" and res.model == LOCAL_MODEL
    assert res.fallback_reason and "LLM" in res.fallback_reason
    assert res.classification.category.value == "поломка"


def test_no_key_uses_local_model(contexts, session_factory):
    svc = AIService(Settings(llm_api_key=None, auto_import=False))
    assert svc.provider == "local"
    with session_factory() as s:
        res = svc.analyze(s, contexts["S01-D0"])
    assert res.provider == "local"


def test_cache_key_changes_with_input(contexts):
    a = contexts["S01-D0"]
    b = a.model_copy(update={"notes": []})
    assert a.input_hash() != b.input_hash()
