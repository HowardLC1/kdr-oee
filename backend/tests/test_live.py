"""Phase 3: forecast (idea 01), emulator replay through the shared engine, SSE stream, material requests."""
from __future__ import annotations

import json

import pytest

from app.domain.forecast import forecast
from app.domain.matcher import match_stops
from app.domain.oee import compute_oee
from app.domain.records import ShiftKey
from app.engine.ordering import dataset_to_events
from app.live.emulator import EmulatorSession

from .conftest import at

KEY = ShiftKey("TPA-01", "S01")


@pytest.fixture
def emu(dataset) -> EmulatorSession:
    ds = dataset.filter_keys([KEY])
    return EmulatorSession("t", ds.shifts[0], dataset_to_events(ds), speed=60)


# ---------- forecast (case booklet p.5) ----------

def test_forecast_at_1400_matches_booklet(aggs):
    fc = forecast(aggs("TPA-01", "S01"), at(1, 14, 0), at(1, 14, 10), horizon_min=20)
    assert fc.produced_pcs == 1080 and fc.run_min == 300
    assert fc.pace_per_min == pytest.approx(3.6) and fc.ideal_per_min == 4
    table = {p.restart_at.strftime("%H:%M"): (round(p.pace_total_pcs), round(p.ideal_total_pcs)) for p in fc.curve}
    assert table["14:05"] == (1494, 1540)
    assert table["14:10"] == (1476, 1520)
    assert table["14:15"] == (1458, 1500)
    assert table["14:20"] == (1440, 1480)
    assert table["14:10"][1] - table["14:20"][1] == 40  # shifting restart 14:10 → 14:20 costs 40 pcs
    assert fc.deadline_ideal == at(1, 14, 15)  # ideal bound still reaches the plan if restarted by 14:15
    # at the current 3.6 pcs/min: restart 14:03 → 1080 + 3.6·117 = 1501 ≥ 1500; from 14:05 it is below plan
    assert fc.deadline_pace == at(1, 14, 3)
    assert fc.selected.ideal_total_pcs == pytest.approx(1520)


def test_forecast_accounts_for_planned_break(aggs):
    fc = forecast(aggs("TPA-01", "S01"), at(1, 11, 0), at(1, 11, 0))
    # 11:00→16:00 is 300 min, minus the 30-min break 11:50–12:20
    assert fc.selected.remaining_run_min == 270


# ---------- emulator ----------

def test_seek_to_1405_shows_open_stop(emu):
    emu.seek(at(1, 14, 5))
    snap = emu.snapshot()
    assert snap.current_state == "STOP" and snap.current_since == at(1, 14, 0)
    assert snap.oee.output.produced_pcs == 1080 and snap.oee.output.source == "cycles"
    assert snap.forecast.is_stopped and snap.forecast.stopped_since == at(1, 14, 0)
    open_stop = snap.stops[-1]
    assert open_stop.record_id == "S01-D2" and open_stop.is_open and open_stop.duration_s == 300
    assert [m.record_id for m in open_stop.messages] == ["S01-A2"]  # 14:00:07 already arrived
    assert open_stop.notes == ()  # master note becomes available only at 14:20
    assert snap.oee.ratios.oee is None  # OTK result only at shift close


def test_events_arrive_in_order_and_note_after_stop(emu):
    emu.seek(at(1, 14, 19, 59))
    assert all(e.record_id != "S01-N2" for e in emu.snapshot().recent_events)
    emu.advance_to(at(1, 14, 20))
    recent = emu.snapshot().recent_events
    assert [e.type for e in recent[:3]] == ["NoteAdded", "StateStarted", "StateEnded"]  # newest first
    assert recent[0].record_id == "S01-N2"


