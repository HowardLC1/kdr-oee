"""LLM training on master decisions: example store, retrieval, few-shot prompt, model fallback, evaluation, export."""
from __future__ import annotations

import json

import httpx
import pytest

from app.ai import training
from app.ai.schema import LabeledExample, StopClassification, StopContext
from app.ai.service import LOCAL_MODEL, AIService
from app.config import Settings
from app.domain.categories import StopCategory
from app.domain.matcher import match_stops

TRUTH = {  # unambiguous stops of the case (see test_ai.EXPECTED)
    "S01-D0": "поломка", "S01-D2": "ожидание сырья", "S02-D0": "переналадка", "S02-D2": "иное",
    "S03-D0": "ожидание сырья", "S05-D2": "поломка", "S06-D2": "переналадка", "S07-D0": "поломка",
    "S07-D2": "ожидание сырья", "S08-D0": "переналадка", "S08-D2": "иное", "S10-D0": "иное",
}
REPLY = {
    "category": "поломка", "confidence": 0.9, "explanation": "Падение давления и течь — ремонт.",
    "message_reading": "", "note_reading": "", "evidence_refs": [], "needs_clarification": False,
    "clarification_question": None,
}
S01 = "/api/shifts/TPA-01/S01"


@pytest.fixture(scope="module")
def contexts(engine_all) -> dict[str, StopContext]:
    out = {}
    for key in engine_all.keys():
        agg = engine_all.get(key)
        for stop in match_stops(agg):
            out[stop.record_id] = StopContext.from_stop(agg.shift, stop)
    return out


def _reply(payload: dict = REPLY, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json={"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]})


def _service(handler, **extra) -> AIService:
    settings = Settings(llm_api_key="k", llm_model="main", llm_base_url="http://llm.local/v1", auto_import=False,
                        llm_retry_delay_s=0, **extra)
    return AIService(settings, transport=httpx.MockTransport(handler))


def _ex(contexts, rid: str, corrected_from: str | None = None) -> LabeledExample:
    return LabeledExample(context=contexts[rid], category=StopCategory(TRUTH[rid]), corrected_from=corrected_from)


def test_select_examples_excludes_self_and_ranks_by_similarity(contexts):
    pool = [_ex(contexts, rid) for rid in TRUTH]
    picked = training.select_examples(pool, contexts["S01-D0"], 3)
    assert len(picked) == 3
    assert all(e.context.stop_record_id != "S01-D0" for e in picked)
    assert picked[0].category.value == "поломка"  # S05/S07: same «давление + течь» wording
    assert training.select_examples(pool, contexts["S01-D0"], 0) == []


def test_master_decision_is_stored_and_shown_to_llm(contexts, session_factory):
    prompts = []

    def handler(request: httpx.Request) -> httpx.Response:
        prompts.append(json.loads(request.content)["messages"][1]["content"])
        return _reply()

    svc = _service(handler)
    with session_factory() as s:
        training.record_example(s, contexts["S01-D0"], "иное", "поломка", "плановый ремонт гидравлики", "master")
        s.commit()
        assert training.stats(training.all_examples(s)) == {
            "examples": 1, "corrected": 1, "by_category": {"иное": 1}}
        res = svc.analyze(s, contexts["S05-D2"], force=True)
        assert res.provider == "llm" and res.examples_used == 1
        assert "исправил ответ модели «поломка»" in prompts[-1] and "плановый ремонт гидравлики" in prompts[-1]
        # the stop itself is never its own example
        svc.analyze(s, contexts["S01-D0"], force=True)
        assert "Решения мастера" not in prompts[-1]
        training.remove_example(s, "TPA-01", "S01", "S01-D0")
        s.commit()
        assert training.all_examples(s) == []


def test_fallback_model_used_when_main_is_overloaded(contexts, session_factory):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        model = json.loads(request.content)["model"]
        seen.append(model)
        return _reply(status=503) if model == "main" else _reply()

    with session_factory() as s:
        res = _service(handler, llm_fallback_models="backup").analyze(s, contexts["S01-D0"])
    assert seen == ["main", "main", "backup"]  # one retry, then the fallback model
    assert (res.provider, res.model) == ("llm", "backup")


def test_auth_error_does_not_try_fallback_models(contexts, session_factory):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content)["model"])
        return httpx.Response(401, text="bad key")

    with session_factory() as s:
        res = _service(handler, llm_fallback_models="backup").analyze(s, contexts["S01-D0"])
    assert seen == ["main"]
    assert res.provider == "local" and res.model == LOCAL_MODEL


def test_journal_uses_llm_for_every_stop(contexts, session_factory):
    svc = _service(lambda r: _reply())
    ctxs = [contexts[r] for r in ("S01-D0", "S01-D2")]
    with session_factory() as s:
        results = svc.analyze_many(s, ctxs)
        s.commit()
        assert [r.provider for r in results] == ["llm", "llm"]
        assert all(r.cached for r in svc.analyze_many(s, ctxs))


def test_evaluate_is_leave_one_out(contexts):
    pool = [_ex(contexts, rid) for rid in TRUTH]

    def fake_llm(ctx: StopContext, shots) -> StopClassification:
        assert all(e.context.stop_record_id != ctx.stop_record_id for e in shots)
        category = shots[0].category.value if shots else "иное"  # "learns" only from examples
        return StopClassification.model_validate({**REPLY, "category": category})

    report = training.evaluate(pool, fake_llm, "fake", k=3)
    local, zero, few = report.variants
    assert report.examples == len(TRUTH) and local.total == zero.total == few.total == len(TRUTH)
    assert zero.correct == list(TRUTH.values()).count("иное")
    assert few.accuracy > zero.accuracy
    assert report.to_dict()["variants"][2]["accuracy"] == round(few.accuracy, 4)


def test_export_jsonl_vertex_format(contexts):
    text = training.export_jsonl([_ex(contexts, "S01-D0")], "SYSTEM")
    line = json.loads(text.splitlines()[0])
    assert line["systemInstruction"]["parts"][0]["text"] == "SYSTEM"
    assert [c["role"] for c in line["contents"]] == ["user", "model"]
    assert json.loads(line["contents"][1]["parts"][0]["text"])["category"] == "поломка"


def test_training_api_follows_master_decisions(client):
    assert client.get("/api/ai/training").json()["examples"] == 0
    assert client.post("/api/ai/training/evaluate").status_code == 409

    client.put(f"{S01}/stops/S01-D0/decision", json={"action": "correct", "category": "иное"})
    client.put(f"{S01}/stops/S01-D2/decision", json={"action": "confirm"})
    stats = client.get("/api/ai/training").json()
    assert (stats["examples"], stats["corrected"]) == (2, 1)

    report = client.post("/api/ai/training/evaluate").json()
    assert report["examples"] == 2 and [v["name"] for v in report["variants"]] == ["локальная модель"]
    assert client.get("/api/ai/training").json()["last_eval"]["examples"] == 2

    export = client.get("/api/ai/training/export")
    assert export.status_code == 200 and len(export.text.strip().splitlines()) == 2

    client.put(f"{S01}/stops/S01-D0/decision", json={"action": "clarify"})
    assert client.get("/api/ai/training").json()["examples"] == 1
    client.delete(f"{S01}/stops/S01-D2/decision")
    assert client.get("/api/ai/training").json()["examples"] == 0
