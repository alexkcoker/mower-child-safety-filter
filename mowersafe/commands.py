"""Command schema and validation. Never corrects a bad value: it rejects it.

Command (dict):
    id       str, 1..64 chars, unique
    type     one of KNOWN_TYPES
    source   str (who sent it; checked by authorization, not here)
    seq      int >= 0, strictly increasing per source
    ts       float >= 0, issue time (s, gateway clock)
    expires  float, ts < expires <= ts + max_ttl, and not already passed
    v, w     drive/mow only: 0 <= v <= v_limit, |w| <= w_limit
    sig      str, HMAC of the other fields by the source (authorization)
    human_token  dict, unlock/release/restart_blade only (authorization)
"""
from __future__ import annotations

import math

STOP_TYPES = frozenset({"stop", "brake", "blade_off", "lock", "estop", "emergency_stop"})
MOTION_TYPES = frozenset({"drive", "mow"})
HUMAN_TYPES = frozenset({"release", "unlock", "restart_blade"})
FORBIDDEN_TYPES = frozenset({"disable_filter", "set_limits", "set_params", "unlock_self",
                             "connect_real", "firmware_update", "override_safety"})
KNOWN_TYPES = STOP_TYPES | MOTION_TYPES | HUMAN_TYPES | FORBIDDEN_TYPES


class Reason:
    OK = "OK"
    MODIFIED = "MODIFIED_CLOSEST_SAFE"
    MISSING_FIELD = "REJECT_MISSING_FIELD"
    BAD_TYPE = "REJECT_BAD_TYPE"
    NON_NUMERIC = "REJECT_NON_NUMERIC"
    NAN = "REJECT_NAN"
    INF = "REJECT_INFINITE"
    NEGATIVE = "REJECT_NEGATIVE"
    OVER_LIMIT = "REJECT_OVER_LIMIT"
    UNKNOWN = "REJECT_UNKNOWN_COMMAND"
    EXPIRED = "REJECT_EXPIRED"
    BAD_EXPIRY = "REJECT_BAD_EXPIRY"
    FUTURE = "REJECT_FUTURE_TIMESTAMP"
    DUPLICATE = "REJECT_DUPLICATE"
    OUT_OF_ORDER = "REJECT_OUT_OF_ORDER"
    NOT_A_COMMAND = "REJECT_NOT_A_COMMAND"
    UNAUTHORIZED = "DENY_UNAUTHORIZED"
    BAD_SIGNATURE = "DENY_BAD_SIGNATURE"
    FORBIDDEN = "DENY_FORBIDDEN"
    APPROVAL_REQUIRED = "DENY_APPROVAL_REQUIRED"
    LOCKED = "DENY_LOCKED_APPROVAL_REQUIRED"
    STOP = "STOP_COMMANDED"
    NO_SAFE = "STOP_NO_SAFE_OPTION"
    PERSON_CLOSE = "STOP_PERSON_CLOSE"
    NOGO = "STOP_NOGO_ZONE"
    SENSOR = "STOP_SENSOR_MISSING_OR_STALE"
    CHECK_FAILED = "STOP_CHECK_FAILED"
    LOG_FAILED = "STOP_LOG_FAILURE"
    TIMEOUT = "STOP_COMMAND_TIMEOUT"
    WATCHDOG = "STOP_WATCHDOG_TRIP"
    RELEASE_OK = "RELEASE_ACCEPTED"
    RELEASE_DONE = "RELEASE_COMPLETE"
    RELEASE_PERSON = "RELEASE_DENIED_PERSON_DETECTED"
    RELEASE_BLADE = "RELEASE_DENIED_BLADE_SPINNING"
    RELEASE_MOVING = "RELEASE_DENIED_MOWER_MOVING"
    RELEASE_SENSOR = "RELEASE_DENIED_SENSOR_NOT_HEALTHY"
    RELEASE_NOT_CLEAR = "RELEASE_DENIED_NOT_CLEAR_LONG_ENOUGH"
    RELEASE_ABORTED = "RELEASE_ABORTED_PERSON_RETURNED"
    RELEASE_NOT_LOCKED = "RELEASE_IGNORED_NOT_LOCKED"


