import math

import numpy as np
import pytest

from mowersafe.config import FilterParams, WorldParams
from mowersafe.dynamics import SimMowerHardware
from mowersafe.filter import (BIG, MowerView, PredictiveCBF, TrackView, backup_positions, barrier,
                              hazard_horizon)

FP = FilterParams()


def tv(x, y, vx=0.0, vy=0.0, valid=True, age=0.0, sigma=0.05):
    return TrackView(x, y, vx, vy, valid, age, sigma, 0.05)


def H(x=0.0, y=0.0, th=0.0, v=0.5, w=0.0, tracks=(), blade=True, tcut=math.inf, fp=FP):
    return float(barrier(x, y, th, v, w, blade, tcut, list(tracks), fp)[0])


def test_no_people_is_safe():
    assert H(tracks=[]) == BIG


def test_far_person_positive_near_person_negative():
    assert H(tracks=[tv(30, 0)]) > 0
    assert H(tracks=[tv(1.0, 0)]) < 0


def test_monotone_in_distance():
    vals = [H(tracks=[tv(d, 3.0)]) for d in np.linspace(0, 20, 21)]
    assert all(b >= a - 1e-9 for a, b in zip(vals, vals[1:]))


def test_older_reading_is_more_conservative():
    assert H(tracks=[tv(8, 0, age=0.5)]) < H(tracks=[tv(8, 0, age=0.0)])


def test_unknown_velocity_is_more_conservative_than_moving_away():
    away = H(tracks=[tv(7, 0, vx=3.0)])
    unknown = H(tracks=[tv(7, 0, valid=False)])
    assert unknown < away


def test_noise_margin_reduces_H():
    a = H(tracks=[tv(8, 0, sigma=0.05)])
    b = H(tracks=[tv(8, 0, sigma=0.20)])
    assert b == pytest.approx(a - FP.noise_k_sigma * 0.15, abs=1e-9)


def test_stopped_mower_with_blade_stopped_is_not_hazardous():
    assert H(v=0.0, blade=False, tcut=10.0, tracks=[tv(0.5, 0)]) == BIG


def test_hazard_horizon_blade_dominates_at_low_speed():
    T = float(hazard_horizon(0.2, True, math.inf, FP))
    assert T == pytest.approx(FP.t_act + FP.t_blade_stop)
    T = float(hazard_horizon(1.0, False, 0.2, FP))
    assert T == pytest.approx(max(FP.t_act + 1.0 / FP.a_brake, FP.t_blade_stop - 0.2))


def test_backup_positions_match_hardware_braking():
    """Analytic backup path in the barrier equals the simulated hardware."""
    v, w, th = 0.8, 0.6, 0.3
    T = np.array([2.0])
    tau, px, py = backup_positions(np.array([0.0]), np.array([0.0]), np.array([th]),
                                   np.array([v]), np.array([w]), T, FP)
    wp = WorldParams(dt=0.001, a_brake=FP.a_brake, act_delay=FP.t_act)
    hw = SimMowerHardware(wp, np.random.default_rng(0), 0, 0, th)
    hw._v = hw._v_cmd = v
    hw._w = hw._w_cmd = w
    cap, _ = hw.issue_capabilities()
    hw.command_stop(cap)
    for _ in range(2000):
        hw.step(0.001)
    assert hw.pose.x == pytest.approx(px[0, -1], abs=0.01)
    assert hw.pose.y == pytest.approx(py[0, -1], abs=0.01)


def test_filter_prefers_nominal_when_safe_and_backs_up_when_not():
    f = PredictiveCBF(FP)
    m = MowerView(0, 0, 0, 0.5, 0, True, math.inf)
    d = f.decide(m, 0.5, 0.0, [])
    assert d.action == "NOMINAL" and d.v == 0.5
    d = f.decide(m, 0.5, 0.0, [tv(1.5, 0)])
    assert d.action == "BACKUP" and d.reason == "STOP_NO_SAFE_OPTION"


def test_filter_modifies_rather_than_stops_when_possible():
    """There are states where nominal is unsafe but a slower or turning
    command is safe; the filter then returns that command, not a stop.
    (They are rare: blade spin-down dominates the hazard time.)"""
    f = PredictiveCBF(FP)
    rng = np.random.default_rng(0)
    n_mod = 0
    for _ in range(5000):
        m = MowerView(0, 0, 0, float(rng.uniform(0, 1)), 0, True, math.inf)
        tr = tv(float(rng.uniform(-10, 10)), float(rng.uniform(-10, 10)),
                float(rng.uniform(-4, 4)), float(rng.uniform(-4, 4)), age=0.15)
        d = f.decide(m, 1.0, 0.0, [tr])
        if d.action == "MODIFIED":
            n_mod += 1
            assert d.v < 1.0 or d.w != 0.0
    assert n_mod > 10


def test_selected_command_satisfies_cbf_condition():
    f = PredictiveCBF(FP)
    rng = np.random.default_rng(3)
    for _ in range(200):
        m = MowerView(0, 0, float(rng.uniform(-3, 3)), float(rng.uniform(0, 1)), 0.0, True, math.inf)
        tr = tv(float(rng.uniform(-12, 12)), float(rng.uniform(-12, 12)),
                float(rng.uniform(-3, 3)), float(rng.uniform(-3, 3)))
        d = f.decide(m, 0.6, 0.0, [tr])
        if d.action != "BACKUP":
            from mowersafe.filter import predict_step
            xn, yn, thn, vn, wn = predict_step(m, np.array([d.v]), np.array([d.w]), FP)
            Hn = float(barrier(xn, yn, thn, vn, wn, True, math.inf, [tr], FP, extra_age=FP.dt)[0])
            assert Hn >= 0 and Hn >= (1 - FP.gamma) * d.H - 1e-9


def test_filter_params_are_frozen():
    with pytest.raises(Exception):
        FP.child_v_max = 10.0
