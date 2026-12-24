"""Simulated person sensors and a tracker.

Sensors see the true world (they are part of the simulator) and emit
Readings. Readings are *delayed for real*: each one is queued and delivered
``latency`` seconds after it was measured. The filter never sees the truth,
only delivered readings, and it timestamps them as
``delivery time - latency_assumed`` (it cannot know the true exposure time).

Failure modes: independent misses, Gilbert-Elliott miss streaks, dropouts
(no data at all), false detections, field-of-view and range limits,
occlusion by bushes / corners / adults, tall grass hiding low targets from
camera-type sensors, total failure, and "stuck but reports healthy".
A common-cause blind window can be applied to several sensors at once.
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

from .config import SensorParams


@dataclass
class Detection:
    x: float
    y: float
    sigma: float
    sensor: str
    false: bool = False            # ground-truth tag; not visible to the filter
    pid: int = -1                  # ground-truth person id; analysis only, never read by the filter


@dataclass
class Reading:
    sensor: str
    t_deliver: float
    t_true: float                  # true exposure time: simulator only
    detections: list
    stamp: float = float("nan")    # the device's own frame timestamp (frozen sensor: stops advancing)


@dataclass
class Occluder:
    x: float
    y: float
    r: float
    kind: str = "bush"


def _segment_hits_circle(ax, ay, bx, by, cx, cy, r) -> bool:
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 < 1e-12:
        return math.hypot(ax - cx, ay - cy) < r
    u = ((cx - ax) * dx + (cy - ay) * dy) / L2
    u = min(1.0, max(0.0, u))
    px, py = ax + u * dx, ay + u * dy
    return math.hypot(px - cx, py - cy) < r


class Sensor:
    def __init__(self, sp: SensorParams, rng: np.random.Generator):
        self.sp = sp
        self.rng = rng
        self.queue: deque = deque()
        self._blind: dict = {}          # per-person Gilbert-Elliott state
        self.common_blind = None        # (t0, t1) common-cause blind window

    def in_dropout(self, t):
        sp = self.sp
        if sp.total_failure:
            return True
        return sp.dropout_at >= 0 and sp.dropout_at <= t < sp.dropout_at + sp.dropout_s

    def visible(self, mower, pr, others, occluders) -> bool:
        sp = self.sp
        dx, dy = pr.x - mower.x, pr.y - mower.y
        d = math.hypot(dx, dy)
        if d > sp.range_m:
            return False
        if sp.fov_deg < 360.0:
            rel = (math.atan2(dy, dx) - mower.th + math.pi) % (2 * math.pi) - math.pi
            if abs(math.degrees(rel)) > sp.fov_deg / 2:
                return False
        for oc in occluders:
            if oc.kind == "grass":
                if pr.low and not sp.sees_through_grass and math.hypot(pr.x - oc.x, pr.y - oc.y) < oc.r:
                    return False
                continue
            if _segment_hits_circle(mower.x, mower.y, pr.x, pr.y, oc.x, oc.y, oc.r):
                return False
        for o in others:
            if o is pr or o.kind != "adult":
                continue
            # an adult hides a person directly behind them
            if math.hypot(o.x - mower.x, o.y - mower.y) < d and \
                    _segment_hits_circle(mower.x, mower.y, pr.x, pr.y, o.x, o.y, o.radius):
                return False
        return True

    def measure(self, t, mower, people, occluders):
        """Take one reading at time t and queue it for delayed delivery."""
        sp = self.sp
        if self.in_dropout(t):
            return
        if sp.freeze_at >= 0 and t >= sp.freeze_at and getattr(self, "_last", None) is not None:
            # frozen sensor: the driver keeps re-sending its last frame
            last = self._last
            self.queue.append(Reading(sp.name, t + sp.latency, t, list(last.detections), last.stamp))
            return
        if self.common_blind and self.common_blind[0] <= t < self.common_blind[1]:
            return  # common-cause failure: no data from this sensor either
        dets = []
        if not sp.stuck_healthy:
            for pr in people:
                if not self.visible(mower, pr, people, occluders):
                    continue
                # streaky misses (state kept per person, not per list position:
                # the list of visible people changes when someone emerges)
                i = pr.p.get("pid", id(pr))
                blind = self._blind.get(i, False)
                if blind:
                    if self.rng.uniform() < sp.streak_p_exit:
                        blind = False
                elif sp.streak_p_enter > 0 and self.rng.uniform() < sp.streak_p_enter:
                    blind = True
                self._blind[i] = blind
                if blind:
                    continue
                if sp.p_miss > 0 and self.rng.uniform() < sp.p_miss:
                    continue
                nx, ny = self.rng.normal(0.0, sp.sigma, 2)
                dets.append(Detection(pr.x + nx, pr.y + ny, sp.sigma, sp.name, pid=pr.p.get("pid", -1)))
            if sp.false_rate > 0:
                n = self.rng.poisson(sp.false_rate * 0.05)
                for _ in range(n):
                    r = sp.range_m * math.sqrt(self.rng.uniform())
                    half = math.radians(sp.fov_deg / 2)
                    a = mower.th + self.rng.uniform(-half, half)
                    dets.append(Detection(mower.x + r * math.cos(a), mower.y + r * math.sin(a),
                                          sp.sigma, sp.name, false=True))
        self._last = Reading(sp.name, t + sp.latency, t, dets, t)
        self.queue.append(self._last)

    def deliver(self, t):
        out = []
        while self.queue and self.queue[0].t_deliver <= t + 1e-9:
            out.append(self.queue.popleft())
        return out


# --------------------------------------------------------------------------
# Tracker (runs inside the gateway; sees only delivered readings)
# --------------------------------------------------------------------------
@dataclass
class Track:
    id: int
    hist: deque = field(default_factory=lambda: deque(maxlen=32))  # (t, x, y)
    sigma: float = 0.05
    last_t: float = -1e9
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0
    vel_valid: bool = False
    sigma_v: float = 0.0
    hits: int = 0


class Tracker:
    def __init__(self, v_max: float, vel_window: float, memory: float):
        self.v_max = v_max
        self.vel_window = vel_window
        self.memory = memory
        self.tracks: list[Track] = []
        self._next = 0

    def update(self, dets_with_t):
        """dets_with_t: list of (t_meas_estimate, Detection)."""
        for tm, d in sorted(dets_with_t, key=lambda e: e[0]):
            best, best_d = None, 1e9
            for tr in self.tracks:
                gate = 1.0 + 3 * d.sigma + self.v_max * max(0.0, abs(tm - tr.last_t))
                dd = math.hypot(d.x - tr.x, d.y - tr.y)
                if dd < gate and dd < best_d:
                    best, best_d = tr, dd
            if best is None:
                best = Track(self._next, sigma=d.sigma)
                self._next += 1
                self.tracks.append(best)
            best.hist.append((tm, d.x, d.y))
            best.sigma = max(best.sigma, d.sigma)
            best.hits += 1
            if tm >= best.last_t:
                best.last_t, best.x, best.y = tm, d.x, d.y
            self._fit_velocity(best)

    def _fit_velocity(self, tr: Track):
        pts = [p for p in tr.hist if p[0] >= tr.last_t - self.vel_window]
        if len(pts) < 3:
            tr.vel_valid = False
            return
        a = np.asarray(pts)
        t = a[:, 0] - a[:, 0].mean()
        stt = float(t @ t)
        if stt < (0.1 ** 2) * len(pts) / 12:
            tr.vel_valid = False
            return
        tr.vx = float(t @ (a[:, 1] - a[:, 1].mean()) / stt)
        tr.vy = float(t @ (a[:, 2] - a[:, 2].mean()) / stt)
        tr.sigma_v = tr.sigma / math.sqrt(stt)
        tr.vel_valid = True

    def prune(self, now):
        self.tracks = [tr for tr in self.tracks if now - tr.last_t <= self.memory]

    def active(self, now):
        self.prune(now)
        return self.tracks
