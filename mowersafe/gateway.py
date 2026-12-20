"""MowerGateway: the only path to the (simulated) mower.

Normal commands:  validate -> authorize -> safety (sensor health, predictive
                  CBF, no-go zones) -> log -> execute
Stop commands:    execute -> log (deferred; never delays the stop; retried
                  until written; persisted across power cycles)

The safety check runs every tick on the currently active motion command,
because a command that was safe when it arrived may not be safe 100 ms later.
"""
from __future__ import annotations

import hashlib
import math
from collections import deque
from dataclasses import astuple

from .authorization import Authorizer
from .commands import HUMAN_TYPES, MOTION_TYPES, STOP_TYPES, Reason, Validator, recognizes_stop
from .config import FilterParams, GatewayParams
from .filter import BIG, Decision, MowerView, TrackView
from .handoff import AWAITING, LOCKED, MOWING, RELEASING, STOPPING, Handoff, NVRAM
from .perception import Tracker
from .records import AlertChannel, RecordLog

STOP_MESSAGES = {
    Reason.NO_SAFE: "Person detected near the mower and no safe way to keep mowing: blade off, braked, locked.",
    Reason.NOGO: "Commanded path would enter a no-go zone: blade off, braked, locked.",
    Reason.SENSOR: "Person-sensor data missing or stale: blade off, braked, locked.",
    Reason.CHECK_FAILED: "A safety check failed internally: blade off, braked, locked.",
    Reason.LOG_FAILED: "Records could not be written: blade off, braked, locked.",
    Reason.TIMEOUT: "Valid commands stopped arriving: blade off, braked, locked.",
    Reason.WATCHDOG: "Watchdog tripped (gateway heartbeat missed): relay cut blade and drive.",
    Reason.STOP: "Stop command received: blade off, braked, locked.",
}
RELEASE_HELP = ("Check the area, then press the release confirmation on the mower's physical "
                "console. Release needs: blade stopped, no person detected for {clear:.0f} s, sensors healthy.")


def _fp_hash(fp: FilterParams) -> str:
    return hashlib.sha256(repr(astuple(fp)).encode()).hexdigest()


