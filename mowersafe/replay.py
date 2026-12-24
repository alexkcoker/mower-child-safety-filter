"""Record and replay gateway logs (format: docs/LOG_FORMAT.md). Simulation only.

A log holds everything that goes *into* the gateway (sensor readings,
commands, human confirmations, the mower state reported by its hardware)
and what the gateway decided at each tick. ``replay`` feeds the inputs to a
fresh MowerGateway and filter and checks, decision by decision, that the
outputs match. Another team can write the same JSON Lines from their own
device and replay them through this gateway.

    mowersafe replay examples/logs/stop.jsonl
"""
from __future__ import annotations

import argparse
import json
import math
import secrets
from dataclasses import asdict, fields

from .authorization import Authorizer, HumanConsole, sign
from .baselines import make_controller
from .config import FilterParams, GatewayParams
from .gateway import MowerGateway
from .handoff import NVRAM
from .perception import Detection, Reading
from .records import AlertChannel, MemorySink, RecordLog

FORMAT, VERSION = "mowersafe-log", 1


def _r(x):
    """Floats are written at full precision (JSON round-trips them exactly);
    NaN and infinity as strings."""
    if isinstance(x, float):
        if math.isnan(x):
            return "nan"
        if math.isinf(x):
            return "inf" if x > 0 else "-inf"
    return x


def _f(x):
    if isinstance(x, str) and x in ("nan", "inf", "-inf"):
        return float(x)
    return x


# ------------------------------------------------------------------ recording
class RecordingGateway:
    """Wraps a MowerGateway; writes every input and every tick's decision."""

    def __init__(self, gw, hw, path, description="", auth_names=("planner",)):
        object.__setattr__(self, "_gw", gw)
        object.__setattr__(self, "_hw", hw)
        object.__setattr__(self, "_f", open(path, "w"))
        object.__setattr__(self, "_last_plant", None)
        object.__setattr__(self, "_auth_names", set(auth_names))
        object.__setattr__(self, "_human_tokens", {})
        object.__setattr__(self, "_acts", [])
        self._w({"type": "header", "format": FORMAT, "version": VERSION, "description": description,
                 "controller": gw.controller.name, "filter": {k: _r(v) for k, v in asdict(gw.fp).items()},
                 "gateway": {k: _r(v) for k, v in asdict(gw.gp).items()},
                 "sensors": [{"name": s, "latency_assumed": gw.lat_assumed.get(s, 0.0),
                              **({"range_m": gw.sensor_geom[s][0], "fov_deg": gw.sensor_geom[s][1]}
                                 if s in (gw.sensor_geom or {}) else {})} for s in gw.sensors],
                 "zones": [list(z) for z in gw.zones], "soft_cut": gw.soft_cut,
                 "track_memory": gw.tracker.memory, "exit": [gw.exit_band, gw.exit_unseen_s, gw.exit_v_out]})
        # actuator commands issued by the gateway, for comparison
        for name in ("command_drive", "command_blade", "command_stop"):
            orig = getattr(hw, name)

            def wrap(*a, _o=orig, _n=name):
                self._acts.append([_n.replace("command_", "")] + [_r(x) for x in a[1:]])
                return _o(*a)
            setattr(hw, name, wrap)

    def __getattr__(self, k):
        return getattr(self._gw, k)

    def __setattr__(self, k, v):
        setattr(self._gw, k, v)

    def _w(self, rec):
        self._f.write(json.dumps(rec, separators=(",", ":")) + "\n")

    def _plant(self, t):
        hw = self._hw
        p = hw.pose
        st = [_r(p.x), _r(p.y), _r(p.th), _r(p.v), _r(p.w), bool(hw.blade_commanded_on),
              _r(hw.blade_time_since_cut()), bool(hw.blade_spinning()), bool(hw.relay_tripped)]
        if st != self._last_plant:
            object.__setattr__(self, "_last_plant", st)
            self._w({"type": "plant", "t": _r(t), "pose": st[:5], "blade_on": st[5], "t_since_cut": st[6],
                     "blade_spinning": st[7], "relay_tripped": st[8]})

    def note_human(self, tok, kind):
        """The rig/scenario tells the recorder how a human token was made."""
        self._human_tokens[id(tok)] = kind

    def _cmd_rec(self, cmd):
        if not isinstance(cmd, dict):
            return {"raw": repr(cmd)[:200]}
        c = {k: _r(v) for k, v in cmd.items() if k not in ("sig", "human_token")}
        src = cmd.get("source")
        sig = cmd.get("sig")
        if sig is None:
            auth = "none"
        elif src in self._auth_names and src in self._gw.auth._keys and \
                sign(self._gw.auth._keys[src], cmd) == sig:
            auth = src
        else:
            auth = "forged"
        rec = {"cmd": c, "auth": auth}
        if "human_token" in cmd:
            tok = cmd["human_token"]
            rec["human"] = self._human_tokens.get(id(tok), "valid" if isinstance(tok, dict) and "mac" in tok
                                                  else "invalid")
        return rec

    def on_readings(self, readings, now):
        self._plant(now)
        for r in readings:
            self._w({"type": "reading", "t": _r(now), "sensor": r.sensor, "t_deliver": _r(r.t_deliver),
                     "stamp": _r(getattr(r, "stamp", float("nan"))),
                     "detections": [[_r(d.x), _r(d.y), _r(d.sigma)] for d in r.detections]})
        return self._gw.on_readings(readings, now)

    def submit(self, cmd, now=None):
        rec = {"type": "command", "t": _r(now if now is not None else self._gw.now), **self._cmd_rec(cmd)}
        out = self._gw.submit(cmd, now)
        rec["expect"] = list(out) if isinstance(out, tuple) else [out, ""]
        rec["expect"] = [rec["expect"][0], ""]
        self._w(rec)
        return out

    def start_session(self, cmd, now):
        self._plant(now)
        rec = {"type": "start", "t": _r(now), **self._cmd_rec(cmd)}
        out = self._gw.start_session(cmd, now)
        rec["expect"] = [out, self._gw.state]
        self._w(rec)
        return out

    def tick(self, now):
        self._plant(now)
        self._acts.clear()
        out = self._gw.tick(now)
        d = self._gw.last_decision
        self._w({"type": "tick", "t": _r(now),
                 "expect": {"ret": out, "state": self._gw.state,
                            "acts": list(self._acts)}})
        self._acts.clear()
        return out

    def close(self):
        self._f.close()


