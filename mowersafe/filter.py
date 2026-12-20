"""Predictive control barrier function (backup-maneuver CBF) for a mower.

Backup maneuver: after an actuation delay ``t_act``, cut the blade and brake
in a straight line at ``a_brake``. The mower is hazardous until it has stopped
*and* the blade has spun down.

    H(x) = min_{tau in [0, T_haz]}  dist( m(tau), Reach(tau + age) ) - R_safe - margins

m(tau)       mower position on the backup maneuver
Reach(s)     every point a person could be s seconds after the last reading,
             given |v| <= v_max and |a| <= a_max. We use the exact lower bound
             dist(q, Reach) >= max( |q - (p + v s)| - a_max s^2/2 - e_v s ,
                                    |q - p| - v_max s )
age          time since the reading was taken (delivery age + assumed latency;
             the gateway subtracts the assumed latency when timestamping)
margins      noise margin k*sigma, plus a sampling margin L*dtau/2 that
             covers the minimum falling between two tau samples (L bounds the
             rate at which the distance can shrink).

Filter: among candidate commands choose the one closest to nominal with
    H(x_next) >= (1 - gamma) H(x)   and   H(x_next) >= 0,
evaluated with the reach set grown by one tick. If none qualifies: BACKUP
(blade off, brake, lock).

Soundness (tested in tests/test_property.py): if H(x) >= 0, perception is
accurate and people respect the bounds, executing the backup from x never
produces harm.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .config import FilterParams
from . import reach as _reach

BIG = 1e3


@dataclass
class MowerView:
    x: float
    y: float
    th: float
    v: float
    w: float
    blade_on: bool
    t_since_cut: float  # seconds since blade cut-off (inf if never on)


@dataclass
class TrackView:
    x: float
    y: float
    vx: float
    vy: float
    vel_valid: bool
    age: float          # seconds since the reading was taken (as the filter believes)
    sigma: float
    sigma_v: float


@dataclass
class Decision:
    v: float
    w: float
    action: str         # NOMINAL | MODIFIED | BACKUP
    H: float
    reason: str
    n_candidates_ok: int = 0


def hazard_horizon(v, blade_on, t_since_cut, fp: FilterParams):
    """Seconds until the mower is harmless if the backup starts now."""
    v = np.asarray(v, dtype=float)
    t_move = np.where(v > 1e-3, fp.t_act + v / fp.a_brake, 0.0)
    blade_rem = fp.t_act + fp.t_blade_stop if blade_on else max(0.0, fp.t_blade_stop - t_since_cut)
    return np.maximum(t_move, blade_rem)


def backup_positions(x, y, th, v, w, T, fp: FilterParams):
    """Mower positions on the backup maneuver.

    x..w, T: arrays (C,). Returns tau (C,K), px (C,K), py (C,K)."""
    K = fp.tau_points
    s = np.linspace(0.0, 1.0, K)
    tau = T[:, None] * s[None, :]
    ta = fp.t_act
    # phase 1: keep current command for t_act (arc)
    t1 = np.minimum(tau, ta)
    wv = w[:, None]
    small = np.abs(wv) < 1e-6
    wsafe = np.where(small, 1.0, wv)
    th0 = th[:, None]
    arc_x = np.where(small, v[:, None] * t1 * np.cos(th0),
                     v[:, None] / wsafe * (np.sin(th0 + wv * t1) - np.sin(th0)))
    arc_y = np.where(small, v[:, None] * t1 * np.sin(th0),
                     -v[:, None] / wsafe * (np.cos(th0 + wv * t1) - np.cos(th0)))
    # phase 2: brake in a straight line along the heading reached after t_act
    th1 = th0 + wv * ta
    t2 = np.maximum(tau - ta, 0.0)
    t_stop = v[:, None] / fp.a_brake
    t2c = np.minimum(t2, t_stop)
    d2 = v[:, None] * t2c - 0.5 * fp.a_brake * t2c ** 2
    px = x[:, None] + arc_x + d2 * np.cos(th1)
    py = y[:, None] + arc_y + d2 * np.sin(th1)
    return tau, px, py


def reach_distance(px, py, tau, tr: TrackView, fp: FilterParams, extra_age=0.0):
    """Lower bound on the distance from (px,py) to the person's reachable set."""
    age = tr.age + extra_age     # tr.age already includes the assumed sensor latency
    s = tau + age
    dx0, dy0 = px - tr.x, py - tr.y
    margin = fp.noise_k_sigma * tr.sigma if fp.use_noise_margin else 0.0
    if fp.use_accel_bound:
        d = np.hypot(dx0, dy0) - fp.child_v_max * s
        if tr.vel_valid:
            ev = (fp.noise_k_sigma * tr.sigma_v if fp.use_noise_margin else 0.0) \
                + fp.child_a_max * fp.vel_window / 2
            d1 = np.hypot(dx0 - tr.vx * s, dy0 - tr.vy * s) - 0.5 * fp.child_a_max * s ** 2 - ev * s
            d = np.maximum(d, d1)
    else:
        # ablation: constant-velocity person (no acceleration bound)
        if tr.vel_valid:
            d = np.hypot(dx0 - tr.vx * s, dy0 - tr.vy * s)
        else:
            d = np.hypot(dx0, dy0)
    if fp.reach_model == "combined" and fp.use_accel_bound:
        ev = math.inf
        if tr.vel_valid:
            ev = (fp.noise_k_sigma * tr.sigma_v if fp.use_noise_margin else 0.0) \
                + fp.child_a_max * fp.vel_window / 2
        dc = _reach.lower_distance(px, py, s, (tr.x, tr.y), (tr.vx, tr.vy), ev,
                                   fp.child_a_max, fp.child_v_max, fp.reach_dirs, fp.reach_dt)
        d = np.maximum(d, dc)
    return d - margin


