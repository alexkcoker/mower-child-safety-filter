"""Tests for the work on unneeded stops (combined reach set, aged decay
reference, exit rule fix, stop attribution and ground-truth stop labels)."""
import math
from dataclasses import replace

import numpy as np
import pytest

from mowersafe.config import SENSOR_A, FilterParams
from mowersafe.danger import label, person_margin
from mowersafe.experiments.suites import cfg_for
from mowersafe.filter import PredictiveCBF, MowerView, TrackView, barrier
from mowersafe.reach import inner_min_distance, lower_distance
from mowersafe.sim import run_trial

from .test_property import adversary_controls, random_case, simulate_backup

FP_C = FilterParams(sigma_pos=0.0, reach_model="combined", reach_dt=0.005, tau_points=96)


def test_combined_bound_never_exceeds_a_concrete_trajectory():
    """Soundness of the reach bound itself: the lower bound on the distance to
    the reachable set is never larger than the distance achieved by explicit
    trajectories that obey |v| <= v_max and |a| <= a_max."""
    rng = np.random.default_rng(3)
    A, V = 3.0, 4.5
    for _ in range(300):
        p0 = rng.uniform(-8, 8, 2)
        sp, b = rng.uniform(0, V), rng.uniform(-math.pi, math.pi)
        v0 = np.array([sp * math.cos(b), sp * math.sin(b)])
        s = np.linspace(0, rng.uniform(0.3, 3.0), 50)
        qx, qy = 0.4 * s * math.cos(b), 0.4 * s * math.sin(b)
        lo = lower_distance(qx, qy, s, p0, v0, 0.0, A, V, n_dirs=96, ds=0.01)
        assert np.min(lo) <= inner_min_distance(qx, qy, s, p0, v0, A, V, n_dirs=256) + 1e-9


def _H(fp, tr, v=0.5):
    return float(barrier(0.0, 0.0, 0.0, v, 0.0, True, math.inf, [tr], fp)[0])


def test_sideways_child_is_not_treated_as_running_at_the_mower():
    """A child 7 m to the side running parallel at 3 m/s must turn first;
    the combined bound sees that, the two separate balls do not."""
    tr = TrackView(4.0, -7.0, -3.0, 0.0, True, 0.15, 0.05, 0.11)
    fp = FilterParams()
    assert _H(fp.with_(reach_model="combined"), tr) > _H(fp, tr) + 0.2
    # with an unknown velocity it falls back to the speed ball: no gain
    tr0 = replace(tr, vel_valid=False)
    assert abs(_H(fp.with_(reach_model="combined"), tr0) - _H(fp, tr0)) < 0.1


@pytest.mark.parametrize("kind", ["directions", "pursue", "intercept", "random"])
def test_combined_backup_never_harms_when_H_nonnegative(kind):
    """Same soundness property as tests/test_property.py, for the combined model."""
    rng = np.random.default_rng({"directions": 21, "pursue": 22, "intercept": 23, "random": 24}[kind])
    checked, tight = 0, 0
    n_cases = 80 if kind == "directions" else 200
    for _ in range(6000):
        m, child = random_case(rng)
        tr = TrackView(child[0], child[1], child[2], child[3], True, 0.0, 0.0, 0.0)
        H = float(barrier(m["x"], m["y"], m["th"], m["v"], m["w"], True, math.inf, [tr], FP_C)[0])
        if H < 0 or H > 1.0:
            continue
        for ctrl in adversary_controls(kind, rng):
            dmin = simulate_backup(m, child, ctrl, fp=FP_C)
            assert dmin >= FP_C.r_safe - 1e-9, (m, child, ctrl, H, dmin)
            tight += dmin - FP_C.r_safe < 0.5
        checked += 1
        if checked >= n_cases:
            break
    assert checked >= n_cases
    if kind in ("directions", "pursue", "intercept"):
        assert tight > 0


def test_aged_decay_lets_a_standing_child_stay_at_a_safe_distance():
    """Regression: with the original decay reference, a child standing still
    where 0 < H < (v_max dt)/gamma forced a stop, because the reach set grown
    by one tick always looks like a 'decay' even when nothing changes."""
    fp = FilterParams()
    m = MowerView(0.0, 0.0, math.pi, 0.0, 0.0, True, math.inf)      # facing away, standing
    tr = TrackView(9.5, 0.0, 0.0, 0.0, False, 0.15, 0.05, 0.0)
    H = PredictiveCBF(fp).H_now(m, [tr])
    assert 0 < H < fp.child_v_max * fp.dt / fp.gamma
    old = PredictiveCBF(fp)
    new = PredictiveCBF(fp.with_(decay_ref="aged"))
    assert old.decide(m, 0.0, 0.0, [tr]).action == "BACKUP"
    assert old.attribute(m, 0.0, 0.0, [tr])["primary"] == "decay condition"
    assert new.decide(m, 0.0, 0.0, [tr]).action != "BACKUP"


def test_regression_exit_rule_keeps_a_track_that_is_still_being_seen():
    """The exit rule measured 'unseen' from the reading timestamp, which is
    already latency_assumed old, so a child seen every reading near the edge
    and moving outward had its track deleted and re-created without a
    velocity. With the fix, a 9 m pass at 3 m/s causes no stop."""
    for seed in range(200_001, 200_006):
        cfg = cfg_for("pcbf_tight", scenario="passes", pass_offset=(9.0, 9.0), child_speed=(3.0, 3.0))
        fr = []
        run_trial(cfg, seed, frames=fr)
        ages = [len(f["tracks"]) for f in fr]
        assert not run_trial(cfg, seed).stopped
        assert max(ages) <= 1


