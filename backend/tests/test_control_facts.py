"""Control facts for advanced shifts S02–S10 (ideas 01–12 of the case booklet)."""
from __future__ import annotations

from collections import defaultdict

import pytest

from app.domain.matcher import match_stops
from app.domain.oee import compute_oee

GOOD = {
    "S01": 1368, "S02": 3535, "S03": 1447, "S04": 3732, "S05": 1370,
    "S06": 3675, "S07": 1437, "S08": 3649, "S09": 1438, "S10": 2757,
}


def _all(engine_all):
    return {k.shift_id: engine_all.get(k) for k in engine_all.keys()}


def test_ten_shifts_loaded(engine_all):
    assert sorted(k.shift_id for k in engine_all.keys()) == [f"S{i:02d}" for i in range(1, 11)]


@pytest.mark.parametrize("shift_id,good", GOOD.items())
def test_good_output(engine_all, shift_id, good):
    assert compute_oee(_all(engine_all)[shift_id]).output.good_pcs == good


def test_idea06_plan_by_product_day(engine_all):
    shifts = _all(engine_all)
    s03, s04 = compute_oee(shifts["S03"]), compute_oee(shifts["S04"])
    assert s03.plan.underrun_pcs == 53
    assert s04.plan.underrun_pcs == -82
    day_target = s03.plan.target_good_pcs + s04.plan.target_good_pcs
    day_good = s03.output.good_pcs + s04.output.good_pcs
    assert (day_target, day_good, day_good - day_target) == (5150, 5179, 29)


def test_idea10_s10_no_signal(engine_all):
    res = compute_oee(_all(engine_all)["S10"])
    assert res.times.run_min == 312
    assert res.times.stop_min == 38
    assert res.times.no_signal_min == 100
    assert res.coverage.ratio == pytest.approx(350 / 450)
    assert round(res.coverage.ratio * 100, 1) == 77.8
    assert res.coverage.preliminary
    assert set(res.coverage.reasons) == {"no_signal", "quality_scope_partial"}
    assert res.coverage.good_range_pcs == (2757, 3757)
    assert res.ratios.availability == pytest.approx(312 / 350)
    assert res.output.produced_pcs == 2836 and res.output.rejected_pcs == 79


def test_idea04_container_recount(engine_all):
    total = 0.0
    recount = []
    for key in engine_all.keys():
        if key.machine_id != "TPA-02":
            continue
        for stop in match_stops(engine_all.get(key)):
            total += stop.duration_s / 60
            if any("тару" in n.comment for n in stop.notes):
                recount.append((key.shift_id, stop.duration_s / 60))
    assert recount == [("S02", 32), ("S04", 8), ("S08", 32), ("S10", 18)]
    assert total == 189
    assert round(90 / total * 100, 1) == 47.6


def test_idea05_repair_history(engine_all):
    hits = []
    for key in engine_all.keys():
        for stop in match_stops(engine_all.get(key)):
            if any("давлени" in m.text for m in stop.messages) and any("течь" in n.comment for n in stop.notes):
                hits.append((key.shift_id, stop.duration_s / 60))
    assert hits == [("S01", 30), ("S05", 32), ("S07", 25)]


def test_idea02_material_wait(engine_all):
    waits = defaultdict(float)
    for key in engine_all.keys():
        for stop in match_stops(engine_all.get(key)):
            if any("Гранулу" in n.comment for n in stop.notes):
                waits[key.shift_id] += stop.duration_s / 60
    assert dict(waits) == {"S01": 20, "S03": 25, "S07": 20, "S09": 30}


def test_s04_conflict_evidence(engine_all):
    stop = next(s for s in match_stops(_all(engine_all)["S04"]) if s.record_id == "S04-D2")
    assert stop.duration_s / 60 == 20
    assert "гидронасоса" in stop.messages[0].text
    assert "ожидание материала" in stop.notes[0].comment


def test_idea08_decomposition_s01_vs_s05(engine_all):
    def losses(sid):
        steps = {s.key: s.value_pcs for s in compute_oee(_all(engine_all)[sid]).waterfall}
        return -steps["stop_loss"], -steps["speed_loss"], -steps["reject_loss"]

    a, b = losses("S01"), losses("S05")
    assert a == pytest.approx((200, 160, 72))
    assert b == pytest.approx((248, 134, 48))
    contrib = [x - y for x, y in zip(a, b)]
    assert contrib == pytest.approx([-48, 26, 24])
    assert sum(contrib) == pytest.approx(2)


def test_idea12_changeover(engine_all):
    mins = {}
    for key in engine_all.keys():
        for stop in match_stops(engine_all.get(key)):
            if any("форму" in n.comment for n in stop.notes):
                mins[key.shift_id] = stop.duration_s / 60
    assert mins == {"S02": 18, "S06": 15, "S08": 8}