def binding_limit(px, py, tau, tr: TrackView, fp: FilterParams, extra_age=0.0):
    """Which limit bounds the reach at the closest backup point: 'speed'
    (the person could run straight at the mower at v_max) or 'accel' (they
    must first change velocity). For an unknown velocity it is always speed."""
    if not tr.vel_valid:
        return "speed"
    age = tr.age + extra_age
    s = tau + age
    ds = np.hypot(px - tr.x, py - tr.y) - fp.child_v_max * s
    da = reach_distance(px, py, tau, tr, fp.with_(reach_model="balls"), extra_age) \
        + (fp.noise_k_sigma * tr.sigma if fp.use_noise_margin else 0.0)
    if fp.reach_model == "combined":
        da = reach_distance(px, py, tau, tr, fp, extra_age) \
            + (fp.noise_k_sigma * tr.sigma if fp.use_noise_margin else 0.0)
    k = np.unravel_index(np.argmin(da), da.shape)
    return "speed" if ds[k] >= da[k] - 1e-6 else "accel"


def barrier(x, y, th, v, w, blade_on, t_since_cut, tracks, fp: FilterParams, extra_age=0.0):
    """Vectorised H over candidate mower states (arrays of shape (C,))."""
    x, y, th, v, w = (np.atleast_1d(np.asarray(a, dtype=float)) for a in (x, y, th, v, w))
    T = np.atleast_1d(hazard_horizon(v, blade_on, t_since_cut, fp)) * np.ones_like(x)
    if not tracks:
        return np.full(x.shape, BIG)
    hazardous = T > 1e-9
    T = np.where(hazardous, T, 0.0)
    tau, px, py = backup_positions(x, y, th, v, w, T, fp)
    dtau = T / max(fp.tau_points - 1, 1)
    H = np.full(x.shape, BIG)
    for tr in tracks:
        d = reach_distance(px, py, tau, tr, fp, extra_age)
        # Lipschitz bound of the sampled function in tau (mower speed + growth
        # rate of the reach bound), used for the sampling margin
        if fp.reach_model == "combined" and fp.use_accel_bound:
            L = v + fp.child_v_max
        elif tr.vel_valid and fp.use_accel_bound:
            age = tr.age + extra_age
            vc = math.hypot(tr.vx, tr.vy)
            g1 = vc + fp.child_a_max * (T.max() + age) + fp.child_a_max * fp.vel_window / 2 \
                + fp.noise_k_sigma * tr.sigma_v
            L = v + max(fp.child_v_max, g1)
        elif tr.vel_valid:
            L = v + math.hypot(tr.vx, tr.vy)
        else:
            L = v + (fp.child_v_max if fp.use_accel_bound else 0.0)
        h = d.min(axis=1) - 0.5 * L * dtau - fp.r_safe
        H = np.minimum(H, h)
    return np.where(hazardous, H, BIG)