@pytest.mark.parametrize("case", ["dropout", "total"])
def test_missing_or_stale_data_still_stops_with_new_filter(case):
    kw = {"dropout": dict(dropout=(0.5, 1.0, 2.0)),
          "total": dict(dropout=(0.5, 0.5, 1000.0))}[case]
    for seed in range(5):
        r = run_trial(cfg_for("pcbf_tight", scenario="none", n_people=0, **kw), 10 + seed)
        assert r.stopped and r.stop_reason == "STOP_SENSOR_MISSING_OR_STALE", r.stop_reason


def test_exit_rule_drops_only_tracks_seen_leaving_the_covered_area():
    """A track lost in the middle of the covered area (a miss) keeps coasting;
    one last seen at the edge moving outward is dropped; nothing is dropped
    while sensor data is stale."""
    from mowersafe.perception import Track
    from mowersafe.rig import Rig
    rig = Rig()
    rig.start()
    gw = rig.gw
    gw.sensor_geom = {"A": (10.0, 360.0)}
    pose = rig.hw.pose
    now = rig.t
    mid = Track(0, x=5.0, y=0.0, vx=3.0, vy=0.0, vel_valid=True, last_t=now - 0.6)
    edge = Track(1, x=9.6, y=0.0, vx=3.0, vy=0.0, vel_valid=True, last_t=now - 0.6)
    inward = Track(2, x=0.0, y=9.6, vx=0.0, vy=-3.0, vel_valid=True, last_t=now - 0.6)
    for tr in (mid, edge, inward):
        tr.seen_pose, tr.last_rx = pose, now - 0.45
    gw.tracker.tracks = [mid, edge, inward]
    gw._drop_exited(now)
    assert [t.id for t in gw.tracker.tracks] == [0, 2]
    gw.tracker.tracks = [mid, edge, inward]
    gw.last_rx["A"] = now - 1.0                     # stale: keep everything
    gw._drop_exited(now)
    assert [t.id for t in gw.tracker.tracks] == [0, 1, 2]


def test_regression_exit_rule_is_off_with_a_narrow_field_of_view():
    """Found in the held-out Phase 4 data: with a 180-degree camera the exit
    rule dropped children who had left the view sideways (more harm in the
    dart case). With a narrow view, leaving coverage does not mean leaving
    range, so nothing is dropped; with 360 degrees only the far edge counts."""
    from mowersafe.perception import Track
    from mowersafe.rig import Rig
    rig = Rig()
    rig.start()
    gw = rig.gw
    pose = rig.hw.pose
    now = rig.t

    def tracks():
        side = Track(0, x=pose.x - 0.1, y=pose.y + 9.6, vx=0.0, vy=3.0, vel_valid=True, last_t=now - 0.6)
        far = Track(1, x=pose.x + 9.6, y=pose.y, vx=3.0, vy=0.0, vel_valid=True, last_t=now - 0.6)
        near = Track(2, x=pose.x + 3.0, y=pose.y, vx=3.0, vy=0.0, vel_valid=True, last_t=now - 0.6)
        for tr in (side, far, near):
            tr.seen_pose, tr.last_rx = pose, now - 0.45
        return [side, far, near]

    gw.sensor_geom = {"A": (10.0, 180.0)}
    gw.tracker.tracks = tracks()
    gw._drop_exited(now)
    assert [t.id for t in gw.tracker.tracks] == [0, 1, 2]
    gw.sensor_geom = {"A": (10.0, 360.0)}
    gw.tracker.tracks = tracks()
    gw._drop_exited(now)
    assert [t.id for t in gw.tracker.tracks] == [2]


def test_truth_label_brackets_danger():
    fp = FilterParams()
    m = dict(x=0.0, y=0.0, th=0.0, v=0.5, w=0.0, blade_on=True, t_since_cut=math.inf)
    assert label(m, [(20.0, 0.0, 0.0, 0.0)], fp, 0.05)[0] == "unneeded"
    assert label(m, [(1.5, 0.0, 0.0, 0.0)], fp, 0.05)[0] == "needed"
    # a child running at the mower from 5 m is in danger; from 15 m not yet
    assert label(m, [(5.0, 0.0, -4.0, 0.0)], fp, 0.05)[0] == "needed"
    assert label(m, [(15.0, 0.0, -4.0, 0.0)], fp, 0.05)[0] == "unneeded"
    o, i = person_margin(m, (6.0, 3.0, 0.0, 2.0), fp, 0.05)
    assert o <= i + 1e-9


def test_hindsight_counterfactual_reproduces_the_stop():
    """The counterfactual run must be identical to the real one up to the stop."""
    from mowersafe.experiments.runner import hindsight
    cfg = cfg_for("pcbf_tight", scenario="passes", pass_offset=(5.0, 5.0), child_speed=(3.0, 3.0),
                  hindsight=True)
    n = 0
    for seed in range(400_000, 400_010):
        r = run_trial(cfg, seed)
        if r.stop_reason == "STOP_NO_SAFE_OPTION":
            hindsight(cfg, seed, r)
            assert r.stop_hindsight in ("needed_now", "needed_later", "unneeded")
            n += 1
    assert n > 0
