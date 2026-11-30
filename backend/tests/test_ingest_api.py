"""Real-data intake (POST /api/ingest), real-time forecast and the fixes found in the endpoint review."""
from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth.security import hash_password, verify_password
from app.config import Settings
from app.main import create_app
from tests.conftest import DATA_DIRS

TOKEN = "gateway-secret"
GATEWAY = {"Authorization": f"Bearer {TOKEN}"}  # no X-KDR-Request: a gateway has no browser cookie

SHIFT = {"machine_id": "TPA-01", "shift_id": "S11", "product": "Корпус",
         "start": "2026-11-12T08:00:00+05:00", "end": "2026-11-12T16:00:00+05:00",
         "planned_seconds": 27000, "ideal_cycle_s": 30, "active_cavities": 2, "target_good": 1500}


def state(record_id: str, start: str, end: str, kind: str) -> dict:
    return {"machine_id": "TPA-01", "shift_id": "S11", "record_id": record_id,
            "start": f"2026-11-12T{start}:00+05:00", "end": f"2026-11-12T{end}:00+05:00", "state": kind}


def _app(**extra):
    options = dict(database_url="sqlite://", data_dirs=DATA_DIRS, auto_import=True, llm_api_key=None,
                   demo_mode=True, ingest_token=TOKEN)
    options.update(extra)
    return create_app(Settings(**options))


@pytest.fixture
def gateway():
    with TestClient(_app()) as c:
        yield c


def _login(c: TestClient, role: str = "director") -> None:
    assert c.post("/api/auth/demo", json={"role": role}, headers={"X-KDR-Request": "1"}).status_code == 200


def test_gateway_appends_rows_and_resend_is_idempotent(gateway):
    first = {"source": "TPA-01 gateway", "shifts": [SHIFT], "states": [state("S11-R0", "08:00", "09:40", "RUN")]}
    report = gateway.post("/api/ingest", json=first, headers=GATEWAY).json()
    assert report["status"] == "ok" and report["shifts"] == ["TPA-01/S11"]

    stop = {"source": "TPA-01 gateway", "states": [state("S11-D0", "09:40", "10:10", "STOP")],
            "messages": [{"machine_id": "TPA-01", "shift_id": "S11", "record_id": "S11-A0",
                          "time": "2026-11-12T09:40:07+05:00", "message": "Падение давления в контуре"}]}
    for _ in range(2):  # a retry of the same record must not duplicate it
        assert gateway.post("/api/ingest", json=stop, headers=GATEWAY).json()["status"] == "ok"

    _login(gateway)
    timeline = gateway.get("/api/shifts/TPA-01/S11/timeline").json()
    assert [i["record_id"] for i in timeline["intervals"]][:2] == ["S11-R0", "S11-D0"]  # first batch kept
    stops = gateway.get("/api/shifts/TPA-01/S11/stops").json()
    assert len(stops) == 1 and stops[0]["messages"][0]["text"] == "Падение давления в контуре"
    audit = gateway.get("/api/audit").json()
    assert any(e["actor"] == "gateway" and e["action"] == "import.commit" for e in audit)


def test_replace_mode_and_dry_run(gateway):
    base = {"source": "export", "shifts": [SHIFT],
            "states": [state("S11-R0", "08:00", "09:00", "RUN"), state("S11-D0", "09:00", "09:30", "STOP")]}
    gateway.post("/api/ingest", json=base, headers=GATEWAY)
    corrected = {"source": "export", "mode": "replace", "states": [state("S11-R0", "08:00", "10:00", "RUN")]}
    preview = gateway.post("/api/ingest?dry_run=true", json=corrected, headers=GATEWAY).json()
    assert preview["dry_run"] and preview["changes"][0]["after"]["stops"] == 0
    _login(gateway)
    assert len(gateway.get("/api/shifts/TPA-01/S11/stops").json()) == 1  # dry run wrote nothing
    gateway.post("/api/ingest", json=corrected, headers=GATEWAY)
    assert gateway.get("/api/shifts/TPA-01/S11/stops").json() == []  # replace dropped the old STOP


@pytest.mark.parametrize("row,fragment", [
    ({**SHIFT, "planned_seconds": True}, "логическое"),
    ({**SHIFT, "start": "2026-11-12T08:00:00"}, "часового пояса"),
    ({k: v for k, v in SHIFT.items() if k != "product"}, "нет полей"),
])
def test_bad_rows_are_rejected_with_table_and_index(gateway, row, fragment):
    report = gateway.post("/api/ingest", json={"source": "gw", "shifts": [row]}, headers=GATEWAY).json()
    assert report["status"] == "rejected"
    issue = report["issues"][0]
    assert issue["file"] == "gw:shifts" and issue["line"] == 0 and fragment in issue["message"]


