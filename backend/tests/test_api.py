from __future__ import annotations

import pytest


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["db"] is True
    assert body["ai_provider"] in {"llm", "rules"}


def test_list_shifts(client):
    items = client.get("/api/shifts").json()
    assert [i["key"]["shift_id"] for i in items] == [f"S{i:02d}" for i in range(1, 11)]
    s10 = items[-1]
    assert s10["preliminary"] is True


def test_s01_summary(client):
    body = client.get("/api/shifts/TPA-01/S01").json()
    assert body["oee"]["ratios"]["oee"] == pytest.approx(0.76)
    assert body["oee"]["plan"]["underrun_pcs"] == 132
    assert body["oee"]["at"] == "2026-11-01T16:00:00+05:00"
    assert body["stops_count"] == 2
    assert len(body["cycles"]["series"]) == 4


def test_s01_stops_timeline_cycles(client):
    stops = client.get("/api/shifts/TPA-01/S01/stops").json()
    assert stops[0]["record_id"] == "S01-D0"
    assert stops[0]["messages"][0]["record_id"] == "S01-A0"
    assert stops[0]["status"] == "matched"
    timeline = client.get("/api/shifts/TPA-01/S01/timeline").json()
    assert [i["state"] for i in timeline["intervals"]] == ["RUN", "STOP", "RUN", "BREAK", "RUN", "STOP", "RUN"]
    cycles = client.get("/api/shifts/TPA-01/S01/cycles").json()
    assert len(cycles["points"]) == 720


def test_unknown_shift_404(client):
    assert client.get("/api/shifts/TPA-09/S99").status_code == 404


def test_reimport_endpoint(client):
    body = client.post("/api/imports/default").json()
    assert body["status"] == "ok" and len(body["shifts"]) == 10


def test_pilot_metrics_baseline_and_acceptance(client):
    body = client.get("/api/pilot/metrics").json()
    tpa01 = next(m for m in body["machines"] if m["machine_id"] == "TPA-01")
    assert tpa01["shifts"] == 5
    assert tpa01["avg_minutes_by_reason"]["ожидание сырья"] == pytest.approx(95 / 5)  # idea 02 baseline
    assert body["ai"]["stops_total"] == 20
    assert body["ai"]["proposals_needing_clarification"] == 6  # S03,S05,S09 «нет подробностей» + S04,S06,S10 conflict
    assert body["ai"]["acceptance_rate"] is None
    client.put("/api/shifts/TPA-01/S01/stops/S01-D0/decision", json={"action": "confirm"})
    client.put("/api/shifts/TPA-01/S01/stops/S01-D2/decision", json={"action": "correct", "category": "иное"})
    ai = client.get("/api/pilot/metrics").json()["ai"]
    assert (ai["decisions_total"], ai["decisions_accepted"], ai["acceptance_rate"]) == (2, 1, 0.5)


def test_built_frontend_is_served_with_spa_fallback(tmp_path):
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><div id=root></div>", encoding="utf-8")
    (tmp_path / "assets" / "app.js").write_text("console.info(1)", encoding="utf-8")
    settings = Settings(database_url="sqlite://", auto_import=False, llm_api_key=None, static_dir=tmp_path)
    with TestClient(create_app(settings)) as c:
        assert "id=root" in c.get("/").text
        assert "id=root" in c.get("/shift/TPA-01/S01").text  # client-side route → index.html
        assert c.get("/assets/app.js").text == "console.info(1)"
        assert c.get("/api/health").json()["status"] == "ok"
        assert c.get("/api/does-not-exist").status_code == 404
        assert "id=root" in c.get("/../../backend/.env").text  # no path escape: falls back to index
