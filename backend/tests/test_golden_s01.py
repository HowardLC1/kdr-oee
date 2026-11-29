"""Golden numbers for the control shift S01 (case statement, pages 2–4)."""
from __future__ import annotations

import pytest

from app.domain.cycles import analyze_cycles
from app.domain.matcher import MatchStatus, match_stops
from app.domain.oee import compute_oee
from app.domain.records import MachineState
from app.engine.engine import EventEngine
from app.engine.ordering import dataset_to_events

from .conftest import at


@pytest.fixture(scope="module")
def s01(aggs):
    return aggs("TPA-01", "S01")


@pytest.fixture(scope="module")
def res(s01):
    return compute_oee(s01)


def test_times(res):
    assert res.is_final
    assert res.times.planned_min == 450
    assert res.times.break_min == 30
    assert res.times.run_min == 400
    assert res.times.stop_min == 50
    assert res.times.no_signal_min == 0


def test_components(res):
    assert res.ratios.availability == pytest.approx(400 / 450)
    assert res.ratios.performance == pytest.approx(0.90)
    assert res.ratios.quality == pytest.approx(0.95)
    assert res.ratios.oee == pytest.approx(0.76)


def test_raw_values_with_units(res):
    assert res.norms.ideal_cycle_s == 30
    assert res.norms.active_cavities == 2
    assert res.norms.ideal_s_per_item == 15
    assert res.norms.ideal_rate_per_min == 4
    assert res.norms.ideal_time_s == 21_600
    assert res.norms.run_s == 24_000


def test_plan_fact(res):
    assert res.output.produced_pcs == 1440
    assert res.output.rejected_pcs == 72
    assert res.output.good_pcs == 1368
    assert res.output.cycles_produced_pcs == 1440
    assert res.plan.target_good_pcs == 1500
    assert res.plan.underrun_pcs == 132
    assert res.plan.completion == pytest.approx(0.912)
    assert res.plan.oee_required == pytest.approx(1500 / 1800)


def test_waterfall(res):
    steps = {s.key: s.value_pcs for s in res.waterfall}
    assert steps == pytest.approx({
        "theoretical_max": 1800, "stop_loss": -200, "after_stops": 1600,
        "speed_loss": -160, "produced": 1440, "reject_loss": -72, "good": 1368,
    })


def test_coverage_complete(res):
    assert res.coverage.ratio == 1
    assert not res.coverage.preliminary


def test_stops_matched(s01):
    stops = match_stops(s01)
    assert [(s.record_id, s.duration_s / 60) for s in stops] == [("S01-D0", 30), ("S01-D2", 20)]
    d0, d2 = stops
    assert d0.status == MatchStatus.MATCHED
    assert [m.record_id for m in d0.messages] == ["S01-A0"]
    assert [n.record_id for n in d0.notes] == ["S01-N0"]
    assert "давления" in d0.messages[0].text and "течь" in d0.notes[0].comment
    assert [m.record_id for m in d2.messages] == ["S01-A2"]
    assert [n.record_id for n in d2.notes] == ["S01-N2"]


def test_slow_cycle_series(s01):
    stats = analyze_cycles(s01.cycles, 30, 2)
    assert (stats.total, stats.slow, stats.extra_s, stats.lost_items) == (720, 240, 2400, 160)
    assert [(s.first_cycle_no, s.last_cycle_no) for s in stats.series] == [
        (88, 147), (265, 324), (439, 498), (619, 678)
    ]
    first = stats.series[0]
    assert (first.start, first.end) == (at(1, 8, 43, 30), at(1, 9, 23, 30))
    assert first.duration_s == 2400 and first.extra_s == 600


def test_live_replay_same_engine(dataset):
    """Streaming the same events up to 14:00 gives the idea-01 snapshot (1080 pcs, STOP)."""
    events = [e for e in dataset_to_events(dataset.filter_keys([_key()])) if e.ts <= at(1, 14, 0)]
    engine = EventEngine()
    engine.apply_all(events)
    agg = engine.get(_key())
    snap = compute_oee(agg, at(1, 14, 0))
    assert not snap.is_final
    assert snap.output.produced_pcs == 1080
    assert snap.output.source == "cycles"
    assert snap.times.run_min == 300
    assert agg.current_interval.state == MachineState.STOP
    assert snap.ratios.oee is None  # OTK result arrives only at shift close


def _key():
    from app.domain.records import ShiftKey

    return ShiftKey("TPA-01", "S01")
