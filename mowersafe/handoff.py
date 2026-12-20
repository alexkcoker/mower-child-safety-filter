"""Human handoff state machine.

    MOWING -> STOPPING -> LOCKED -> AWAITING_PERSON -> MOWING

* STOPPING        : backup running (blade off, braking).
* LOCKED          : mower stopped and blade stopped; alert is sent.
* AWAITING_PERSON : waiting for a person. Release requires ALL of: blade
                    stopped, mower stopped, sensors healthy, no person detected
                    for ``release_clear_s``, and an explicit human
                    confirmation. Accepted release starts a short countdown
                    (``countdown_s``); a person detected during it aborts.
                    There is no automatic or timeout restart.

The lock is persisted (simulated non-volatile memory) so a power cycle
boots back into the locked state with its reason.
"""
from __future__ import annotations

MOWING, STOPPING, LOCKED, AWAITING, RELEASING = (
    "MOWING", "STOPPING", "LOCKED", "AWAITING_PERSON", "RELEASING")


class NVRAM:
    """Simulated non-volatile store that survives a gateway restart."""

    def __init__(self):
        self.data = {"locked": True, "reason": "BOOT_LOCKED_AWAITING_START"}


class Handoff:
    def __init__(self, nvram: NVRAM, countdown_s: float = 3.0):
        self.nv = nvram
        self.countdown_s = countdown_s
        self.state = AWAITING if nvram.data.get("locked", True) else MOWING
        self.reason = nvram.data.get("reason", "BOOT_LOCKED_AWAITING_START")
        self.t_stop = None
        self.release_t0 = None
        self.history = [(0.0, self.state, self.reason)]

    def _set(self, now, state, reason=None):
        self.state = state
        if reason:
            self.reason = reason
        self.history.append((now, state, self.reason))

    def trigger_stop(self, now, reason):
        self.nv.data = {"locked": True, "reason": reason}
        if self.state in (MOWING, RELEASING):
            self.t_stop = now
            self._set(now, STOPPING, reason)
            self.release_t0 = None
            return True
        return False

    def on_tick(self, now, mower_stopped, blade_stopped):
        if self.state == STOPPING and mower_stopped and blade_stopped:
            self._set(now, LOCKED)
            return "LOCKED"
        return None

    def to_awaiting(self, now):
        if self.state == LOCKED:
            self._set(now, AWAITING)

    def begin_release(self, now):
        self.release_t0 = now
        self._set(now, RELEASING, "RELEASE_ACCEPTED")

    def abort_release(self, now, reason):
        self.release_t0 = None
        self._set(now, AWAITING, reason)

    def finish_release(self, now):
        self.nv.data = {"locked": False, "reason": "RELEASED_BY_PERSON"}
        self.release_t0 = None
        self._set(now, MOWING, "RELEASED_BY_PERSON")

    @property
    def locked(self):
        return self.state != MOWING