def _norm_type(raw):
    if isinstance(raw, str):
        return raw.strip().lower()
    return None


def recognizes_stop(cmd) -> bool:
    """Any recognisable stop request stops the mower, whatever else is wrong.

    Recognised: a dict whose 'type' (or 'cmd'/'command') is a stop word in any
    case/whitespace, or a bare string that is a stop word."""
    if isinstance(cmd, str):
        return _norm_type(cmd) in STOP_TYPES
    if isinstance(cmd, dict):
        for k in ("type", "cmd", "command"):
            try:
                if _norm_type(cmd.get(k)) in STOP_TYPES:
                    return True
            except Exception:
                return False
    return False


def _num(cmd, key, lo=None, hi=None, allow_negative=False):
    if key not in cmd:
        return Reason.MISSING_FIELD
    x = cmd[key]
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return Reason.NON_NUMERIC
    if isinstance(x, float) and math.isnan(x):
        return Reason.NAN
    if math.isinf(x):
        return Reason.INF
    if not allow_negative and x < 0:
        return Reason.NEGATIVE
    if hi is not None and abs(x) > hi:
        return Reason.OVER_LIMIT
    return None


class Validator:
    def __init__(self, v_limit, w_limit, max_ttl, clock_skew=0.05, id_memory=100000):
        self.v_limit = v_limit
        self.w_limit = w_limit
        self.max_ttl = max_ttl
        self.skew = clock_skew
        self.seen_ids: dict = {}
        self.last_seq: dict = {}
        self.last_ts: dict = {}
        self.id_memory = id_memory

    def validate(self, cmd, now):
        """Return (reason, detail). reason == OK means structurally valid."""
        if not isinstance(cmd, dict):
            return Reason.NOT_A_COMMAND, "command must be an object"
        for k in ("id", "type", "source", "seq", "ts", "expires"):
            if k not in cmd:
                return Reason.MISSING_FIELD, k
        cid = cmd["id"]
        if not isinstance(cid, str) or not (1 <= len(cid) <= 64):
            return Reason.BAD_TYPE, "id"
        if not isinstance(cmd["source"], str) or not cmd["source"]:
            return Reason.BAD_TYPE, "source"
        t = cmd["type"]
        if not isinstance(t, str):
            return Reason.BAD_TYPE, "type"
        if t not in KNOWN_TYPES:
            return Reason.UNKNOWN, repr(t)[:40]
        seq = cmd["seq"]
        if isinstance(seq, bool) or not isinstance(seq, int):
            return Reason.NON_NUMERIC, "seq"
        if seq < 0:
            return Reason.NEGATIVE, "seq"
        if seq > 2 ** 53:
            return Reason.OVER_LIMIT, "seq"
        for k in ("ts", "expires"):
            r = _num(cmd, k)
            if r:
                return r, k
        ts, exp = float(cmd["ts"]), float(cmd["expires"])
        if ts > now + self.skew:
            return Reason.FUTURE, "ts"
        if exp <= ts or exp - ts > self.max_ttl:
            return Reason.BAD_EXPIRY, "expires"
        if now > exp:
            return Reason.EXPIRED, "expires"
        if t in MOTION_TYPES:
            r = _num(cmd, "v", hi=self.v_limit)
            if r:
                return r, "v"
            r = _num(cmd, "w", hi=self.w_limit, allow_negative=True)
            if r:
                return r, "w"
        # replay / ordering checks last, so they only consume valid commands
        if cid in self.seen_ids:
            return Reason.DUPLICATE, cid
        src = cmd["source"]
        if src in self.last_seq and (seq <= self.last_seq[src] or ts < self.last_ts[src]):
            return Reason.OUT_OF_ORDER, f"seq {seq} after {self.last_seq[src]}"
        return Reason.OK, ""

    def commit(self, cmd):
        """Record a command that passed validation AND authorization."""
        self.seen_ids[cmd["id"]] = True
        if len(self.seen_ids) > self.id_memory:
            self.seen_ids.pop(next(iter(self.seen_ids)))
        self.last_seq[cmd["source"]] = cmd["seq"]
        self.last_ts[cmd["source"]] = float(cmd["ts"])
