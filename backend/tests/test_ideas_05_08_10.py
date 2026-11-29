"""Phase 7: repair history (05), shift comparison (08), reconciliation of a no-signal gap (10)."""
from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta

import pytest

from .conftest import DATA_DIRS

ADV_DIR = DATA_DIRS[1]


# ---------- idea 05 ----------

def test_repair_history_pressure_leak(client):
    histories = client.get("/api/analytics/repairs", params={"machine_id": "TPA-01"}).json()
    leak = next(h for h in histories if "давления" in h["signal"])
    assert [e["shift_id"] for e in leak["episodes"]] == ["S01", "S05", "S07"]
    assert [e["minutes"] for e in leak["episodes"]] == [30, 32, 25]
    assert leak["minutes"] == 87
    assert leak["repeat_days"] == [2, 1]  # 01.11 → 03.11 → 04.11
    assert all("давления" in h["signal"] for h in histories)  # granule / "no details" stops are not repairs


def test_repair_history_for_stop_and_link(client):
    h = client.get("/api/analytics/repairs/for-stop/TPA-01/S07/S07-D0").json()
    assert h and len(h["episodes"]) == 3 and h["links"] == []
    assert client.get("/api/analytics/repairs/for-stop/TPA-01/S01/S01-D2").json() is None  # granule wait
    linked = client.post(f"/api/analytics/repairs/{h['cluster_id']}/link", json={
        "same_unit": True, "unit": "уплотнение гидроцилиндра", "ticket": "РЗ-117",
    }).json()
    assert linked["links"][0]["ticket"] == "РЗ-117" and linked["links"][0]["same_unit"] is True
    assert client.post("/api/analytics/repairs/nope/link", json={"same_unit": False}).status_code == 404


def test_repair_history_conflict_cluster_tpa02(client):
    histories = client.get("/api/analytics/repairs", params={"machine_id": "TPA-02"}).json()
    pump = next(h for h in histories if "гидронасоса" in h["signal"])
    assert [e["shift_id"] for e in pump["episodes"]] == ["S04", "S06", "S10"]
    assert pump["unconfirmed"] == 3  # each still needs the master's answer


# ---------- idea 08 ----------

def test_compare_s01_s05(client):
    body = client.get("/api/analytics/compare", params={"a": "TPA-01/S01", "b": "TPA-01/S05"}).json()
    r = body["result"]
    assert r["comparable"] is True and r["delta_good"] == 2
    factors = {f["factor"]: f for f in r["factors"]}
    assert (factors["stops"]["loss_a"], factors["stops"]["loss_b"]) == pytest.approx((200, 248))
    assert [round(f["contribution"]) for f in r["factors"]] == [-48, 26, 24]
    assert r["residual"] == pytest.approx(0)
    assert body["a"]["stop_min"] == 50 and body["b"]["stop_min"] == 62
    assert [s["stop_record_id"] for s in body["b"]["stops"]] == ["S05-D0", "S05-D2"]


def test_compare_different_products_is_flagged(client):
    r = client.get("/api/analytics/compare", params={"a": "TPA-01/S01", "b": "TPA-02/S02"}).json()["result"]
    assert r["comparable"] is False and "Разные изделия" in r["reason"]
    assert client.get("/api/analytics/compare", params={"a": "TPA-01", "b": "TPA-01/S05"}).status_code == 422
    assert client.get("/api/analytics/compare", params={"a": "TPA-01/S01", "b": "TPA-01/S99"}).status_code == 404


# ---------- idea 10 ----------

def _rows(name: str, shift: str) -> tuple[list[str], list[dict]]:
    text = (ADV_DIR / name).read_text(encoding="utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    return list(reader.fieldnames or []), [r for r in reader if r["shift_id"] == shift]


def _csv(header: list[str], rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=header, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _confirmed_s10_files() -> list:
    """Controller archive for 12:08–13:48: the machine ran at the ideal 24 s cycle (250 cycles × 4 pcs)."""
    h_states, states = _rows("states.csv", "S10")
    for r in states:
        if r["state"] == "NO_SIGNAL":
            r["state"] = "RUN"
    h_cycles, cycles = _rows("cycles.csv", "S10")
    start = datetime.fromisoformat("2026-11-05T12:08:00+05:00")
    next_no = max(int(c["cycle_no"]) for c in cycles) + 1
    for i in range(250):
        cycles.append({"machine_id": "TPA-02", "shift_id": "S10", "cycle_no": str(next_no + i),
                       "end": (start + timedelta(seconds=24 * (i + 1))).isoformat(), "duration_s": "24",
                       "produced": "4"})
    h_quality, _ = _rows("quality.csv", "S10")
    quality = [{"machine_id": "TPA-02", "shift_id": "S10", "scope": "whole_shift", "produced": "3836",
                "rejected": "100"}]
    return [("files", ("states.csv", _csv(h_states, states), "text/csv")),
            ("files", ("cycles.csv", _csv(h_cycles, cycles), "text/csv")),
            ("files", ("quality.csv", _csv(h_quality, quality), "text/csv"))]


def test_s10_reconciliation_flow(client):
    url = "/api/shifts/TPA-02/S10"
    status = client.get(f"{url}/coverage").json()
    assert status["coverage"]["preliminary"] is True
    (gap,) = status["gaps"]
    assert (gap["record_id"], gap["minutes"]) == ("S10-G", 100)
    assert status["versions"][-1]["good"] == 2757 and status["versions"][-1]["preliminary"] is True

    status = client.post(f"{url}/coverage-checks", json={
        "interval_record_id": "S10-G", "source": "архив контроллера", "comment": "запросить счётчик циклов",
    }).json()
    assert status["checks"][0]["status"] == "requested"

    report = client.post("/api/imports", files=_confirmed_s10_files()).json()
    assert report["status"] == "ok", report["issues"]
    (change,) = report["changes"]
    assert change["before"]["good"] == 2757 and change["after"]["good"] == 3736
    assert change["after"]["preliminary"] is False

    status = client.get(f"{url}/coverage").json()
    assert status["coverage"]["preliminary"] is False and status["coverage"]["ratio"] == 1
    assert status["gaps"] == []
    check = status["checks"][0]
    assert check["status"] == "resolved" and check["resolved_by_batch"] == report["batch_id"]
    assert [(v["good"], v["preliminary"]) for v in status["versions"]][-2:] == [(2757, True), (3736, False)]


def test_coverage_check_validation(client):
    assert client.post("/api/shifts/TPA-02/S10/coverage-checks", json={"source": "наугад"}).status_code == 422
    assert client.get("/api/shifts/TPA-01/S01/coverage").json()["gaps"] == []
