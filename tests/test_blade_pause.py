"""Blade pause mode (variants *_soft): when no blade-on command is safe the
gateway cuts the blade and keeps driving if the filter allows it, otherwise
brakes, and locks only when a person is within lock_dist or for the usual
faults. Simulation only."""
import math

import pytest

from mowersafe.config import GatewayParams, P
from mowersafe.experiments.suites import _blade, cfg_for
from mowersafe.sim import run_trial

PASS7 = dict(scenario="passes", pass_offset=(7, 7), child_speed=(3.0, 3.0), **_blade(1.5))


def test_child_passing_7m_pauses_the_blade_without_locking():
    for seed in range(1000, 1004):
        base = run_trial(cfg_for("pcbf_tight", **PASS7), seed)
        soft = run_trial(cfg_for("pcbf_tight_soft", **PASS7), seed)
        assert base.stopped                      # the filter alone stops and locks here
        assert not soft.stopped, soft.stop_reason
        assert soft.n_cuts >= 1 and soft.n_restarts >= 1
        assert not soft.harm
        assert soft.area_m2 > base.area_m2


@pytest.mark.parametrize("c", ["pcbf_soft", "pcbf_tight_soft"])
def test_first_pause_is_at_the_same_tick_as_the_stop_it_replaces(c):
    """Until the first intervention both runs are identical, and the pause
    issues the same blade cut and brake as the stop (drive 0 + blade off)."""
    base_c = c.replace("_soft", "")
    for seed in range(1000, 1004):
        base = run_trial(cfg_for(base_c, scenario="runs_at", **_blade(1.5)), seed)
        soft = run_trial(cfg_for(c, scenario="runs_at", **_blade(1.5)), seed)
        assert base.stop_reason == "STOP_NO_SAFE_OPTION"
        assert math.isclose(soft.t_cut, base.t_stop)


def test_child_running_at_the_mower_still_locks_when_close():
    for seed in range(1000, 1006):
        r = run_trial(cfg_for("pcbf_tight_soft", scenario="runs_at", **_blade(1.5)), seed)
        assert not r.harm
        assert r.stopped and r.stop_reason == "STOP_PERSON_CLOSE", r.stop_reason


@pytest.mark.parametrize("case", ["dropout", "total"])
def test_missing_or_stale_data_still_stops_and_locks_in_pause_mode(case):
    kw = {"dropout": dict(dropout=(0.5, 1.0, 2.0)),
          "total": dict(dropout=(0.5, 0.5, 1000.0))}[case]
    for seed in range(5):
        r = run_trial(cfg_for("pcbf_tight_soft", scenario="none", n_people=0, **kw), 10 + seed)
        assert r.stopped and r.stop_reason == "STOP_SENSOR_MISSING_OR_STALE", r.stop_reason


@pytest.mark.parametrize("hold", [0.5, 2.0])
def test_blade_restarts_only_after_spin_down_and_the_hold_time(hold):
    gp = GatewayParams(restart_hold_s=hold)
    n = 0
    for seed in range(1000, 1004):
        r = run_trial(cfg_for("pcbf_tight_soft", gp=gp, **PASS7), seed)
        if r.n_restarts:
            n += 1
            assert r.t_restart - r.t_cut >= P("t_blade_stop") + hold - 1e-6
    assert n > 0


def test_pause_mode_is_off_by_default():
    assert not cfg_for("pcbf_tight").soft_cut and not cfg_for("pcbf").soft_cut
    assert cfg_for("pcbf_tight_soft").soft_cut
