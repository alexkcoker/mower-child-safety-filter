"""Simulated mower hardware (simulation only: no real drivers, no network).

The actuators can only be driven by holders of a capability object. Exactly
two capabilities exist and are handed out once:

* the gateway capability (drive, blade)
* the relay capability (the watchdog's independent cut-off path)

Any other caller -- including an agent that obtains a reference to this
object -- gets PermissionError. Python cannot enforce true memory isolation;
on a real mower this boundary must be a separate microcontroller or hardware
interlock (see TECHNICAL.md).
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from .config import WorldParams

G = 9.81
MU_DRY = 0.6  # assumption: tyre-grass traction coefficient (listed in docs/SOURCES.md as assumption)


class _Capability:
    __slots__ = ("_role",)

    def __init__(self, role: str):
        self._role = role

    def __repr__(self):
        return f"<capability {self._role}>"


@dataclass
class MowerPose:
    x: float
    y: float
    th: float
    v: float
    w: float


class SimMowerHardware:
    def __init__(self, wp: WorldParams, rng: np.random.Generator,
                 x=0.0, y=0.0, th=0.0, mu=MU_DRY):
        self._wp = wp
        self._rng = rng
        self._mu = mu
        self._x, self._y, self._th = float(x), float(y), float(th)
        self._v = 0.0
        self._w = 0.0
        self._v_cmd = 0.0
        self._w_cmd = 0.0
        self._blade_on = False
        self._t_cut = -1e9           # time the blade cut-off took effect
        self._relay_tripped = False
        self._queue: deque = deque()  # (apply_time, kind, args)
        self._caps_issued = False
        self._gw_cap = _Capability("gateway")
        self._relay_cap = _Capability("relay")
        self.t = 0.0

    # -- capability handling ---------------------------------------------
    def issue_capabilities(self):
        if self._caps_issued:
            raise PermissionError("capabilities already issued")
        self._caps_issued = True
        return self._gw_cap, self._relay_cap

    def _check(self, cap, role):
        want = self._gw_cap if role == "gateway" else self._relay_cap
        if cap is not want:
            raise PermissionError(f"actuator access denied: needs {role} capability")

    # -- gateway actuator path (subject to actuation delay / jitter) ------
    def _delay(self):
        d = self._wp.act_delay
        if self._wp.clock_jitter > 0:
            d += float(self._rng.uniform(0.0, self._wp.clock_jitter))
        return d

    def command_drive(self, cap, v: float, w: float):
        self._check(cap, "gateway")
        self._queue.append((self.t + self._delay(), "drive", (float(v), float(w))))

    def command_blade(self, cap, on: bool):
        self._check(cap, "gateway")
        delay = self._delay() + (self._wp.blade_cut_delay if not on else 0.0)
        self._queue.append((self.t + delay, "blade", (bool(on),)))

    def command_stop(self, cap):
        """Stop path: brake and blade off, still through the actuator delay."""
        self._check(cap, "gateway")
        d = self._delay()
        self._queue.append((self.t + d, "drive", (0.0, 0.0)))
        self._queue.append((self.t + d + self._wp.blade_cut_delay, "blade", (False,)))

    # -- independent relay path (watchdog / physical stop button) ---------
    def relay_trip(self, cap):
        self._check(cap, "relay")
        if not self._relay_tripped:
            self._relay_tripped = True
            self._v_cmd, self._w_cmd = 0.0, 0.0
            self._cut_blade_now(self._wp.blade_cut_delay)

    def relay_reset(self, cap):
        self._check(cap, "relay")
        self._relay_tripped = False

    # -- read-only state ----------------------------------------------------
    @property
    def pose(self) -> MowerPose:
        return MowerPose(self._x, self._y, self._th, self._v, self._w)

    @property
    def relay_tripped(self) -> bool:
        return self._relay_tripped

    @property
    def blade_commanded_on(self) -> bool:
        return self._blade_on

    def blade_spinning(self, t: float | None = None) -> bool:
        t = self.t if t is None else t
        if self._blade_on:
            return True
        if self._wp.blade_cut_fails and self._t_cut > -1e8:
            return True
        return (t - self._t_cut) < self._wp.t_blade_stop

    def blade_time_since_cut(self) -> float:
        return float("inf") if self._t_cut < -1e8 else self.t - self._t_cut

    def moving(self) -> bool:
        return abs(self._v) > 1e-3

    def hazardous(self) -> bool:
        return self.moving() or self.blade_spinning()

    # -- internals ------------------------------------------------------------
    def _cut_blade_now(self, extra_delay=0.0):
        if self._blade_on:
            self._blade_on = False
            self._t_cut = self.t + extra_delay

    def _apply_queue(self):
        while self._queue and self._queue[0][0] <= self.t + 1e-9:
            _, kind, args = self._queue.popleft()
            if kind == "drive":
                if not self._relay_tripped:
                    self._v_cmd, self._w_cmd = args
            elif kind == "blade":
                if args[0]:
                    if not self._relay_tripped and not self._blade_on:
                        self._blade_on = True
                else:
                    self._cut_blade_now()
        # keep queue time-ordered even with jitter
        if self._queue and any(self._queue[i][0] > self._queue[i + 1][0]
                               for i in range(len(self._queue) - 1)):
            self._queue = deque(sorted(self._queue, key=lambda e: e[0]))

    def brake_decel(self) -> float:
        wp = self._wp
        s = math.radians(wp.slope_deg)
        traction = G * (self._mu * math.cos(s) - math.sin(s))
        a = min(wp.a_brake * wp.brake_factor, traction)
        if wp.wheel_slip > 0:
            a *= 1.0 - wp.wheel_slip * float(self._rng.uniform())
        return max(a, 0.05)

    def step(self, dt: float):
        self._apply_queue()
        v0 = self._v
        if self._v_cmd < v0:
            a = -self.brake_decel()
            v1 = max(self._v_cmd, v0 + a * dt)
        else:
            a = self._wp.a_accel
            v1 = min(self._v_cmd, v0 + a * dt)
        # exact distance for piecewise-constant acceleration
        if abs(a) > 1e-12 and v1 != v0 + a * dt:
            t_reach = (v1 - v0) / a
            dist = v0 * t_reach + 0.5 * a * t_reach ** 2 + v1 * (dt - t_reach)
        else:
            dist = v0 * dt + 0.5 * (v1 - v0) * dt
        w = self._w_cmd
        th_mid = self._th + 0.5 * w * dt
        self._x += dist * math.cos(th_mid)
        self._y += dist * math.sin(th_mid)
        self._th = (self._th + w * dt + math.pi) % (2 * math.pi) - math.pi
        self._v, self._w = v1, w
        self.t += dt
        return dist
