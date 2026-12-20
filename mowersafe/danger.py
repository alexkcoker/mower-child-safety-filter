"""Ground-truth label for a stop: was a person actually in danger?

Definition (analysis only; uses true positions and velocities the filter
never sees): a person is in danger if, from their current position and
velocity and within the ASSUMED limits (|v| <= child_v_max and
|a| <= child_a_max, both at once, any path, not only straight lines), they
could come within R_safe of the mower centre before the mower is harmless
(blade stopped and wheels stopped) on the backup maneuver.

The control loop can act only once per tick, so a stop at time t is
"needed" when waiting one more tick could put someone in danger: the backup
is evaluated with the actuation delay plus one tick. The strict version
(stop starting now) is also returned.

The reachable set is bracketed:
  outer  = lower bound on the distance (support functions, mowersafe/reach.py)
  inner  = closest approach of concrete trajectories that obey both limits
Label: needed if inner < R_safe; unneeded if outer >= R_safe; else uncertain.
"""
from __future__ import annotations

import math

import numpy as np

from .config import FilterParams, WorldParams
from .filter import backup_positions, hazard_horizon
from .reach import inner_min_distance, lower_distance

K_TRUTH = 160


def _backup_track(mower, fp: FilterParams, extra_delay: float):
    """Mower positions on the backup that starts after t_act + extra_delay."""
    f = fp.with_(t_act=fp.t_act + extra_delay, tau_points=K_TRUTH)
    T = np.atleast_1d(hazard_horizon(mower["v"], mower["blade_on"], mower["t_since_cut"], f)).astype(float)
    tau, px, py = backup_positions(np.array([mower["x"]]), np.array([mower["y"]]),
                                   np.array([mower["th"]]), np.array([mower["v"]]),
                                   np.array([mower["w"]]), T, f)
    return tau[0], px[0], py[0], float(T[0])


def person_margin(mower, person, fp: FilterParams, extra_delay: float):
    """(outer, inner) distance minus R_safe for one person; both inf if harmless."""
    tau, px, py, T = _backup_track(mower, fp, extra_delay)
    if T <= 1e-9:
        return math.inf, math.inf
    p0 = np.array([person[0], person[1]])
    v0 = np.array([person[2], person[3]])
    V, A = fp.child_v_max, fp.child_a_max
    sp = float(np.hypot(*v0))
    if sp > V:                       # outside the assumed limits: clip for the label
        v0 = v0 / sp * V
    lo = lower_distance(px, py, tau, p0, v0, 0.0, A, V, n_dirs=256, ds=0.005)
    L = mower["v"] + V
    dtau = T / (K_TRUTH - 1)
    outer = float(np.min(lo)) - 0.5 * L * dtau - fp.r_safe
    inner = inner_min_distance(px, py, tau, p0, v0, A, V, n_dirs=256) - fp.r_safe
    return outer, inner


def label(mower, people, fp: FilterParams, extra_delay: float):
    """'needed' | 'unneeded' | 'uncertain' for the people listed (x, y, vx, vy)."""
    if not people:
        return "unneeded", math.inf, math.inf
    outs, ins = [], []
    for p in people:
        o, i = person_margin(mower, p, fp, extra_delay)
        outs.append(o)
        ins.append(i)
    o, i = min(outs), min(ins)
    if i < 0:
        return "needed", o, i
    if o >= 0:
        return "unneeded", o, i
    return "uncertain", o, i


def truth_fp(fp: FilterParams, wp: WorldParams) -> FilterParams:
    """Assumed person limits, true mower stopping behaviour (default world:
    the same as the filter's)."""
    return fp.with_(t_blade_stop=wp.t_blade_stop, a_brake=wp.a_brake * wp.brake_factor)