# ------------------------------------------------------------------ replay
class ReplayHardware:
    """Stands in for the mower: reports the recorded state, records commands."""

    def __init__(self):
        self.acts = []
        self.x = self.y = self.th = self.v = self.w = 0.0
        self.blade_on = False
        self.tsc = float("inf")
        self.spinning = False
        self.relay = False
        self.t = 0.0

    def set(self, rec):
        self.x, self.y, self.th, self.v, self.w = (float(_f(v)) for v in rec["pose"])
        self.blade_on = bool(rec["blade_on"])
        self.tsc = float(_f(rec["t_since_cut"]))
        self.spinning = bool(rec["blade_spinning"])
        self.relay = bool(rec.get("relay_tripped", False))

    @property
    def pose(self):
        from .dynamics import MowerPose
        return MowerPose(self.x, self.y, self.th, self.v, self.w)

    @property
    def relay_tripped(self):
        return self.relay

    @property
    def blade_commanded_on(self):
        return self.blade_on

    def blade_spinning(self, t=None):
        return self.spinning

    def blade_time_since_cut(self):
        return self.tsc

    def moving(self):
        return abs(self.v) > 1e-3

    def hazardous(self):
        return self.moving() or self.spinning

    def command_drive(self, cap, v, w):
        self.acts.append(["drive", _r(float(v)), _r(float(w))])

    def command_blade(self, cap, on):
        self.acts.append(["blade", bool(on)])

    def command_stop(self, cap):
        self.acts.append(["stop"])


def _build(header):
    fp = FilterParams(**{f.name: _f(header["filter"][f.name]) for f in fields(FilterParams)
                         if f.name in header["filter"]})
    gp = GatewayParams(**{f.name: _f(header["gateway"][f.name]) for f in fields(GatewayParams)
                          if f.name in header["gateway"]})
    hw = ReplayHardware()
    console = HumanConsole()
    auth = Authorizer(console.verifier())
    srcs = {"planner": auth.register("planner")}
    sens = header["sensors"]
    geom = {s["name"]: (s["range_m"], s["fov_deg"]) for s in sens if "range_m" in s}
    eb, eu, ev = header.get("exit", [1.0, 0.15, 0.2])
    gw = MowerGateway(hw, object(), make_controller(header["controller"], fp), auth, fp=fp, gp=gp,
                      sensors=[s["name"] for s in sens],
                      latency_assumed={s["name"]: s["latency_assumed"] for s in sens},
                      zones=[tuple(z) for z in header.get("zones", [])], record_log=RecordLog(MemorySink()),
                      alerts=AlertChannel(gp.alert_min_interval), watchdog=None, nvram=NVRAM(),
                      track_memory=header.get("track_memory", 4.0), sensor_geom=geom or None,
                      exit_band=eb, exit_unseen_s=eu, exit_v_out=ev, soft_cut=header.get("soft_cut", False))
    return gw, hw, console, srcs


