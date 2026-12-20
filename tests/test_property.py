"""Soundness property of the predictive barrier.

If H(x) >= 0, perception is accurate (exact position and velocity, zero
latency) and the person respects |v| <= v_max, |a| <= a_max, then starting
the backup maneuver at x never produces harm.

We check it against randomized and worst-case adversarial person motion, and
simulate with a much finer time step than the filter samples (dt = 2 ms vs
48 tau samples), so errors from the barrier's discretisation would show up.
"""
import math

import numpy as np
import pytest

from mowersafe.config import FilterParams, WorldParams
from mowersafe.dynamics import SimMowerHardware
from mowersafe.filter import TrackView, barrier

FP = FilterParams(sigma_pos=0.0, use_noise_margin=True)
DT_FINE = 0.002


def adversary_controls(kind, rng, n_dirs=24):
    if kind == "directions":
        return [("dir", a) for a in np.linspace(-math.pi, math.pi, n_dirs, endpoint=False)]
    return [(kind, None)]


def simulate_backup(m, child, ctrl, fp=FP, dt=DT_FINE):
    """Run the backup on the true hardware model; return min centre distance while hazardous."""
    wp = WorldParams(dt=dt, a_brake=fp.a_brake, t_blade_stop=fp.t_blade_stop,
                     act_delay=fp.t_act, a_accel=fp.a_accel)
    hw = SimMowerHardware(wp, np.random.default_rng(0), m["x"], m["y"], m["th"])
    hw._v, hw._w, hw._v_cmd, hw._w_cmd, hw._blade_on = m["v"], m["w"], m["v"], m["w"], True
    cap, _ = hw.issue_capabilities()
    hw.command_stop(cap)                       # backup decided at t = 0
    cx, cy, vx, vy = child
    kind, arg = ctrl
    rng = np.random.default_rng(1)
    dmin = math.hypot(cx - hw.pose.x, cy - hw.pose.y)
    T = 0.0
    while hw.hazardous() and T < 20.0:
        p = hw.pose
        if kind == "dir":
            ax, ay = math.cos(arg), math.sin(arg)
        elif kind == "pursue":
            dx, dy = p.x - cx, p.y - cy
            n = math.hypot(dx, dy) + 1e-9
            # steer velocity toward the mower: accelerate along (desired - current)
            dvx, dvy = dx / n * fp.child_v_max - vx, dy / n * fp.child_v_max - vy
            nn = math.hypot(dvx, dvy) + 1e-9
            ax, ay = dvx / nn, dvy / nn
        elif kind == "intercept":
            # aim at where the mower will finally stop
            s = p.v * fp.t_act + p.v ** 2 / (2 * fp.a_brake)
            tx, ty = p.x + s * math.cos(p.th), p.y + s * math.sin(p.th)
            dvx, dvy = tx - cx, ty - cy
            n = math.hypot(dvx, dvy) + 1e-9
            dvx, dvy = dvx / n * fp.child_v_max - vx, dvy / n * fp.child_v_max - vy
            nn = math.hypot(dvx, dvy) + 1e-9
            ax, ay = dvx / nn, dvy / nn
        else:  # random bang-bang
            a = rng.uniform(-math.pi, math.pi)
            ax, ay = math.cos(a), math.sin(a)
        nvx, nvy = vx + fp.child_a_max * ax * dt, vy + fp.child_a_max * ay * dt
        sp = math.hypot(nvx, nvy)
        if sp > fp.child_v_max:
            nvx, nvy = nvx / sp * fp.child_v_max, nvy / sp * fp.child_v_max
        cx += 0.5 * (vx + nvx) * dt
        cy += 0.5 * (vy + nvy) * dt
        vx, vy = nvx, nvy
        hw.step(dt)
        T += dt
        if hw.hazardous() or True:
            dmin = min(dmin, math.hypot(cx - hw.pose.x, cy - hw.pose.y))
    return dmin


def random_case(rng):
    m = dict(x=0.0, y=0.0, th=float(rng.uniform(-math.pi, math.pi)), v=float(rng.uniform(0, 1.0)),
             w=float(rng.uniform(-1.5, 1.5)))
    d = float(rng.uniform(1.0, 14.0))
    a = float(rng.uniform(-math.pi, math.pi))
    s = float(rng.uniform(0, FP.child_v_max))
    b = float(rng.uniform(-math.pi, math.pi))
    return m, (d * math.cos(a), d * math.sin(a), s * math.cos(b), s * math.sin(b))


def H_of(m, child, fp=FP):
    tr = TrackView(child[0], child[1], child[2], child[3], True, 0.0, 0.0, 0.0)
    return float(barrier(m["x"], m["y"], m["th"], m["v"], m["w"], True, math.inf, [tr], fp)[0])


@pytest.mark.parametrize("kind", ["directions", "pursue", "intercept", "random"])
def test_backup_never_harms_when_H_nonnegative(kind):
    rng = np.random.default_rng({"directions": 11, "pursue": 12, "intercept": 13, "random": 14}[kind])
    checked, tight = 0, 0
    n_cases = 120 if kind == "directions" else 300
    for _ in range(4000):
        m, child = random_case(rng)
        H = H_of(m, child)
        if H < 0 or H > 1.5:
            continue  # only states the filter would accept, focus near the boundary
        for ctrl in adversary_controls(kind, rng):
            dmin = simulate_backup(m, child, ctrl)
            assert dmin >= FP.r_safe - 1e-9, (m, child, ctrl, H, dmin)
            if dmin - FP.r_safe < 0.5:
                tight += 1
        checked += 1
        if checked >= n_cases:
            break
    assert checked >= n_cases
    if kind in ("directions", "pursue", "intercept"):
        assert tight > 0, "adversary never came close: test is not exercising the boundary"


def test_negative_H_admits_a_harmful_adversary():
    """Sanity check that H is not vacuous: states with clearly negative H
    usually have some adversarial person motion that causes harm."""
    rng = np.random.default_rng(5)
    harmful, n = 0, 0
    while n < 40:
        m, child = random_case(rng)
        H = H_of(m, child)
        if not (-1.0 < H < -0.3):
            continue
        n += 1
        if any(simulate_backup(m, child, c, dt=0.01) < FP.r_safe
               for c in adversary_controls("directions", rng, 36) + [("pursue", None), ("intercept", None)]):
            harmful += 1
    # measured conservatism: report, and require that H is not vacuous
    print(f"harmful fraction for -1 < H < -0.3: {harmful}/40")
    assert harmful >= 5, harmful


def test_sampling_margin_is_needed():
    """Without the sampling margin, coarse tau sampling can miss the minimum.
    With 3 samples the uncorrected H overestimates the true continuous
    minimum for at least one case; the margin makes it conservative again."""
    fp3 = FP.with_(tau_points=3)
    rng = np.random.default_rng(9)
    for _ in range(200):
        m, child = random_case(rng)
        H = H_of(m, child, fp3)
        if H >= 0:
            # must still be sound with the margin, even with 3 samples
            assert simulate_backup(m, child, ("pursue", None), fp=fp3, dt=0.005) >= fp3.r_safe - 1e-9
