"""Simulated watchdog.

Independent of the gateway: it holds the relay capability (a separate
actuator path) and trips it -- blade off, brake -- if the gateway's heartbeat
is late. The trip is latched; only a verified human confirmation resets it.

On a real mower this must be independent hardware (a separate microcontroller
or a hardware timer driving a relay that interrupts blade and wheel power),
alongside a physical stop button wired into the same relay. A software
watchdog in the same process as the gateway would die with it. For
comparison, OpenMower runs its emergency logic on a separate STM32 MCU with
a 1 s high-level heartbeat timeout (xtech/fw-openmower-v2, emergency_service).
"""
from __future__ import annotations


class Watchdog:
    def __init__(self, hw, relay_cap, timeout: float, human_verifier):
        self._hw = hw
        self._cap = relay_cap
        self.timeout = timeout
        self.last_hb = None
        self.tripped = False
        self.trip_time = None
        self._human = human_verifier

    def heartbeat(self, now: float):
        self.last_hb = now

    def check(self, now: float):
        if self.last_hb is None:
            return
        if not self.tripped and now - self.last_hb > self.timeout + 1e-9:
            self.trip(now)

    def trip(self, now):
        """Also used for the physical stop button."""
        self._hw.relay_trip(self._cap)
        if not self.tripped:
            self.tripped = True
            self.trip_time = now

    def reset(self, human_token, now):
        ok, why = self._human.check(human_token, "release", now)
        if not ok:
            return False, why
        self._hw.relay_reset(self._cap)
        self.tripped = False
        self.last_hb = now
        return True, ""