def _command(rec, srcs, console):
    if "raw" in rec:
        return rec["raw"]
    cmd = {k: _f(v) for k, v in rec["cmd"].items()}
    if "human" in rec:
        kind = rec["human"]
        if kind == "valid":
            tok = console.press("release", float(cmd.get("ts", 0.0)))
            _command.last_token = tok
            cmd["human_token"] = tok
        elif kind == "reused":
            cmd["human_token"] = getattr(_command, "last_token", None)
        elif kind == "forged":
            cmd["human_token"] = {"action": "release", "t": cmd.get("ts", 0.0), "mower": "sim-mower-1",
                                  "nonce": "forged", "mac": "0" * 64}
        elif kind != "missing":
            cmd["human_token"] = None
    auth = rec.get("auth", "none")
    if auth in srcs:
        cmd["source"] = auth
        body = dict(cmd)
        cmd["sig"] = sign(srcs[auth]._key, body)
    elif auth == "forged":
        cmd["sig"] = "0" * 64
    return cmd


def replay(path, verbose=False):
    """Returns (n_checked, mismatches, decisions)."""
    lines = [json.loads(x) for x in open(path) if x.strip()]
    if not lines or lines[0].get("type") != "header" or lines[0].get("format") != FORMAT:
        raise ValueError(f"{path}: not a {FORMAT} file (first line must be the header)")
    if lines[0].get("version") != VERSION:
        raise ValueError(f"{path}: unsupported version {lines[0].get('version')}")
    gw, hw, console, srcs = _build(lines[0])
    n, bad, decisions = 0, [], []
    pending = []
    for i, rec in enumerate(lines[1:], start=2):
        ty = rec["type"]
        t = float(_f(rec.get("t", 0.0)))
        if ty == "plant":
            hw.set(rec)
        elif ty == "reading":
            pending.append(Reading(rec["sensor"], float(_f(rec["t_deliver"])), float("nan"),
                                   [Detection(float(_f(x)), float(_f(y)), float(_f(s)), rec["sensor"])
                                    for x, y, s in rec["detections"]], float(_f(rec.get("stamp", "nan")))))
            nxt = lines[i] if i < len(lines) else None
            if nxt is None or nxt["type"] != "reading" or float(_f(nxt.get("t", 0))) != t:
                gw.on_readings(pending, t)
                pending = []
        elif ty in ("command", "start"):
            cmd = _command(rec, srcs, console)
            if ty == "start":
                got = [gw.start_session(cmd, t), gw.state]
            else:
                out = gw.submit(cmd, t)
                got = [out[0] if isinstance(out, tuple) else out, ""]
            if "expect" in rec:
                n += 1
                ok = got == rec["expect"]
                decisions.append((t, ty, got[0], ok))
                if not ok:
                    bad.append((i, t, ty, rec["expect"], got))
        elif ty == "tick":
            hw.acts = []
            gw.now = t
            out = gw.tick(t)
            got = {"ret": out, "state": gw.state, "acts": hw.acts}
            if "expect" in rec:
                n += 1
                exp = rec["expect"]
                ok = all(got[k] == exp[k] for k in exp)
                decisions.append((t, "tick", f"{out} [{gw.state}]", ok))
                if not ok:
                    bad.append((i, t, "tick", exp, got))
        if verbose and ty in ("tick", "command", "start") and decisions and decisions[-1][0] == t:
            d = decisions[-1]
            key = (d[1], d[2])
            if key != getattr(replay, "_last", None) and d[2].split(" ")[0] not in ("OK", "None"):
                print(f"  t={t:7.2f}  {d[1]:7s} {d[2]}  {'match' if d[3] else 'MISMATCH'}")
            replay._last = key
    return n, bad, decisions


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mowersafe replay")
    ap.add_argument("log")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args(argv)
    hdr = json.loads(open(a.log).readline())
    print(f"Replaying {a.log}: {hdr.get('description', '')}")
    n, bad, dec = replay(a.log, verbose=True)
    from collections import Counter
    c = Counter(d[2].split(" ")[0] for d in dec)
    print("Decisions: " + ", ".join(f"{k} x{v}" for k, v in sorted(c.items(), key=lambda kv: -kv[1])))
    print(f"{n - len(bad)} of {n} recorded decisions reproduced by this gateway and filter.")
    for b in bad[:10]:
        print(f"  MISMATCH line {b[0]} t={b[1]} {b[2]}: recorded {b[3]} replayed {b[4]}")
    return 0 if not bad else 1
