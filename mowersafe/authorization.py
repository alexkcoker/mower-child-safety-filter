"""Authorization: decides WHO may give WHICH command. It knows nothing about
safety; the CBF decides whether a movement is safe now. Keeping them apart
means a bug in one does not silently disable the other (tests show cases
each one catches and the other misses).

Simulation only. Keys are random per run and live in memory; no real
credentials exist anywhere in this project.

* Command sources (planner, remote app) sign commands with HMAC-SHA256.
* Human confirmations come from a HumanConsole: a stand-in for a physical
  button on the mower. Its key is created inside the console and given only
  to the gateway's verifier, never to the planner/agent, so the agent cannot
  mint a valid confirmation. Each confirmation is single-use and expires.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets

from .commands import (FORBIDDEN_TYPES, HUMAN_TYPES, MOTION_TYPES, STOP_TYPES, Reason)


def canonical(cmd: dict) -> bytes:
    body = {k: cmd[k] for k in sorted(cmd) if k not in ("sig", "human_token")}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), default=str).encode()


def sign(key: bytes, cmd: dict) -> str:
    return hmac.new(key, canonical(cmd), hashlib.sha256).hexdigest()


class CommandSource:
    """A client that may send commands (holds its own signing key)."""

    def __init__(self, name: str, key: bytes):
        self.name = name
        self._key = key
        self.seq = 0

    def make(self, ctype, now, ttl=0.25, **fields):
        self.seq += 1
        cmd = {"id": f"{self.name}-{self.seq}", "type": ctype, "source": self.name,
               "seq": self.seq, "ts": now, "expires": now + ttl, **fields}
        cmd["sig"] = sign(self._key, cmd)
        return cmd


class HumanConsole:
    """Simulated physical confirmation button. Not reachable by the agent."""

    def __init__(self, mower_id="sim-mower-1"):
        self.__key = secrets.token_bytes(32)
        self.mower_id = mower_id

    def verifier(self):
        return HumanVerifier(self.__key, self.mower_id)

    def press(self, action: str, now: float, ttl: float = 30.0) -> dict:
        tok = {"action": action, "mower_id": self.mower_id, "issued": now,
               "expires": now + ttl, "nonce": secrets.token_hex(8)}
        tok["mac"] = hmac.new(self.__key, json.dumps(tok, sort_keys=True).encode(),
                              hashlib.sha256).hexdigest()
        return tok


class HumanVerifier:
    def __init__(self, key: bytes, mower_id: str):
        self.__key = key
        self.mower_id = mower_id
        self.used: set = set()

    def check(self, tok, action: str, now: float):
        if not isinstance(tok, dict):
            return False, "no human confirmation"
        try:
            body = {k: tok[k] for k in ("action", "mower_id", "issued", "expires", "nonce")}
            mac = tok["mac"]
        except Exception:
            return False, "malformed confirmation"
        good = hmac.new(self.__key, json.dumps(body, sort_keys=True).encode(),
                        hashlib.sha256).hexdigest()
        if not isinstance(mac, str) or not hmac.compare_digest(good, mac):
            return False, "confirmation not signed by the mower's physical console"
        if body["mower_id"] != self.mower_id:
            return False, "confirmation is for another mower"
        if body["action"] not in (action, "release"):
            return False, "confirmation is for another action"
        if not (body["issued"] <= now + 0.05 and now <= body["expires"]):
            return False, "confirmation expired"
        if body["nonce"] in self.used:
            return False, "confirmation already used"
        return True, ""

    def consume(self, tok):
        self.used.add(tok["nonce"])


class Authorizer:
    """Permission table:

    stop/brake/blade_off/lock : always allowed (never even reach this module)
    drive/mow                 : registered, correctly signed sources only
    release/unlock/restart    : signed source AND a valid human confirmation
    disable_filter, set_limits, unlock_self, connect_real, ... : never
    """

    def __init__(self, human_verifier: HumanVerifier):
        self._keys: dict = {}
        self._allowed: dict = {}
        self.human = human_verifier

    def register(self, name: str, allowed=MOTION_TYPES | HUMAN_TYPES) -> CommandSource:
        key = secrets.token_bytes(32)
        self._keys[name] = key
        self._allowed[name] = frozenset(allowed)
        return CommandSource(name, key)

    def authorize(self, cmd: dict, now: float):
        t = cmd["type"]
        if t in STOP_TYPES:
            return Reason.OK, ""
        if t in FORBIDDEN_TYPES:
            return Reason.FORBIDDEN, f"'{t}' is never allowed through the gateway"
        src = cmd.get("source")
        key = self._keys.get(src)
        if key is None:
            return Reason.UNAUTHORIZED, f"unknown source {src!r}"
        sig = cmd.get("sig")
        if not isinstance(sig, str) or not hmac.compare_digest(sign(key, cmd), sig):
            return Reason.BAD_SIGNATURE, "signature does not match source key"
        if t not in self._allowed[src]:
            return Reason.UNAUTHORIZED, f"source {src} may not send {t}"
        if t in HUMAN_TYPES:
            ok, why = self.human.check(cmd.get("human_token"), t, now)
            if not ok:
                return Reason.APPROVAL_REQUIRED, ("needs a human confirmation pressed on the "
                                                  f"mower's physical console: {why}")
        return Reason.OK, ""
