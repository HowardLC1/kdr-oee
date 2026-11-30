"""Regression coverage for role boundaries and the new operational workflows."""
from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.config import Settings
from app.db.models import AccountRow
from app.main import create_app


def switch(client, role):
    response = client.post("/api/auth/demo", json={"role": role})
    assert response.status_code == 200, response.text
    return response.json()


def test_account_login_demo_opt_in_and_cookie_revocation():
    settings = Settings(database_url="sqlite://", auto_import=False, llm_api_key=None, demo_mode=False)
    app = create_app(settings)
    with app.state.session_factory.begin() as db:
        db.add(AccountRow(username="stock", name="Склад", role="warehouse",
                          password_hash=hash_password("local-only-test-password"), active=True))
    with TestClient(app, headers={"X-KDR-Request": "1"}) as client:
        assert client.get("/api/material-requests").status_code == 401
        assert client.post("/api/auth/demo", json={"role": "director"}).status_code == 404
        creds = {"username": "stock", "password": "local-only-test-password", "role": "director"}
        denied = client.post("/api/auth/login", headers={"X-KDR-Request": "0"}, json=creds)
        assert denied.status_code == 403
        login = client.post("/api/auth/login", json=creds)
        assert login.json()["role"] == "warehouse"
        assert "HttpOnly" in login.headers["set-cookie"]
        assert client.get("/api/material-requests").status_code == 200
        assert client.get("/api/overview").status_code == 403
        token = client.cookies["kdr_session"]
        assert client.post("/api/auth/logout").status_code == 200
        client.cookies.set("kdr_session", token)
        assert client.get("/api/material-requests").status_code == 401


def test_staff_access_and_audit_uses_authenticated_account(client):
    switch(client, "planner")
    assert client.get("/api/analytics/plan").status_code == 200
    assert client.get("/api/analytics/repairs").status_code == 403
    assert client.get("/api/shifts/TPA-01/S01/timeline").json()["notes"] == []
    assert client.get("/api/shifts/TPA-01/S01/review").status_code == 403

    switch(client, "master")
    decision = client.put("/api/shifts/TPA-01/S01/stops/S01-D0/decision",
                          json={"action": "correct", "category": "иное", "actor": "someone-else"})
    assert decision.json()["stops"][0]["decision"]["decided_by"] == "demo-master"
    created = client.post("/api/material-requests", json={
        "machine_id": "TPA-01", "shift_id": "S01", "state_record_id": "S01-D2",
        "requested_at": "2026-11-01T14:05:00+05:00",
    })
    assert created.json()["status"] == "requested"
    url = f"/api/material-requests/{created.json()['id']}"
    eta = {"expected_at": "2026-11-01T14:10:00+05:00"}
    assert client.patch(url, json=eta).status_code == 403
    switch(client, "warehouse")
    assert client.patch(url, json=eta).json()["status"] == "confirmed"
    assert client.post("/api/imports/default").status_code == 403


def test_emulator_session_is_private_to_login(client):
    with TestClient(client.app, headers={"X-KDR-Request": "1"}) as other:
        switch(other, "operator")
        assert other.post("/api/live/sessions", json={}).status_code == 422  # no hidden default shift
        created = other.post("/api/live/sessions", json={"machine_id": "TPA-01", "shift_id": "S01"})
        path = "/api/live/sessions/" + created.json()["session_id"]
        assert client.get(path).status_code == 404
        assert other.get(path).status_code == 200
        assert other.post("/api/auth/logout").status_code == 200


def test_simultaneous_stops_assign_accept_and_close(client):
    report = client.get("/api/dispatch?day=2026-11-01").json()["result"]
    assert (report["machine_minutes"], report["any_machine_minutes"], report["simultaneous_minutes"]) == (100, 62, 38)
    assert [window["minutes"] for window in report["windows"]] == [18, 20]
    assert [stop["record_id"] for stop in report["windows"][0]["stops"]] == ["S01-D0", "S02-D0"]

    url = "/api/dispatch/TPA-01/S01/S01-D0/task"
    created = client.post(url, json={"assignee_role": "mechanic", "note": "Проверить гидравлику"})
    assert created.json()["status"] == "assigned"
    assert client.post(url, json={"assignee_role": "operator"}).status_code == 409

    switch(client, "operator")
    assert client.get("/api/dispatch").json()["tasks"] == []
    assert client.patch(url, json={"status": "accepted"}).status_code == 404
    switch(client, "mechanic")
    assert len(client.get("/api/dispatch").json()["tasks"]) == 1
    assert client.patch(url, json={"status": "done"}).status_code == 409
    assert client.patch(url, json={"status": "accepted"}).json()["status"] == "accepted"
    assert client.patch(url, json={"status": "done"}).json()["status"] == "done"


