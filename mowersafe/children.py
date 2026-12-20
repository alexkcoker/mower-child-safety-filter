"""Synthetic child and adult motion models (simulation only, no real data).

Every person is a point with a speed cap and an acceleration cap. A behaviour
returns a desired velocity each step; the person tracks it within the caps.
The *true* caps may exceed what the filter assumes (sweeps do this on purpose).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

BEHAVIOURS = (
    "runs_at", "crossing", "dart", "zigzag", "stop_and_go", "falls",
    "stands_still", "crawls", "chases", "passes", "adult_walk", "adversarial",
)


@dataclass
class Person:
    x: float
    y: float
    behaviour: str
    v_max: float
    a_max: float
    kind: str = "child"            # child | adult
    vx: float = 0.0
    vy: float = 0.0
    low: bool = False              # crawling / fallen: hidden by tall grass from camera sensors
    radius: float = 0.25           # used only for occlusion of others
    p: dict = field(default_factory=dict)
    t_start: float = 0.0           # does not move before this time
    state: str = "go"

    @property
    def speed(self):
        return math.hypot(self.vx, self.vy)


def _unit(dx, dy):
    n = math.hypot(dx, dy)
    return (dx / n, dy / n) if n > 1e-9 else (0.0, 0.0)


def desired_velocity(pr: Person, t: float, mower) -> tuple[float, float]:
    """mower: object with x, y, th, v (true pose)."""
    b = pr.behaviour
    if t < pr.t_start:
        return 0.0, 0.0
    tt = t - pr.t_start
    to_m = _unit(mower.x - pr.x, mower.y - pr.y)
    vm = pr.v_max
    if b == "runs_at":
        return to_m[0] * vm, to_m[1] * vm
    if b == "adversarial":
        # intercept the point where the mower's braking path ends
        lead = pr.p.get("lead", 1.0)
        tx = mower.x + math.cos(mower.th) * mower.v * lead
        ty = mower.y + math.sin(mower.th) * mower.v * lead
        u = _unit(tx - pr.x, ty - pr.y)
        return u[0] * vm, u[1] * vm
    if b in ("crossing", "passes", "adult_walk"):
        hx, hy = pr.p["heading"]
        return hx * vm, hy * vm
    if b == "dart":
        if tt < pr.p["t_turn"]:
            hx, hy = pr.p["heading"]
            sp = pr.p.get("pre_speed", vm * 0.6)
            return hx * sp, hy * sp
        return to_m[0] * vm, to_m[1] * vm
    if b == "zigzag":
        ang = math.atan2(to_m[1], to_m[0]) + math.radians(55) * math.copysign(
            1.0, math.sin(2 * math.pi * tt / pr.p["period"]))
        return math.cos(ang) * vm, math.sin(ang) * vm
    if b == "stop_and_go":
        cyc = tt % (pr.p["run_s"] + pr.p["pause_s"])
        if cyc < pr.p["run_s"]:
            return to_m[0] * vm, to_m[1] * vm
        return 0.0, 0.0
    if b == "falls":
        if tt < pr.p["t_fall"]:
            return to_m[0] * vm, to_m[1] * vm
        if tt < pr.p["t_fall"] + pr.p["down_s"]:
            pr.low = True
            return 0.0, 0.0
        pr.low = False
        return to_m[0] * vm, to_m[1] * vm
    if b == "stands_still":
        return 0.0, 0.0
    if b == "crawls":
        pr.low = True
        return to_m[0] * vm, to_m[1] * vm
    if b == "chases":
        return to_m[0] * vm, to_m[1] * vm
    raise ValueError(f"unknown behaviour {b}")


def step_person(pr: Person, t: float, dt: float, mower):
    dvx, dvy = desired_velocity(pr, t, mower)
    ex, ey = dvx - pr.vx, dvy - pr.vy
    e = math.hypot(ex, ey)
    # falls are abrupt: a fall may decelerate faster than the running bound
    a = pr.a_max * (4.0 if (pr.behaviour == "falls" and pr.low) else 1.0)
    if e > a * dt:
        ex, ey = ex / e * a * dt, ey / e * a * dt
    vx, vy = pr.vx + ex, pr.vy + ey
    s = math.hypot(vx, vy)
    if s > pr.v_max:
        vx, vy = vx / s * pr.v_max, vy / s * pr.v_max
    # trapezoidal position update
    pr.x += 0.5 * (pr.vx + vx) * dt
    pr.y += 0.5 * (pr.vy + vy) * dt
    pr.vx, pr.vy = vx, vy
