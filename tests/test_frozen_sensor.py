"""Frozen sensor: the driver keeps re-sending its last frame. The frame stamp
stops advancing and the detections stop changing; after stale_after the
gateway treats the data as stale and stops and locks. Simulation only."""
from mowersafe.config import SENSOR_A, P
from mowersafe.experiments.suites import cfg_for
from mowersafe.sim import run_trial


def test_frozen_sensor_with_nobody_around_stops():
    for seed in range(4):
        r = run_trial(cfg_for("pcbf", scenario="none", n_people=0, early_stop=False, sensor_a=SENSOR_A.with_(freeze_at=2.0)), seed)
        assert r.stopped and r.stop_reason == "STOP_SENSOR_MISSING_OR_STALE"
        assert 2.0 < r.t_stop <= 2.0 + P("latency_true") + P("stale_after") + 0.15


def test_frozen_sensor_while_a_child_runs_at_the_mower_stops_without_harm():
    for c in ("pcbf", "pcbf_tight_soft"):
        for seed in range(4):
            r = run_trial(cfg_for(c, scenario="runs_at", sensor_a=SENSOR_A.with_(freeze_at=1.0)), seed)
            assert r.stopped and not r.harm, (c, seed, r.stop_reason)


def test_a_child_standing_still_is_not_mistaken_for_a_frozen_sensor():
    for seed in range(4):
        r = run_trial(cfg_for("pcbf", scenario="stands_still"), seed)
        assert r.stop_reason != "STOP_SENSOR_MISSING_OR_STALE"