def test_full_replay_equals_csv_import(emu, aggs):
    emu.play()
    emu.advance_to(at(1, 16, 0))
    assert emu.status == "finished"
    live = emu.snapshot().oee
    batch = compute_oee(aggs("TPA-01", "S01"))
    assert live.ratios == batch.ratios
    assert live.ratios.oee == pytest.approx(0.76)
    assert [s.record_id for s in match_stops(emu.aggregate)] == ["S01-D0", "S01-D2"]


def test_seek_backwards_is_deterministic(emu):
    emu.seek(at(1, 15, 0))
    later = emu.snapshot().oee.output.produced_pcs
    emu.seek(at(1, 14, 0))
    assert emu.snapshot().oee.output.produced_pcs == 1080 < later


def test_speed_validation(emu):
    with pytest.raises(ValueError):
        emu.set_speed(0)
    emu.set_speed(120)
    assert emu.speed == 120


# ---------- API ----------

def test_live_api_seek_forecast_and_stream(client):
    snap = client.post("/api/live/sessions", json={"machine_id": "TPA-01", "shift_id": "S01", "speed": 120}).json()
    sid = snap["session_id"]
    assert snap["status"] == "paused" and snap["virtual_now"] == "2026-11-01T08:00:00+05:00"

    snap = client.post(f"/api/live/sessions/{sid}/control", json={"action": "seek", "t": "14:05"}).json()
    assert snap["current_state"] == "STOP" and snap["oee"]["output"]["produced_pcs"] == 1080

    fc = client.get(f"/api/live/sessions/{sid}/forecast", params={"restart_at": "14:20"}).json()
    assert round(fc["selected"]["ideal_total_pcs"]) == 1480 and round(fc["selected"]["pace_total_pcs"]) == 1440

    with client.stream("GET", f"/api/live/sessions/{sid}/stream") as resp:
        assert resp.headers["content-type"].startswith("text/event-stream")
        lines = resp.iter_lines()
        assert next(lines) == "event: snapshot"
        payload = json.loads(next(lines).removeprefix("data: "))
    assert payload["session_id"] == sid and payload["virtual_now"] == "2026-11-01T14:05:00+05:00"

    assert client.post(f"/api/live/sessions/{sid}/control", json={"action": "speed", "speed": 10}).json()["speed"] == 10
    assert client.post(f"/api/live/sessions/{sid}/control", json={"action": "seek", "t": "25:00"}).status_code == 422
    assert client.delete(f"/api/live/sessions/{sid}").status_code == 200
    assert client.get(f"/api/live/sessions/{sid}").status_code == 404


def test_live_unknown_shift(client):
    assert client.post("/api/live/sessions", json={"machine_id": "X", "shift_id": "Y"}).status_code == 404


def test_material_request_flow(client):
    created = client.post("/api/material-requests", json={
        "machine_id": "TPA-01", "shift_id": "S01", "state_record_id": "S01-D2",
        "requested_at": "2026-11-01T14:05:00+05:00", "expected_at": "2026-11-01T14:10:00+05:00",
    }).json()
    assert created["status"] == "confirmed" and created["material"] == "Гранула"
    rid = created["id"]
    moved = client.patch(f"/api/material-requests/{rid}", json={"expected_at": "2026-11-01T14:20:00+05:00"}).json()
    assert moved["expected_at"] == "2026-11-01T14:20:00+05:00"
    done = client.patch(f"/api/material-requests/{rid}", json={"delivered_at": "2026-11-01T14:19:00+05:00"}).json()
    assert done["status"] == "delivered" and done["wait_min"] == 14 and done["delay_vs_expected_min"] == -1
    listed = client.get("/api/material-requests", params={"machine_id": "TPA-01", "shift_id": "S01"}).json()
    assert [r["id"] for r in listed] == [rid]
    assert client.post("/api/material-requests", json={
        "machine_id": "TPA-01", "shift_id": "S01", "requested_at": "2026-11-01T14:05:00",
    }).status_code == 422
    assert client.patch("/api/material-requests/999", json={"status": "cancelled"}).status_code == 404
