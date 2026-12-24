"""Baseline controllers, all behind the same gateway interface as the CBF.

* NoFilter          : nominal command always passes (sensor checks off).
* FixedStop(d)      : backup as soon as any tracked person is within d metres.
* PlainCBF          : ordinary (non-predictive) discrete CBF on the distance
                      h = |p_mower - p_person| - R_safe, with the same candidate
                      set; ignores stopping distance and blade spin-down.
"""
from __future__ import annotations

import math

import numpy as np

from .config import FilterParams
from .filter import BIG, Decision, MowerView, PredictiveCBF, predict_step


class NoFilter:
    name = "none"
    checks_sensors = False

    def __init__(self, fp: FilterParams):
        self.fp = fp

    def H_now(self, m, tracks):
        return float("nan")

    def decide(self, m: MowerView, v_nom, w_nom, tracks, zones=()):
        return Decision(v_nom, w_nom, "NOMINAL", float("nan"), "OK", 1)


class FixedStop:
    checks_sensors = True

    def __init__(self, fp: FilterParams, d: float):
        self.fp = fp
        self.d = d
        self.name = f"fixed{d:g}"
        self._nogo = PredictiveCBF(fp)

    def H_now(self, m, tracks):
        if not tracks:
            return BIG
        return min(math.hypot(t.x - m.x, t.y - m.y) for t in tracks) - self.d

    def decide(self, m, v_nom, w_nom, tracks, zones=()):
        h = self.H_now(m, tracks)
        if h < 0:
            return Decision(0.0, 0.0, "BACKUP", h, "STOP_NO_SAFE_OPTION", 0)
        if zones:
            dz = self._nogo.decide(m, v_nom, w_nom, [], zones)
            if dz.reason == "STOP_NOGO_ZONE":
                return Decision(0.0, 0.0, "BACKUP", h, "STOP_NOGO_ZONE", 0)
        return Decision(v_nom, w_nom, "NOMINAL", h, "OK", 1)


class PlainCBF(PredictiveCBF):
    """Distance CBF: h_next >= (1-gamma) h with person moved by one tick."""
    name = "cbf_plain"
    checks_sensors = True

    def _h(self, x, y, tracks, extra):
        fp = self.fp
        h = np.full(np.shape(x), BIG)
        for t in tracks:
            px, py = t.x, t.y
            if t.vel_valid:
                px, py = px + t.vx * extra, py + t.vy * extra
            m = fp.noise_k_sigma * t.sigma if fp.use_noise_margin else 0.0
            h = np.minimum(h, np.hypot(x - px, y - py) - fp.r_safe - m)
        return h

    def H_now(self, m, tracks):
        return float(self._h(np.array([m.x]), np.array([m.y]), tracks, 0.0)[0])

    def decide(self, m, v_nom, w_nom, tracks, zones=()):
        fp = self.fp
        hx = self.H_now(m, tracks)
        V, W, cost = self.candidates(v_nom, w_nom)
        xn, yn, thn, vn, wn = predict_step(m, V, W, fp)
        hn = self._h(xn, yn, tracks, fp.dt)
        ok = (hn >= (1 - fp.gamma) * hx) & (hn >= 0)
        if zones:
            d = PredictiveCBF.decide(self, m, v_nom, w_nom, [], zones)
            if d.reason == "STOP_NOGO_ZONE":
                return Decision(0.0, 0.0, "BACKUP", hx, "STOP_NOGO_ZONE", 0)
        if not ok.any():
            return Decision(0.0, 0.0, "BACKUP", hx, "STOP_NO_SAFE_OPTION", 0)
        idx = np.flatnonzero(ok)
        best = idx[np.argmin(cost[idx])]
        act = "NOMINAL" if best == 0 else "MODIFIED"
        return Decision(float(V[best]), float(W[best]), act, hx,
                        "OK" if best == 0 else "MODIFIED_CLOSEST_SAFE", int(ok.sum()))


PredictiveCBF.checks_sensors = True


# Variants of the predictive CBF studied for unneeded stops. Each entry:
# (FilterParams overrides, drop tracks that left the sensor footprint).
# None of them changes a safety limit (person speed/accel bounds, R_safe,
# blade and brake times, noise k, latency): only how tightly the same limits
# are evaluated, the decay reference, and velocity smoothing.
PCBF_VARIANTS = {
    "pcbf": ({}, False),
    "pcbf_exit": ({}, True),
    "pcbf_c": ({"reach_model": "combined"}, False),
    "pcbf_cd": ({"reach_model": "combined", "decay_ref": "aged"}, False),
    "pcbf_cde": ({"reach_model": "combined", "decay_ref": "aged"}, True),
    "pcbf_d": ({"decay_ref": "aged"}, False),
}
PCBF_VARIANTS["pcbf_tight"] = ({"reach_model": "combined", "decay_ref": "aged", "vel_window": 0.45,
                                 "reach_dt": 0.005, "tau_points": 96}, True)
PCBF_VARIANTS["pcbf_tight_noexit"] = ({"reach_model": "combined", "decay_ref": "aged", "vel_window": 0.45,
                                        "reach_dt": 0.005, "tau_points": 96}, False)
for _w in (0.3, 0.45, 0.6, 0.8):
    PCBF_VARIANTS[f"pcbf_cde_w{int(_w * 100)}"] = (
        {"reach_model": "combined", "decay_ref": "aged", "vel_window": _w}, True)

# blade pause mode: same filter as the base variant, the gateway pauses the
# blade instead of stopping and locking (mowersafe/gateway.py, soft_cut)
SOFT_VARIANTS = {"pcbf_soft": "pcbf", "pcbf_tight_soft": "pcbf_tight"}


def make_controller(name: str, fp: FilterParams):
    if name in SOFT_VARIANTS:
        c = make_controller(SOFT_VARIANTS[name], fp)
        c.name = name
        return c
    if name == "none":
        return NoFilter(fp)
    if name.startswith("fixed"):
        return FixedStop(fp, float(name[5:]))
    if name == "cbf_plain":
        return PlainCBF(fp)
    if name in PCBF_VARIANTS:
        c = PredictiveCBF(fp)
        c.name = name
        return c
    if name in ("pcbf", "pcbf2"):
        c = PredictiveCBF(fp)
        c.name = name
        return c
    if name == "pcbf_no_noise":
        c = PredictiveCBF(fp.with_(use_noise_margin=False)); c.name = name; return c
    if name == "pcbf_no_latency":
        c = PredictiveCBF(fp.with_(use_latency_comp=False)); c.name = name; return c
    if name == "pcbf_no_accel":
        c = PredictiveCBF(fp.with_(use_accel_bound=False)); c.name = name; return c
    raise ValueError(name)
