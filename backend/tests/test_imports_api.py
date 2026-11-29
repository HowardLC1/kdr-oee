"""Phase 6: CSV upload through the API — dry run, real import, schema errors, preserved decisions."""
from __future__ import annotations

from .conftest import DATA_DIRS

S01_DIR, ADV_DIR = DATA_DIRS


def _files(folder, prefix=""):
    return [("files", (f"{prefix}{p.name}", p.read_bytes(), "text/csv")) for p in sorted(folder.glob("*.csv"))]


def test_schema_endpoint(client):
    tables = {t["file"]: t for t in client.get("/api/imports/schema").json()}
    assert set(tables) == {"shifts.csv", "planned_breaks.csv", "states.csv", "messages.csv",
                           "notes.csv", "cycles.csv", "quality.csv"}
    assert "record_id" not in tables["quality.csv"]["columns"]


def test_dry_run_does_not_write_and_keeps_decisions(client):
    client.put("/api/shifts/TPA-01/S01/stops/S01-D0/decision", json={"action": "correct", "category": "иное"})
    history_before = len(client.get("/api/imports").json())
    report = client.post("/api/imports", params={"dry_run": True}, files=_files(S01_DIR)).json()
    assert report["status"] == "ok" and report["dry_run"] is True and report["batch_id"] is None
    assert report["shifts"] == ["TPA-01/S01"] and report["decisions_kept"] == 1
    (change,) = report["changes"]
    assert change["existed"] is True and change["before"] == change["after"]
    assert change["after"]["good"] == 1368
    assert len(client.get("/api/imports").json()) == history_before  # nothing recorded


def test_partial_upload_changes_note_and_keeps_decision(client):
    client.put("/api/shifts/TPA-01/S01/stops/S01-D0/decision", json={"action": "correct", "category": "иное"})
    notes = (S01_DIR / "notes.csv").read_text(encoding="utf-8-sig").replace(
        "Устранили течь, после проверки запустились.", "Устранили течь в контуре, проверили давление.")
    report = client.post("/api/imports", files=[("files", ("notes.csv", notes.encode("utf-8-sig"), "text/csv"))]).json()
    assert report["status"] == "ok" and report["tables"] == ["notes"] and report["batch_id"]
    assert report["decisions_kept"] == 1 and report["orphan_decisions"] == []
    stop = client.get("/api/shifts/TPA-01/S01/review").json()["stops"][0]
    assert stop["stop"]["notes"][0]["comment"].startswith("Устранили течь в контуре")
    assert stop["decision"]["category"] == "иное"
    assert client.get("/api/imports").json()[0]["id"] == report["batch_id"]


def test_two_folders_with_same_file_names(client):
    files = _files(S01_DIR, "basic/S01/") + _files(ADV_DIR, "advanced/")
    report = client.post("/api/imports", params={"dry_run": True}, files=files).json()
    assert report["status"] == "ok" and len(report["shifts"]) == 10
    assert report["rows"]["cycles"] == 720 + 7361


def test_schema_errors_are_reported_with_lines(client):
    bad_states = (
        "machine_id,shift_id,record_id,start,end,state\n"
        "TPA-01,S01,S01-R0,2026-11-01T08:00:00+05:00,2026-11-01T09:40:00+05:00,RUNNING\n"
    )
    report = client.post("/api/imports", files=[
        ("files", ("states.csv", bad_states.encode(), "text/csv")),
        ("files", ("readme.txt", b"hello", "text/plain")),
    ]).json()
    assert report["status"] == "rejected"
    errors = [i for i in report["issues"] if i["level"] == "error"]
    assert errors[0]["file"] == "states.csv" and errors[0]["line"] == 2 and "RUNNING" in errors[0]["message"]
    assert any(i["level"] == "warning" and i["file"] == "readme.txt" for i in report["issues"])
    # a rejected upload must not touch the existing shift
    assert client.get("/api/shifts/TPA-01/S01").json()["oee"]["ratios"]["oee"] > 0.75


def test_new_shift_is_reported_as_new(client):
    files = []
    for p in sorted(S01_DIR.glob("*.csv")):
        text = p.read_text(encoding="utf-8-sig").replace("S01", "S11").replace("2026-11-01", "2026-11-06")
        files.append(("files", (p.name, text.encode("utf-8-sig"), "text/csv")))
    report = client.post("/api/imports", files=files).json()
    assert report["status"] == "ok"
    (change,) = report["changes"]
    assert change["shift"] == "TPA-01/S11" and change["existed"] is False and change["before"] is None
    assert client.get("/api/shifts/TPA-01/S11").json()["oee"]["ratios"]["oee"] > 0.759


def test_missing_shift_row_is_rejected(client):
    notes = ("machine_id,shift_id,record_id,start,end,comment\n"
             "TPA-09,S99,N1,2026-11-01T09:00:00+05:00,2026-11-01T09:10:00+05:00,x\n")
    report = client.post("/api/imports", files=[("files", ("notes.csv", notes.encode(), "text/csv"))]).json()
    assert report["status"] == "rejected"
    assert any("нет сменного задания" in i["message"] for i in report["issues"])


def test_oversized_upload_is_rejected_before_reading_everything(client, monkeypatch):
    from app.api import imports as imports_api

    monkeypatch.setattr(imports_api, "MAX_TOTAL_BYTES", 1000)
    files = [("files", ("notes.csv", b"a" * 600, "text/csv")), ("files", ("states.csv", b"b" * 600, "text/csv"))]
    resp = client.post("/api/imports", files=files)
    assert resp.status_code == 413
    ok = client.post("/api/imports", params={"dry_run": True}, files=[("files", ("notes.csv", b"x" * 900, "text/csv"))])
    assert ok.status_code == 200  # within budget: parsed (and rejected as data), not refused by size