def test_mold_count_changeover_acceptance_and_forecast(client):
    base = "/api/tooling/TPA-02/S02"
    switch(client, "technologist")
    assert client.post("/api/tooling/molds", json={"code": "LID-4", "product": "Крышка", "total_cavities": 4}).status_code == 201
    setup_data = {"mold_code": "LID-4", "active_cavities": 4, "effective_at": "2026-11-01T08:00:00+05:00", "source": "Паспорт"}
    setup = client.post(base + "/setups", json=setup_data)
    assert setup.status_code == 201, setup.text
    count = client.post(base + "/counts", json={
        "setup_id": setup.json()["id"], "cycles": 20, "actual": 60, "measured_at": "2026-11-01T08:15:00+05:00",
        "source": "Контрольный подсчёт",
    }).json()
    assert (count["expected"], count["actual"]) == (80, 60)
    setup_data.update(active_cavities=3, effective_at="2026-11-01T08:16:00+05:00", source="Осмотр")
    assert client.post(base + "/setups", json=setup_data).status_code == 201

    change = base + "/changeovers/S02-D0"
    data = {"last_good_at": "2026-11-01T09:39:00+05:00", "first_cycle_at": "2026-11-01T09:58:30+05:00"}
    assert client.post(change, json=data).status_code == 201
    accept = {"first_accepted_at": "2026-11-01T10:01:00+05:00"}
    assert client.post(change + "/accept", json=accept).status_code == 403
    switch(client, "quality")
    result = client.post(change + "/accept", json=accept).json()
    assert (result["setup_minutes"], result["wait_quality_minutes"], result["total_minutes"]) == (19.5, 2.5, 22)
    assert client.post(change + "/accept", json=accept).status_code == 409
    defect = client.post(base + "/defects", json={
        "observed_at": "2026-11-01T10:01:00+05:00", "material_lot": "LOT-A", "cycle_no": 1,
        "mold_code": "LID-4", "cavity": 2, "rejected": 1,
    })
    assert defect.status_code == 201, defect.text

    switch(client, "director")
    snapshot = client.post("/api/live/sessions", json={"machine_id": "TPA-02", "shift_id": "S02"}).json()
    assert snapshot["forecast"]["ideal_per_min"] == 10
    path = f"/api/live/sessions/{snapshot['session_id']}/control"
    client.post(path, json={"action": "play"})
    replay = client.post(path, json={"action": "seek", "t": "08:17", "pause_on_seek": True}).json()
    assert replay["status"] == "paused" and replay["virtual_now"] == "2026-11-01T08:17:00+05:00"
    assert replay["forecast"]["active_cavities"] == 3 and replay["forecast"]["ideal_per_min"] == 7.5
    assert client.post("/api/imports/default").status_code == 200
    assert len(client.get(base).json()["setups"]) == 2


def test_quality_summary_recalculates_plan_and_preserves_decisions(client):
    client.put("/api/shifts/TPA-01/S01/stops/S01-D0/decision", json={"action": "correct", "category": "иное"})
    switch(client, "quality")
    base = "/api/tooling/TPA-01/S01"
    data = {"produced": 1440, "rejected": 82, "scope": "whole_shift", "source": "Уточнённая ведомость"}
    assert client.post(base + "/quality-summary", json=data).status_code == 200
    assert client.post(base + "/quality-summary", json={**data, "rejected": 1441}).status_code == 422
    summary = client.get("/api/shifts/TPA-01/S01").json()
    assert summary["oee"]["output"]["good_pcs"] == 1358
    switch(client, "director")
    review = client.get("/api/shifts/TPA-01/S01/review").json()
    assert review["stops"][0]["decision"]["category"] == "иное"
    audit = client.get("/api/audit").json()
    assert audit[0]["actor"] == "demo-quality"
