"""Master decisions — the jury scenario: open 09:40, change category, refresh, totals stay 50 min / 76 %."""
from __future__ import annotations

import pytest

S01 = "/api/shifts/TPA-01/S01"


def _buckets(review: dict) -> dict[str, float]:
    return {b["key"]: b["minutes"] for b in review["reasons"]["buckets"] if b["minutes"]}


def test_initial_review_s01(client):
    review = client.get(f"{S01}/review").json()
    assert review["ai_provider"] == "local"
    d0, d2 = review["stops"]
    assert d0["stop"]["record_id"] == "S01-D0" and d0["stop"]["duration_s"] == 1800
    assert d0["status"] == "ai_proposal" and d0["effective_category"] == "поломка"
    assert d0["analysis"]["classification"]["evidence_refs"] == ["S01-A0", "S01-N0"]
    assert _buckets(review) == {"поломка": 30, "ожидание сырья": 20}
    assert review["reasons"]["total_min"] == 50
    assert review["ratios"]["oee"] == pytest.approx(0.76)


def test_correct_category_persists_and_recalculates(client):
    review = client.put(f"{S01}/stops/S01-D0/decision", json={"action": "correct", "category": "иное"}).json()
    assert _buckets(review) == {"иное": 30, "ожидание сырья": 20}
    assert review["reasons"]["total_min"] == 50
    assert review["ratios"]["oee"] == pytest.approx(0.76)
    d0 = review["stops"][0]
    assert d0["status"] == "corrected"
    assert d0["decision"]["ai_category"] == "поломка"  # model proposal kept next to the decision

    # "refresh the page": a fresh GET sees the saved choice
    again = client.get(f"{S01}/review").json()
    assert again["stops"][0]["decision"]["category"] == "иное"
    assert _buckets(again) == {"иное": 30, "ожидание сырья": 20}

    # the OEE endpoint is untouched by reasons
    assert client.get(S01).json()["oee"]["ratios"]["oee"] == pytest.approx(0.76)


def test_decision_survives_reimport(client):
    client.put(f"{S01}/stops/S01-D0/decision", json={"action": "correct", "category": "иное"})
    assert client.post("/api/imports/default").json()["status"] == "ok"
    review = client.get(f"{S01}/review").json()
    assert review["stops"][0]["decision"]["category"] == "иное"


def test_confirm_and_reset(client):
    review = client.put(f"{S01}/stops/S01-D0/decision", json={"action": "confirm"}).json()
    assert review["stops"][0]["status"] == "confirmed"
    assert review["stops"][0]["decision"]["category"] == "поломка"
    review = client.delete(f"{S01}/stops/S01-D0/decision").json()
    assert review["stops"][0]["decision"] is None
    assert review["stops"][0]["status"] == "ai_proposal"


def test_s04_conflict_then_master_answer(client):
    url = "/api/shifts/TPA-02/S04"
    review = client.get(f"{url}/review").json()
    d2 = next(s for s in review["stops"] if s["stop"]["record_id"] == "S04-D2")
    assert d2["status"] == "needs_clarification"
    assert d2["analysis"]["classification"]["clarification_question"]
    assert _buckets(review)["требует уточнения"] == 20

    review = client.put(f"{url}/stops/S04-D2/decision", json={
        "action": "correct", "category": "ожидание сырья", "comment": "Насос в норме, ждали гранулу",
    }).json()
    d2 = next(s for s in review["stops"] if s["stop"]["record_id"] == "S04-D2")
    assert d2["status"] == "corrected" and d2["decision"]["comment"] == "Насос в норме, ждали гранулу"
    assert "требует уточнения" not in _buckets(review)
    assert review["reasons"]["total_min"] == 28


def test_clarify_marks_pending(client):
    review = client.put(f"{S01}/stops/S01-D2/decision",
                        json={"action": "clarify", "comment": "Уточнить у кладовщика время заявки"}).json()
    assert review["stops"][1]["status"] == "needs_clarification"
    assert review["reasons"]["pending_min"] == 20 and review["reasons"]["total_min"] == 50


def test_validation_errors(client):
    assert client.put(f"{S01}/stops/S01-D0/decision", json={"action": "correct"}).status_code == 422
    assert client.put(f"{S01}/stops/S01-D0/decision",
                      json={"action": "correct", "category": "сломалось"}).status_code == 422
    assert client.put(f"{S01}/stops/S01-X9/decision", json={"action": "confirm"}).status_code == 404


def test_audit_trail(client):
    client.put(f"{S01}/stops/S01-D0/decision", json={"action": "correct", "category": "иное"})
    entries = client.get("/api/audit", params={"entity_key": "TPA-01/S01/S01-D0"}).json()
    assert entries[0]["action"] == "decision.correct"
    assert entries[0]["after"]["category"] == "иное" and entries[0]["before"] is None


def test_analyze_and_warmup(client):
    res = client.post(f"{S01}/stops/S01-D0/analyze").json()
    assert res["analysis"]["provider"] == "local"
    warm = client.post("/api/ai/warmup").json()
    assert warm["analyzed"] == 20 and warm["by_provider"] == {"local": 20}