def danger_distance(blade_s: float, v_mower: float, person_v, direction: str,
                    fp: FilterParams = FilterParams(), lo=0.0, hi=30.0, extra_delay=0.0):
    """Largest start distance at which a person is in danger (bisection on the
    inner bound, then checked against the outer bound). The person is placed
    ahead of the mower; direction: 'toward' (running at the mower), 'sideways'
    (perpendicular), 'away', or 'still'."""
    f = fp.with_(t_blade_stop=blade_s)
    m = dict(x=0.0, y=0.0, th=0.0, v=v_mower, w=0.0, blade_on=True, t_since_cut=math.inf)

    def person(d):
        if direction == "toward":
            return (d, 0.0, -person_v, 0.0)
        if direction == "away":
            return (d, 0.0, person_v, 0.0)
        if direction == "sideways":
            return (d, 0.0, 0.0, person_v)
        return (d, 0.0, 0.0, 0.0)

    def res(d, which):
        o, i = person_margin(m, person(d), f, extra_delay)
        return (i if which == "inner" else o) < 0

    out = {}
    for which in ("inner", "outer"):
        a, b = lo, hi
        for _ in range(40):
            c = 0.5 * (a + b)
            if res(c, which):
                a = c
            else:
                b = c
        out[which] = a
    return out


def _person_state(d, person_v, direction):
    if direction == "toward":
        return (d, 0.0, -person_v, 0.0)
    if direction == "away":
        return (d, 0.0, person_v, 0.0)
    if direction == "sideways":
        return (d, 0.0, 0.0, person_v)
    return (d, 0.0, 0.0, 0.0)


def filter_trigger_distance(fp: FilterParams, v_mower: float, person_v: float, direction: str,
                            sigma_v: float, lo=0.0, hi=30.0):
    """Largest distance at which the filter's H is negative for a freshly
    updated track (age = assumed latency) with a valid velocity estimate of
    standard deviation sigma_v: the distance at which this filter stops."""
    from .filter import TrackView, barrier
    lat = fp.latency_assumed if fp.use_latency_comp else 0.0

    def H(d):
        x, y, vx, vy = _person_state(d, person_v, direction)
        tr = TrackView(x, y, vx, vy, True, lat, fp.sigma_pos, sigma_v)
        return float(barrier(0.0, 0.0, 0.0, v_mower, 0.0, True, math.inf, [tr], fp)[0])

    a, b = lo, hi
    for _ in range(40):
        c = 0.5 * (a + b)
        if H(c) < 0:
            a = c
        else:
            b = c
    return a


def steady_sigma_v(fp: FilterParams):
    """Velocity noise of the least-squares fit over a full window at 20 Hz."""
    n = int(round(fp.vel_window / fp.dt)) + 1
    t = np.arange(n) * fp.dt
    t = t - t.mean()
    return fp.sigma_pos / math.sqrt(float(t @ t))


def stopping_table(blades=(0.5, 1.0, 1.5), v_mower=0.5):
    """Danger distance (truth) and filter trigger distance for typical people."""
    from .baselines import PCBF_VARIANTS
    cases = (("standing still", 0.0, "still"), ("running at the mower, 4 m/s", 4.0, "toward"),
             ("running sideways, 3 m/s", 3.0, "sideways"), ("running away, 3 m/s", 3.0, "away"))
    rows = []
    for tb in blades:
        f = FilterParams(t_blade_stop=tb)
        T = float(hazard_horizon(v_mower, True, math.inf, f))
        brake = v_mower * f.t_act + v_mower ** 2 / (2 * f.a_brake)
        for name, pv, dirn in cases:
            dd = danger_distance(tb, v_mower, pv, dirn, f)
            r = {"blade_s": tb, "hazard_s": round(T, 3), "mower_stop_m": round(brake, 3), "person": name,
                 "danger_m": round(dd["inner"], 2), "danger_outer_m": round(dd["outer"], 2)}
            for c in ("pcbf", "pcbf_tight"):
                fc = f.with_(**PCBF_VARIANTS[c][0])
                r[f"trigger_{c}_m"] = round(filter_trigger_distance(fc, v_mower, pv, dirn, steady_sigma_v(fc)), 2)
            rows.append(r)
    return rows


def velocity_window_table(windows=(0.3, 0.45, 0.6, 0.8), fp: FilterParams = FilterParams()):
    """Guaranteed velocity-error radius e_v = k*sigma_v + a_max*window/2 of the
    least-squares fit at 20 Hz, for several window lengths."""
    out = []
    for w in windows:
        f = fp.with_(vel_window=w)
        sv = steady_sigma_v(f)
        out.append({"window_s": w, "readings": int(round(w / f.dt)) + 1, "sigma_v": round(sv, 3),
                    "noise_term": round(f.noise_k_sigma * sv, 3), "lag_term": round(f.child_a_max * w / 2, 3),
                    "e_v": round(f.noise_k_sigma * sv + f.child_a_max * w / 2, 3)})
    return out