def test_ingest_auth(gateway):
    body = {"source": "gw", "shifts": [SHIFT]}
    assert gateway.post("/api/ingest", json=body, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert gateway.post("/api/ingest", json=body, headers={"X-KDR-Request": "1"}).status_code == 401  # no login
    _login(gateway, "operator")
    assert gateway.post("/api/ingest", json=body).status_code == 403  # browser session still needs the CSRF header
    assert gateway.post("/api/ingest", json=body, headers={"X-KDR-Request": "1"}).status_code == 403  # no right
    _login(gateway, "planner")
    assert gateway.post("/api/ingest", json=body, headers={"X-KDR-Request": "1"}).json()["status"] == "ok"


def test_token_is_refused_when_none_is_configured():
    with TestClient(_app(ingest_token=None)) as c:
        assert c.post("/api/ingest", json={"source": "gw", "shifts": [SHIFT]}, headers=GATEWAY).status_code == 401


def test_otk_summary_keeps_the_other_scope(client):
    """Bug fix: saving one OTK scope used to wipe the other one of the same shift."""
    body = {"produced": 2900, "rejected": 80, "scope": "whole_shift", "source": "журнал ОТК"}
    assert client.post("/api/tooling/TPA-02/S10/quality-summary", json=body).json()["status"] == "ok"
    scopes = {q["scope"] for q in client.get("/api/tooling/TPA-02/S10").json()["quality"]}
    assert scopes == {"observed_cycles_only", "whole_shift"}


def test_real_time_forecast_matches_emulator(client):
    fc = client.get("/api/shifts/TPA-01/S01/forecast", params={
        "at": "2026-11-01T14:05:00+05:00", "restart_at": "2026-11-01T14:10:00+05:00"}).json()
    assert (fc["produced_pcs"], fc["run_min"], fc["is_stopped"]) == (1080, 300.0, True)
    assert round(fc["selected"]["ideal_total_pcs"]) == 1520
    assert client.get("/api/shifts/TPA-01/S01/forecast", params={"at": "2026-11-01T14:05:00"}).status_code == 422


def test_reports_do_not_call_the_llm():
    """Bug fix: analytics and pilot reports must read the cache / offline model, not fire LLM calls per stop."""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        reply = {"category": "иное", "confidence": 0.5, "explanation": "x", "message_reading": "",
                 "note_reading": "", "evidence_refs": [], "needs_clarification": False, "clarification_question": None}
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(reply)}}]})

    settings = Settings(database_url="sqlite://", data_dirs=DATA_DIRS, auto_import=True, demo_mode=True,
                        llm_api_key="k", llm_base_url="http://llm.local/v1", llm_retry_delay_s=0)
    with TestClient(create_app(settings, ai_transport=httpx.MockTransport(handler)),
                    headers={"X-KDR-Request": "1"}) as c:
        _login(c)
        for path in ("/api/analytics/recurring-losses", "/api/analytics/repairs", "/api/pilot/metrics",
                     "/api/analytics/compare?a=TPA-01/S01&b=TPA-01/S05"):
            assert c.get(path).status_code == 200
        assert calls == []
        assert c.get("/api/shifts/TPA-01/S01/review").json()["stops"][0]["analysis"]["provider"] == "llm"
        assert calls


def test_damaged_password_hash_refuses_login_instead_of_500():
    assert verify_password("x", "not-a-hash") is False
    assert verify_password("pw", hash_password("pw")) is True


def test_emulator_sessions_of_one_user_never_evict_another(client):
    body = {"machine_id": "TPA-01", "shift_id": "S01"}
    _login(client, "operator")  # first user (one event loop, as on the server)
    theirs = client.post("/api/live/sessions", json=body).json()["session_id"]
    _login(client, "director")  # a new login = another owner
    mine = [client.post("/api/live/sessions", json=body).json()["session_id"] for _ in range(5)]
    registry = client.app.state.live._sessions
    assert theirs in registry  # someone else's session survives my five tabs
    assert mine[0] not in registry and mine[-1] in registry  # only my oldest went away
    assert sum(1 for sid in mine if sid in registry) == 3