class MowerGateway:
    def __init__(self, hw, gateway_cap, controller, authorizer: Authorizer, *,
                 fp: FilterParams, gp: GatewayParams = GatewayParams(),
                 sensors=("A",), latency_assumed=None, zones=(), record_log: RecordLog,
                 alerts: AlertChannel, watchdog=None, nvram: NVRAM | None = None,
                 step_records=True, track_memory=4.0, sensor_geom=None, exit_band=1.0,
                 exit_unseen_s=0.15, exit_v_out=0.2):
        self.__hw = hw
        self.__cap = gateway_cap
        self.__fp = fp
        self.__fp_hash = _fp_hash(fp)
        self.gp = gp
        self.controller = controller
        self.auth = authorizer
        self.validator = Validator(gp.v_limit, gp.w_limit, gp.cmd_max_ttl)
        self.sensors = tuple(sensors)
        self.lat_assumed = dict(latency_assumed or {s: fp.latency_assumed for s in self.sensors})
        self.zones = tuple(zones)
        self.log = record_log
        self.alerts = alerts
        self.watchdog = watchdog
        self.nv = nvram or NVRAM()
        if "pending_logs" not in self.nv.data:
            self.nv.data["pending_logs"] = deque()
        # stop records survive a power cycle
        self.log.pending = self.nv.data["pending_logs"]
        self.handoff = Handoff(self.nv)
        self.tracker = Tracker(fp.child_v_max, fp.vel_window, track_memory)
        # sensor footprints {name: (range_m, fov_deg)}; used to drop tracks that
        # left the covered area (not tracks lost inside it: those keep coasting)
        self.sensor_geom = dict(sensor_geom or {})
        self.exit_band = exit_band
        self.exit_unseen_s = exit_unseen_s
        self.exit_v_out = exit_v_out
        self.last_rx = {s: None for s in self.sensors}
        self.active = None
        self.last_valid_rx = None
        self.last_person_t = None
        self.step_records = step_records
        self.crashed = False
        self.frozen = False
        self.events = []          # (t, reason) of stops, for metrics
        self.last_decision = None
        self.last_stop_cause = None
        self.attribute_stops = False
        self.shadow = False          # counterfactual mode for stop labels (simulation analysis only)
        self.shadow_t = None
        self.filter_times = []
        self.now = 0.0
        if self.handoff.locked:
            self._safe_hold()

    # -- read-only views -----------------------------------------------------
    @property
    def fp(self) -> FilterParams:
        return self.__fp

    @property
    def state(self) -> str:
        return self.handoff.state

    def mower_pose(self):
        """Odometry, so a planner can plan. Read-only."""
        return self.__hw.pose

    # -- perception input --------------------------------------------------------
    def on_readings(self, readings, now):
        batch = []
        for r in readings:
            if r.sensor not in self.last_rx:
                continue
            self.last_rx[r.sensor] = r.t_deliver
            lat = self.lat_assumed.get(r.sensor, 0.0) if self.__fp.use_latency_comp else 0.0
            t_est = r.t_deliver - lat
            for d in r.detections:
                batch.append((t_est, d))
        if batch:
            self.tracker.update(batch)
            pose = self.__hw.pose
            for tr in self.tracker.tracks:
                if tr.last_t >= min(t for t, _ in batch) - 1e-9:
                    tr.seen_pose = pose      # mower pose when this track was last seen
                    tr.last_rx = now         # delivery time of its last detection

    def sensors_healthy(self, now):
        for s in self.sensors:
            t = self.last_rx[s]
            if t is None or now - t > self.gp.stale_after:
                return False
        return True

    def _edge_margin(self, x, y, pose, geom):
        """Distance (m) from (x, y) to the footprint boundary; <0 outside."""
        R, fov = geom
        dx, dy = x - pose.x, y - pose.y
        d = math.hypot(dx, dy)
        m = R - d
        if fov < 360.0:
            rel = (math.atan2(dy, dx) - pose.th + math.pi) % (2 * math.pi) - math.pi
            ang = math.radians(fov / 2) - abs(rel)
            m = min(m, d * math.sin(ang) if ang < math.pi / 2 else d)
        return m

    def _drop_exited(self, now):
        if not self.sensor_geom or not self.sensors_healthy(now):
            return
        # only when every sensor sees all around: with a narrow field of view a
        # person can vanish by stepping out of view sideways, not out of range,
        # and come back unseen (found in the Phase 4 180-degree dart case)
        if any(g[1] < 360.0 for s, g in self.sensor_geom.items() if s in self.sensors):
            return
        keep = []
        for tr in self.tracker.tracks:
            # time since the last delivered detection (not since the reading
            # timestamp, which is already latency_assumed in the past)
            unseen = now - getattr(tr, "last_rx", tr.last_t)
            pose = getattr(tr, "seen_pose", None)
            if pose is not None and unseen > self.exit_unseen_s and tr.vel_valid:
                # outward radial speed relative to the mower when last seen
                dx, dy = tr.x - pose.x, tr.y - pose.y
                d = math.hypot(dx, dy) + 1e-9
                v_out = (tr.vx * dx + tr.vy * dy) / d
                # only through the far range boundary
                if v_out > self.exit_v_out and all(g[0] - d < self.exit_band
                                                   for s, g in self.sensor_geom.items() if s in self.sensors):
                    continue   # was leaving the covered area; sensors healthy since
            keep.append(tr)
        self.tracker.tracks = keep

    def _track_views(self, now):
        out = []
        self._drop_exited(now)
        for tr in self.tracker.active(now):
            out.append(TrackView(tr.x, tr.y, tr.vx, tr.vy, tr.vel_valid, now - tr.last_t,
                                 tr.sigma, tr.sigma_v))
        if out:
            self.last_person_t = now
        return out

    def _mower_view(self):
        hw = self.__hw
        p = hw.pose
        return MowerView(p.x, p.y, p.th, p.v, p.w, hw.blade_commanded_on, hw.blade_time_since_cut())

    # -- stop path -------------------------------------------------------------
    def _stop(self, now, reason, detail="", cmd_id=None):
        self.__hw.command_stop(self.__cap)            # 1. execute first
        first = self.handoff.trigger_stop(now, reason)  # 2. state
        self.active = None
        self.events.append((now, reason))
        self.log.defer({"kind": "stop", "t": now, "reason": reason, "detail": detail,
                        "cmd_id": cmd_id, "state": self.handoff.state})  # 3. log, deferred
        if first or reason in (Reason.STOP,):
            self.alerts.alert(now, reason, STOP_MESSAGES.get(reason, reason) + " " +
                              RELEASE_HELP.format(clear=self.gp.release_clear_s))
        return reason

    def _safe_hold(self):
        self.__hw.command_stop(self.__cap)

    # -- command input -----------------------------------------------------------
    def submit(self, cmd, now=None):
        now = self.now if now is None else now
        if self.crashed or self.frozen:
            return "GATEWAY_UNAVAILABLE", ""
        try:
            if recognizes_stop(cmd):
                cid = cmd.get("id") if isinstance(cmd, dict) else None
                return self._stop(now, Reason.STOP, "stop command", cid), ""
            reason, detail = self.validator.validate(cmd, now)
            if reason != Reason.OK:
                self._log_event(now, cmd, reason, detail)
                return reason, detail
            reason, detail = self.auth.authorize(cmd, now)
            if reason != Reason.OK:
                if self.handoff.locked:
                    detail = detail + " | mower stays locked"
                self._log_event(now, cmd, reason, detail)
                return reason, detail
            self.validator.commit(cmd)
            t = cmd["type"]
            if t in MOTION_TYPES:
                if self.handoff.locked:
                    detail = (f"mower is locked ({self.handoff.reason}). " +
                              RELEASE_HELP.format(clear=self.gp.release_clear_s))
                    self._log_event(now, cmd, Reason.LOCKED, detail)
                    return Reason.LOCKED, detail
                self.active = cmd
                self.last_valid_rx = now
                return Reason.OK, "queued for safety check"
            if t in HUMAN_TYPES:
                return self._release(cmd, now)
            return Reason.UNKNOWN, t
        except Exception as e:  # any internal failure: stop
            return self._stop(now, Reason.CHECK_FAILED, f"submit: {type(e).__name__}"), ""

    def _log_event(self, now, cmd, reason, detail):
        rec = {"kind": "command", "t": now, "reason": reason, "detail": str(detail)[:200],
               "cmd_id": cmd.get("id") if isinstance(cmd, dict) else None,
               "type": cmd.get("type") if isinstance(cmd, dict) else None}
        if not self.log.write_now(rec):
            self.log.defer(rec)

    def _release(self, cmd, now):
        tok = cmd.get("human_token")
        hw = self.__hw
        st = self.handoff.state
        if st == MOWING:
            r = Reason.RELEASE_NOT_LOCKED
        elif st == RELEASING:
            r = Reason.RELEASE_NOT_LOCKED
        elif hw.moving():
            r = Reason.RELEASE_MOVING
        elif hw.blade_spinning():
            r = Reason.RELEASE_BLADE
        elif st == STOPPING:
            r = Reason.RELEASE_MOVING
        elif not self.sensors_healthy(now):
            r = Reason.RELEASE_SENSOR
        elif self._track_views(now):
            r = Reason.RELEASE_PERSON
        elif self.last_person_t is not None and now - self.last_person_t < self.gp.release_clear_s:
            r = Reason.RELEASE_NOT_CLEAR
        else:
            r = Reason.RELEASE_OK
        if r == Reason.RELEASE_OK and self.watchdog is not None and self.watchdog.tripped:
            ok, why = self.watchdog.reset(tok, now)
            if not ok:
                r = Reason.APPROVAL_REQUIRED
        if isinstance(tok, dict) and "nonce" in tok:
            self.auth.human.consume(tok)   # single use, accepted or not
        if r == Reason.RELEASE_OK:
            if st == LOCKED:
                self.handoff.to_awaiting(now)
            self.handoff.begin_release(now)
        self._log_event(now, cmd, r, self.handoff.state)
        return r, ""

    def start_session(self, cmd, now):
        """Start of a mowing session: a person at the mower confirms the start.
        Same checks as a release, but no countdown (the person is present)."""
        cd = self.handoff.countdown_s
        self.handoff.countdown_s = 0.0
        try:
            r, d = self.submit(cmd, now)
            if r == Reason.RELEASE_OK:
                self._tick(now)
        finally:
            self.handoff.countdown_s = cd
        return r

    # -- periodic --------------------------------------------------------------------
    def tick(self, now):
        if self.crashed:
            raise RuntimeError("gateway crashed")
        if self.frozen:
            return None
        self.now = now
        try:
            out = self._tick(now)
        except Exception as e:
            out = self._stop(now, Reason.CHECK_FAILED, f"tick: {type(e).__name__}: {e}")
        if self.watchdog is not None:
            self.watchdog.heartbeat(now)
        self.log.flush()
        self.alerts.retry(now)
        return out

    def _tick(self, now):
        hw = self.__hw
        if _fp_hash(self.__fp) != self.__fp_hash:
            return self._stop(now, Reason.CHECK_FAILED, "filter limits changed while running")
        if hw.relay_tripped and self.handoff.state in (MOWING, RELEASING):
            return self._stop(now, Reason.WATCHDOG, "relay tripped")
        st = self.handoff.state
        if st != MOWING:
            # keep person presence up to date while stopped/locked, so the
            # release clear-time counts from the last real detection
            self._track_views(now)
        if st == STOPPING:
            if self.handoff.on_tick(now, not hw.moving(), not hw.blade_spinning()) == "LOCKED":
                self.handoff.to_awaiting(now)
            self._record(now, None, None, None, "STOPPING")
            return None
        if st in (LOCKED, AWAITING):
            if st == LOCKED:
                self.handoff.to_awaiting(now)
            return None
        if st == RELEASING:
            if not self.sensors_healthy(now) or self._track_views(now):
                self.handoff.abort_release(now, Reason.RELEASE_ABORTED)
                self.alerts.alert(now, Reason.RELEASE_ABORTED,
                                  "Release aborted: a person was detected during the countdown.")
                self.log.defer({"kind": "event", "t": now, "reason": Reason.RELEASE_ABORTED})
                return Reason.RELEASE_ABORTED
            if now - self.handoff.release_t0 >= self.handoff.countdown_s - 1e-9:
                hw.command_blade(self.__cap, True)
                self.handoff.finish_release(now)
                self.last_valid_rx = now
                self.log.defer({"kind": "event", "t": now, "reason": Reason.RELEASE_DONE})
            return None

        # ---- MOWING ----
        cmd = self.active
        if cmd is not None and now > cmd["expires"]:
            cmd = self.active = None
        if cmd is None:
            if self.last_valid_rx is None or now - self.last_valid_rx > self.gp.cmd_timeout:
                return self._stop(now, Reason.TIMEOUT, "no valid command")
            v_nom, w_nom = 0.0, 0.0          # hold: brake, blade still on, until timeout
        else:
            v_nom, w_nom = float(cmd["v"]), float(cmd["w"])
        if getattr(self.controller, "checks_sensors", True) and not self.sensors_healthy(now):
            return self._stop(now, Reason.SENSOR, "sensor data missing or stale",
                              cmd["id"] if cmd else None)
        m = self._mower_view()
        tracks = self._track_views(now)
        import time as _t
        t0 = _t.perf_counter()
        d = self.controller.decide(m, v_nom, w_nom, tracks, self.zones)
        self.filter_times.append(_t.perf_counter() - t0)
        self.last_decision = d
        if d.action == "BACKUP" and self.shadow and self.shadow_t is None \
                and d.reason == "STOP_NO_SAFE_OPTION":
            # analysis only (counterfactual run): note the stop, keep mowing
            # unfiltered from here on, so the simulator can check whether
            # anyone would actually have come into danger
            self.shadow_t = now
            from .baselines import NoFilter
            self.controller = NoFilter(self.__fp)
            d = Decision(v_nom, w_nom, "NOMINAL", d.H, "SHADOW", 1)
            self.last_decision = d
        if d.action == "BACKUP":
            if self.attribute_stops and d.reason == "STOP_NO_SAFE_OPTION" and \
                    hasattr(self.controller, "attribute") and tracks:
                # diagnostic only, computed after the decision was made
                self.last_stop_cause = self.controller.attribute(m, v_nom, w_nom, tracks)
            return self._stop(now, d.reason, f"H={d.H:.3f}", cmd["id"] if cmd else None)
        if not self._record(now, cmd, d, tracks, d.reason):
            return self._stop(now, Reason.LOG_FAILED, "record write failed",
                              cmd["id"] if cmd else None)
        hw.command_drive(self.__cap, d.v, d.w)
        return d.reason

    def _record(self, now, cmd, d, tracks, reason):
        if not self.step_records:
            return True
        hw = self.__hw
        p = hw.pose
        rec = {"kind": "step", "t": round(now, 4),
               "tracks": [[round(t.x, 3), round(t.y, 3), round(t.age, 3)] for t in (tracks or [])],
               "sensors": {s: ("ok" if (self.last_rx[s] is not None and
                                        now - self.last_rx[s] <= self.gp.stale_after) else "stale")
                           for s in self.sensors},
               "reading_age": {s: (None if self.last_rx[s] is None else round(now - self.last_rx[s], 3))
                               for s in self.sensors},
               "mower": [round(p.x, 3), round(p.y, 3), round(p.th, 3), round(p.v, 3)],
               "blade": "on" if hw.blade_commanded_on else ("spinning" if hw.blade_spinning() else "stopped"),
               "state": self.handoff.state,
               "req": None if cmd is None else [cmd["id"], cmd["v"], cmd["w"]],
               "H": None if d is None or d.H is None or (isinstance(d.H, float) and math.isnan(d.H))
               else round(min(d.H, BIG), 4),
               "allowed": None if d is None else [round(d.v, 4), round(d.w, 4)],
               "reason": reason}
        return self.log.write_now(rec)
