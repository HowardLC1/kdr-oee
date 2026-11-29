"""Phase 4: recurring losses (idea 04) and plan by product/day (ideas 06–07)."""
from __future__ import annotations

import pytest

from app.analytics.notes_cluster import TextItem, cluster_texts, similarity
from app.analytics.plan import plan_by_day, target_checks


def _machine(body: dict, machine_id: str) -> dict:
    return next(m for m in body["machines"] if m["machine_id"] == machine_id)


# ---------- clustering (pure) ----------

def test_similarity_groups_paraphrases_and_separates_causes():
    assert similarity("Пересчитывали тару по просьбе ОТК.", "пересчитали тару для ОТК") >= 0.6
    assert similarity("Пересчитывали тару по просьбе ОТК.", "Гранулу подвезли только к концу остановки.") < 0.6
    clusters = cluster_texts([
        TextItem("a", "Пересчитывали тару по просьбе ОТК."),
        TextItem("b", "Пересчитывали тару по просьбе ОТК"),
        TextItem("c", "Устранили течь, после проверки запустились."),
    ], scope="M")
    assert sorted(len(c.refs) for c in clusters) == [1, 2]
    again = cluster_texts([TextItem("x", "Пересчитывали тару по просьбе ОТК"),
                           TextItem("y", "Устранили течь, после проверки запустились")], scope="M")
    assert {c.cluster_id for c in clusters} == {c.cluster_id for c in again}  # ids are stable
    other_machine = cluster_texts([TextItem("z", "Пересчитывали тару по просьбе ОТК")], scope="N")
    assert other_machine[0].cluster_id not in {c.cluster_id for c in clusters}


# ---------- idea 04 via API ----------

def test_container_recount_cluster_tpa02(client):
    tpa02 = _machine(client.get("/api/analytics/recurring-losses").json(), "TPA-02")
    assert tpa02["stop_minutes"] == 189
    top = tpa02["recurring"][0]
    assert "тару" in top["label"]
    assert top["shifts"] == ["S02", "S04", "S08", "S10"]
    assert [e["minutes"] for e in top["episodes"]] == [32, 8, 32, 18]
    assert top["minutes"] == 90
    assert round(top["share_of_stop"] * 100, 1) == 47.6
    assert top["categories"] == {"иное": 90}
    assert top["includes_partial_shift"] is True  # S10 counts only the observed part of the shift


def test_other_recurring_clusters(client):
    body = client.get("/api/analytics/recurring-losses").json()
    tpa01 = {c["label"]: c for c in _machine(body, "TPA-01")["recurring"]}
    granule = next(c for label, c in tpa01.items() if "Гранулу" in label)
    assert (granule["shifts"], granule["minutes"]) == (["S01", "S03", "S07", "S09"], 95)  # idea 02
    leak = next(c for label, c in tpa01.items() if "течь" in label)
    assert (leak["shifts"], leak["minutes"]) == (["S01", "S05", "S07"], 87)  # idea 05
    tpa02 = {c["label"]: c for c in _machine(body, "TPA-02")["recurring"]}
    conflict = next(c for label, c in tpa02.items() if "не подтверждена" in label)
    assert conflict["categories"] == {"требует уточнения": 58}
    form = next(c for label, c in tpa02.items() if "форму" in label)
    assert form["minutes"] == 41  # idea 12


def test_confirm_cluster_writes_decisions(client):
    body = client.get("/api/analytics/recurring-losses", params={"machine_id": "TPA-02"}).json()
    cid = body["machines"][0]["recurring"][0]["cluster_id"]
    res = client.post(f"/api/analytics/recurring-losses/{cid}/confirm",
                      json={"category": "иное", "comment": "пересчёт тары"}).json()
    assert res["confirmed"] == 4 and all(e["status"] in ("confirmed", "corrected") for e in res["episodes"])
    review = client.get("/api/shifts/TPA-02/S02/review").json()
    d2 = next(s for s in review["stops"] if s["stop"]["record_id"] == "S02-D2")
    assert d2["decision"]["comment"] == "пересчёт тары"
    assert client.post("/api/analytics/recurring-losses/nope/confirm", json={"comment": "x"}).status_code == 404


def test_improvement_pdca(client):
    created = client.post("/api/analytics/improvements", json={
        "machine_id": "TPA-02", "cluster_id": "abc", "label": "Пересчитывали тару по просьбе ОТК",
        "action": "Готовить тару до запуска смены вместе с ОТК", "baseline_minutes": 90, "baseline_episodes": 4,
    }).json()
    assert created["id"] and created["review_after_shifts"] == 5
    listed = client.get("/api/analytics/improvements", params={"machine_id": "TPA-02"}).json()
    assert [i["id"] for i in listed] == [created["id"]] and listed[0]["baseline_minutes"] == 90


# ---------- ideas 06 / 07 ----------

def test_plan_by_day_reveals_hidden_deficit(engine_all):
    days = {d.day.isoformat(): d for d in plan_by_day([engine_all.get(k) for k in engine_all.keys()])}
    nov2 = days["2026-11-02"]
    assert (nov2.target_good, nov2.good, nov2.deviation) == (5150, 5179, 29)
    assert {r.key.shift_id: r.deviation for r in nov2.rows} == {"S03": -53, "S04": 82}
    assert nov2.hidden_deficit and nov2.short_products == ("Корпус",)
    assert days["2026-11-05"].preliminary  # S10 lost signal


def test_target_checks_idea07(engine_all):
    checks = {c.product: c for c in target_checks([engine_all.get(k) for k in engine_all.keys()])}
    body = checks["Корпус"]
    assert body.oee_required == pytest.approx(1500 / 1800)
    assert (body.shifts, body.good_min, body.good_max, body.missed_target) == (5, 1368, 1447, 5)


def test_plan_api(client):
    body = client.get("/api/analytics/plan").json()
    nov2 = next(d for d in body["days"] if d["day"] == "2026-11-02")
    assert nov2["deviation"] == 29 and nov2["hidden_deficit"] is True
    assert len(body["targets"]) == 2