def nogo_margin(px, py, zones, mower_radius):
    """Min over the trajectory of (distance to zone edge - mower radius)."""
    if not zones:
        return np.full(px.shape[0], BIG)
    m = np.full(px.shape[0], BIG)
    for (zx, zy, zr) in zones:
        d = np.hypot(px - zx, py - zy) - zr - mower_radius
        m = np.minimum(m, d.min(axis=1))
    return m


def predict_step(m: MowerView, vc, wc, fp: FilterParams):
    """One-tick prediction of the mower under candidate commands (arrays)."""
    dt = fp.dt
    v0 = m.v
    up = vc >= v0
    a = np.where(up, fp.a_accel, -fp.a_brake)
    v1 = np.where(up, np.minimum(vc, v0 + a * dt), np.maximum(vc, v0 + a * dt))
    dist = 0.5 * (v0 + v1) * dt
    thm = m.th + 0.5 * wc * dt
    return (m.x + dist * np.cos(thm), m.y + dist * np.sin(thm), m.th + wc * dt, v1, wc)


class PredictiveCBF:
    name = "pcbf"

    def __init__(self, fp: FilterParams, v_fracs=(1.0, 0.75, 0.5, 0.25, 0.0),
                 w_offsets=(0.0, -0.4, 0.4, -0.8, 0.8, -1.5, 1.5)):
        self.fp = fp
        self.v_fracs = np.asarray(v_fracs)
        self.w_offsets = np.asarray(w_offsets)

    def candidates(self, v_nom, w_nom):
        fp = self.fp
        vs = np.clip(self.v_fracs * max(v_nom, 0.0), 0.0, fp.v_limit)
        ws = np.clip(w_nom + self.w_offsets, -fp.w_limit, fp.w_limit)
        V, W = np.meshgrid(vs, ws, indexing="ij")
        V, W = V.ravel(), W.ravel()
        cost = (V - v_nom) ** 2 + 0.1 * (W - w_nom) ** 2
        return V, W, cost

    def H_now(self, m: MowerView, tracks):
        return float(barrier(m.x, m.y, m.th, m.v, m.w, m.blade_on, m.t_since_cut, tracks, self.fp)[0])

    def decide(self, m: MowerView, v_nom, w_nom, tracks, zones=()):
        fp = self.fp
        Hx = self.H_now(m, tracks)
        V, W, cost = self.candidates(v_nom, w_nom)
        xn, yn, thn, vn, wn = predict_step(m, V, W, fp)
        Hn = barrier(xn, yn, thn, vn, wn, m.blade_on, m.t_since_cut, tracks, fp, extra_age=fp.dt)
        Href = Hx
        if fp.decay_ref == "aged" and tracks:
            Href = float(barrier(m.x, m.y, m.th, m.v, m.w, m.blade_on, m.t_since_cut, tracks, fp,
                                 extra_age=fp.dt)[0])
        ok = (Hn >= (1.0 - fp.gamma) * Href) & (Hn >= 0.0)
        if zones:
            T = hazard_horizon(vn, m.blade_on, m.t_since_cut, fp) * np.ones_like(xn)
            _, px, py = backup_positions(xn, yn, thn, vn, wn, T, fp)
            nogo_ok = nogo_margin(px, py, zones, fp.mower_radius + fp.nogo_buffer) >= 0.0
            nominal_nogo_ok = bool(nogo_ok[0])
            ok &= nogo_ok
            if not nominal_nogo_ok:
                return Decision(0.0, 0.0, "BACKUP", Hx, "STOP_NOGO_ZONE", int(ok.sum()))
        n_ok = int(ok.sum())
        if n_ok == 0:
            return Decision(0.0, 0.0, "BACKUP", Hx, "STOP_NO_SAFE_OPTION", 0)
        idx = np.flatnonzero(ok)
        best = idx[np.argmin(cost[idx])]
        if best == 0:
            return Decision(float(V[0]), float(W[0]), "NOMINAL", Hx, "OK", n_ok)
        return Decision(float(V[best]), float(W[best]), "MODIFIED", Hx, "MODIFIED_CLOSEST_SAFE", n_ok)

    # ------------------------------------------------------------------ stop attribution
    def _feasible(self, m, v_nom, w_nom, tracks, fp, decay=True):
        V, W, _ = self.candidates(v_nom, w_nom)
        xn, yn, thn, vn, wn = predict_step(m, V, W, fp)
        Hx = float(barrier(m.x, m.y, m.th, m.v, m.w, m.blade_on, m.t_since_cut, tracks, fp)[0])
        Hn = barrier(xn, yn, thn, vn, wn, m.blade_on, m.t_since_cut, tracks, fp, extra_age=fp.dt)
        Href = Hx
        if fp.decay_ref == "aged" and tracks:
            Href = float(barrier(m.x, m.y, m.th, m.v, m.w, m.blade_on, m.t_since_cut, tracks, fp,
                                 extra_age=fp.dt)[0])
        ok = Hn >= 0.0
        if decay:
            ok &= Hn >= (1.0 - fp.gamma) * Href
        return bool(ok.any())

    def attribute(self, m: MowerView, v_nom, w_nom, tracks):
        """Why did the filter stop? For each conservative term, re-run the
        decision with only that term removed and record whether the mower
        could then have continued (a term can be individually sufficient,
        or the stop may need several removed). Diagnostic only: never used
        to make a decision."""
        fp = self.fp
        from dataclasses import replace as _r
        lat = fp.latency_assumed if fp.use_latency_comp else 0.0
        out = {"decay": self._feasible(m, v_nom, w_nom, tracks, fp, decay=False),
               "noise": self._feasible(m, v_nom, w_nom, tracks, fp.with_(use_noise_margin=False)),
               "latency": self._feasible(m, v_nom, w_nom,
                                         [_r(t, age=max(0.0, t.age - lat)) for t in tracks], fp),
               "coasting": self._feasible(m, v_nom, w_nom,
                                          [_r(t, age=min(t.age, lat)) for t in tracks], fp)}
        # binding track and limit at the nominal backup
        Hs = []
        for t in tracks:
            Hs.append(float(barrier(m.x, m.y, m.th, m.v, m.w, m.blade_on, m.t_since_cut, [t], fp)[0]))
        k = int(np.argmin(Hs)) if Hs else -1
        lim, age, vel = "", float("nan"), False
        if k >= 0:
            tr = tracks[k]
            T = np.atleast_1d(hazard_horizon(m.v, m.blade_on, m.t_since_cut, fp)).astype(float)
            tau, px, py = backup_positions(np.array([m.x]), np.array([m.y]), np.array([m.th]),
                                           np.array([m.v]), np.array([m.w]), T, fp)
            lim = binding_limit(px, py, tau, tr, fp)
            age, vel = tr.age, tr.vel_valid
        if out["decay"]:
            primary = "decay condition"
        elif out["coasting"] and age > lat + 0.06:
            primary = "coasting"
        elif out["latency"]:
            primary = "latency"
        elif out["noise"]:
            primary = "noise margin"
        else:
            primary = "speed bound" if lim == "speed" else "acceleration bound"
        out.update(primary=primary, limit=lim, track_age=age, vel_valid=vel, n_tracks=len(tracks))
        return out
