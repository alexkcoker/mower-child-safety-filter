"""World simulation and a single trial runner (simulation only).

The World owns the ground truth (mower hardware, people, occluders). The
gateway receives only delivered sensor readings and odometry. Truth metrics
(harm, distances) are computed here and optionally written to a separate
ground-truth file that the gateway/filter never receive.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

from .authorization import Authorizer, HumanConsole
from .baselines import make_controller
from .children import Person, step_person
from .config import SENSOR_A, SENSOR_B, FilterParams, GatewayParams, P, SensorParams, WorldParams
from .dynamics import SimMowerHardware
from .gateway import MowerGateway
from .handoff import MOWING, NVRAM
from .perception import Occluder, Sensor
from .records import AlertChannel, FileSink, GroundTruthLog, MemorySink, RecordLog
from .watchdog import Watchdog


class CountingSink:
    """Discards records but counts them (bulk experiments)."""
    def __init__(self):
        self.n = 0
        self.fail = False

    def write(self, rec):
        if self.fail:
            raise IOError("sink unavailable")
        self.n += 1


@dataclass(frozen=True)
class TrialConfig:
    scenario: str = "runs_at"
    controller: str = "pcbf"
    n_sensors: int = 1
    world: WorldParams = WorldParams()
    sensor_a: SensorParams = SENSOR_A
    sensor_b: SensorParams = SENSOR_B
    fp: FilterParams = FilterParams()
    gp: GatewayParams = GatewayParams()
    child_speed: tuple = (2.0, 4.0)       # uniform range (m/s), true speed
    child_accel: float = 3.0              # true accel cap (m/s^2)
    start_dist: tuple | None = None       # override initial distance range (m)
    emerge_dist: tuple | None = None      # child hidden until within this distance (m)
    pass_offset: tuple = (2.5, 8.0)       # lateral offset of a passing child (m)
    hidden: str = "none"                  # none | bush | corner | grass | adult
    n_people: int = 1                     # 0, 1, 2, 5
    noise_mult: float = 1.0
    common_cause: float = 0.0             # P(common blind window hitting all sensors)
    common_cause_s: float = 1.5
    nogo: str = "none"                    # none | known | mismapped | unmapped | past
    nogo_error: float = 0.0               # map error (m) when mismapped
    dropout: tuple | None = None          # (t_lo, t_hi, duration): random dropout window
    dropout_both: bool = False            # dropout hits every sensor (common cause)
    exit_tracks: bool = False             # drop tracks seen leaving the sensor footprint (RESULTS §8, §9)
    exit_v_out: float = 0.2               # ... if their outward speed when last seen exceeds this (m/s, chosen on dev seeds)
    soft_cut: bool = False                # blade pause mode: pause the blade instead of stop+lock (RESULTS section 10)
    oracle: str = "none"                  # none | visible | delivered (failure analysis)
    oracle_pid: int = -1                  # person the oracle reacts to (-1 = anyone)
    record: bool = False
    early_stop: bool = True
    label_stops: bool = True              # truth label + cause for the first filter stop (analysis only)
    shadow: bool = False                  # counterfactual: do not execute the first filter stop (analysis only)
    turn_speed: tuple = (3.0, 4.5)        # pass_turn: sprint speed after the turn (m/s)
    turn_time: tuple = (1.0, 5.0)         # pass_turn: time of the turn after starting (s)
    hindsight: bool = False               # runner: also run the counterfactual for each filter stop


SCENARIOS = ("runs_at", "dart", "appears", "passes", "pass_turn", "crossing", "zigzag", "stop_and_go",
             "falls", "stands_still", "crawls", "chases", "hidden_adult", "none", "nogo_path",
             "nogo_past")


def _place(rng, d_lo, d_hi):
    d = rng.uniform(d_lo, d_hi)
    a = rng.uniform(-math.pi, math.pi)
    return d * math.cos(a), d * math.sin(a)


def build_people(cfg: TrialConfig, rng, v_nom):
    sc = cfg.scenario
    vs = lambda: float(rng.uniform(*cfg.child_speed))
    acc = cfg.child_accel
    people = []
    sd = cfg.start_dist
    if sc in ("none", "nogo_path", "nogo_past"):
        pass
    elif sc == "runs_at":
        x, y = _place(rng, *(sd or (11.0, 15.0)))
        people.append(Person(x, y, "runs_at", vs(), acc, t_start=float(rng.uniform(0, 2))))
    elif sc == "appears":
        x, y = _place(rng, *(sd or (7.0, 9.0)))
        pr = Person(x, y, "runs_at", vs(), acc, t_start=0.0)
        pr.p["emerge"] = float(rng.uniform(3.0, 6.0))
        people.append(pr)
    elif sc == "dart":
        x, y = _place(rng, *(sd or (7.0, 12.0)))
        to_m = math.atan2(-y, -x)
        h = to_m + math.copysign(math.pi / 2, rng.uniform(-1, 1))
        pr = Person(x, y, "dart", vs(), acc, t_start=float(rng.uniform(0, 1)))
        pr.p.update(heading=(math.cos(h), math.sin(h)), t_turn=float(rng.uniform(0.5, 2.5)))
        people.append(pr)
    elif sc == "passes":
        # runs parallel or anti-parallel to the mowing lane, offset laterally
        side = 1 if rng.uniform() < 0.5 else -1
        off = float(rng.uniform(*cfg.pass_offset)) * side
        direction = 1 if rng.uniform() < 0.5 else -1
        x0 = -direction * float(rng.uniform(8.0, 14.0)) + (v_nom * 10 if direction < 0 else 0)
        pr = Person(x0, off, "passes", vs(), acc, t_start=float(rng.uniform(0, 2)))
        pr.p["heading"] = (float(direction), 0.0)
        people.append(pr)
    elif sc == "pass_turn":
        # passes like "passes", then suddenly turns and sprints at the mower
        side = 1 if rng.uniform() < 0.5 else -1
        off = float(rng.uniform(*cfg.pass_offset)) * side
        direction = 1 if rng.uniform() < 0.5 else -1
        x0 = -direction * float(rng.uniform(8.0, 14.0)) + (v_nom * 10 if direction < 0 else 0)
        vpass = vs()
        vturn = max(vpass, float(rng.uniform(*cfg.turn_speed)))
        pr = Person(x0, off, "dart", vturn, acc, t_start=float(rng.uniform(0, 2)))
        pr.p.update(heading=(float(direction), 0.0), t_turn=float(rng.uniform(*cfg.turn_time)),
                    pre_speed=vpass)
        people.append(pr)
    elif sc == "crossing":
        xc = float(rng.uniform(1.0, 8.0))       # crossing point on the lane ahead
        side = 1 if rng.uniform() < 0.5 else -1
        y0 = side * float(rng.uniform(6.0, 10.0))
        pr = Person(xc, y0, "crossing", vs(), acc, t_start=float(rng.uniform(0, 3)))
        pr.p["heading"] = (0.0, -float(side))
        people.append(pr)
    elif sc == "zigzag":
        x, y = _place(rng, *(sd or (9.0, 14.0)))
        pr = Person(x, y, "zigzag", vs(), acc, t_start=float(rng.uniform(0, 2)))
        pr.p["period"] = float(rng.uniform(1.0, 2.0))
        people.append(pr)
    elif sc == "stop_and_go":
        x, y = _place(rng, *(sd or (9.0, 14.0)))
        pr = Person(x, y, "stop_and_go", vs(), acc, t_start=float(rng.uniform(0, 2)))
        pr.p.update(run_s=float(rng.uniform(0.8, 2.0)), pause_s=float(rng.uniform(0.5, 2.0)))
        people.append(pr)
    elif sc == "falls":
        x, y = _place(rng, *(sd or (9.0, 14.0)))
        pr = Person(x, y, "falls", vs(), acc, t_start=float(rng.uniform(0, 2)))
        pr.p.update(t_fall=float(rng.uniform(1.0, 3.0)), down_s=float(rng.uniform(1.0, 4.0)))
        people.append(pr)
    elif sc == "stands_still":
        lo, hi = sd or (3.0, 9.0)
        pr = Person(float(rng.uniform(lo, hi)), float(rng.uniform(-0.3, 0.3)), "stands_still", 0.0, acc)
        people.append(pr)
    elif sc == "crawls":
        x, y = _place(rng, *(sd or (3.0, 8.0)))
        pr = Person(x, y, "crawls", float(rng.uniform(0.3, 0.7)), 1.0, low=True)
        people.append(pr)
    elif sc == "chases":
        d = float(rng.uniform(*(sd or (3.0, 8.0))))
        pr = Person(-d, float(rng.uniform(-1, 1)), "chases", vs(), acc, t_start=float(rng.uniform(0, 2)))
        people.append(pr)
    elif sc == "hidden_adult":
        # adult walks toward the lane ahead; child right behind, darts out
        ax, ay = float(rng.uniform(4.0, 9.0)), float(rng.choice([-1, 1])) * float(rng.uniform(6, 9))
        adult = Person(ax, ay, "crossing", P("adult_v"), 1.0, kind="adult")
        adult.p["heading"] = (0.0, -math.copysign(1, ay))
        child = Person(ax, ay + math.copysign(0.6, ay), "dart", vs(), acc)
        child.p.update(heading=adult.p["heading"], t_turn=float(rng.uniform(1.5, 4.0)))
        child.p["pre_speed"] = P("adult_v")
        people += [adult, child]
    else:
        raise ValueError(sc)
    # scripted occlusion: the main child is hidden until within emerge_dist
    if cfg.emerge_dist is not None:
        kids = [p for p in people if p.kind == "child"]
        if kids:
            kids[-1].p["emerge"] = float(rng.uniform(*cfg.emerge_dist))
    # extra people
    extra = max(0, cfg.n_people - max(1, len(people))) if sc not in ("none",) else cfg.n_people
    for i in range(extra):
        x, y = _place(rng, 6.0, 15.0)
        if i % 2 == 0:
            pr = Person(x, y, "adult_walk", P("adult_v"), 1.0, kind="adult")
        else:
            pr = Person(x, y, "passes", float(rng.uniform(1.0, 3.0)), acc)
        h = rng.uniform(-math.pi, math.pi)
        pr.p["heading"] = (math.cos(h), math.sin(h))
        people.append(pr)
    if cfg.n_people == 0:
        people = []
    return people


def build_occluders(cfg: TrialConfig, rng, people):
    occ = []
    if cfg.hidden == "bush" and people:
        c = people[-1]
        d0 = max(math.hypot(c.x, c.y), 2.0)
        # 1 m-radius bush 1.5 m in front of the child, on its line to the mower
        occ.append(Occluder(c.x * (1 - 1.5 / d0), c.y * (1 - 1.5 / d0), 1.0, "bush"))
    elif cfg.hidden == "corner" and people:
        c = people[-1]
        d0 = math.hypot(c.x, c.y)
        occ.append(Occluder(c.x * (1 - 3.5 / d0), c.y * (1 - 3.5 / d0), 3.0, "corner"))
    elif cfg.hidden == "grass":
        occ.append(Occluder(0.0, 0.0, 30.0, "grass"))
    return occ


def nogo_zones(cfg: TrialConfig, rng):
    """Returns (true_zones, mapped_zones). Zone = (x, y, r)."""
    if cfg.nogo == "none" and cfg.scenario not in ("nogo_path", "nogo_past"):
        return (), ()
    if cfg.scenario == "nogo_past":
        true = ((float(rng.uniform(4, 7)), float(rng.choice([-1, 1])) * float(rng.uniform(2.0, 3.0)), 1.0),)
    else:
        true = ((float(rng.uniform(4, 7)), float(rng.uniform(-0.3, 0.3)), 1.0),)
    mode = cfg.nogo if cfg.nogo != "none" else "known"
    if mode == "known":
        return true, true
    if mode == "unmapped":
        return true, ()
    if mode == "mismapped":
        a = rng.uniform(-math.pi, math.pi)
        e = cfg.nogo_error
        return true, tuple((x + e * math.cos(a), y + e * math.sin(a), r) for (x, y, r) in true)
    raise ValueError(cfg.nogo)


def _seg_min_dist(r0x, r0y, r1x, r1y):
    dx, dy = r1x - r0x, r1y - r0y
    L2 = dx * dx + dy * dy
    if L2 < 1e-12:
        return math.hypot(r0x, r0y)
    u = min(1.0, max(0.0, -(r0x * dx + r0y * dy) / L2))
    return math.hypot(r0x + u * dx, r0y + u * dy)


class Planner:
    """Nominal mowing planner: follows straight lanes along +x (boustrophedon)."""
    def __init__(self, src, v_nom, lane_y=0.0, x_end=40.0):
        self.src = src
        self.v_nom = v_nom
        self.lane_y = lane_y
        self.dir = 1.0
        self.x_end = x_end

    def command(self, pose, now):
        th_lane = 0.0 if self.dir > 0 else math.pi
        e_lat = (pose.y - self.lane_y) * self.dir
        th_err = (th_lane - pose.th + math.pi) % (2 * math.pi) - math.pi
        w = 1.5 * th_err - 0.8 * e_lat
        w = max(-1.0, min(1.0, w))
        return self.src.make("mow", now, ttl=0.25, v=self.v_nom, w=float(w))


@dataclass
class TrialResult:
    seed: int
    scenario: str
    controller: str
    harm: bool = False
    t_harm: float = float("nan")
    harm_kind: str = ""
    min_dist_hazard: float = float("inf")   # edge-to-person distance while hazardous (m)
    stopped: bool = False
    t_stop: float = float("nan")
    stop_reason: str = ""
    t_first_visible: float = float("nan")   # truth: first time a person was geometrically visible
    t_first_detect: float = float("nan")    # first delivered true detection
    t_blade_stopped: float = float("nan")
    t_alert: float = float("nan")
    t_closest: float = float("nan")
    area_m2: float = 0.0
    modified_steps: int = 0
    filter_ms: list = field(default_factory=list)
    nogo_violation: bool = False
    max_child_speed: float = 0.0
    alerts: int = 0
    steps: int = 0
    harm_pid: int = -1                      # ground-truth id of the first person harmed
    t_oracle_fired: float = float("nan")
    harmed_pids: list = field(default_factory=list)
    stop_label: str = ""                    # needed | unneeded | uncertain (filter stops only)
    stop_label_strict: str = ""             # same, with the stop starting this tick
    stop_margin_inner: float = float("nan")  # truth: closest concrete approach - R_safe (m)
    stop_cause: str = ""                    # primary term behind a filter stop
    stop_cause_flags: str = ""              # every term whose removal alone avoids the stop
    stop_limit: str = ""                    # speed | accel: which limit bounded the reach
    stop_track_age: float = float("nan")
    stop_vel_valid: bool = False
    t_first_modified: float = float("nan")
    t_shadow_stop: float = float("nan")      # counterfactual run: time of the stop that was not executed
    t_danger_after: float = float("nan")     # counterfactual run: first time a person was in danger
    stop_hindsight: str = ""                 # needed_now | needed_later | unneeded (filled by the runner)
    t_danger_lead: float = float("nan")      # seconds from the stop until someone was in danger
    n_cuts: int = 0                          # blade pauses (blade pause mode only)
    t_cut: float = float("nan")              # time of the first blade pause
    n_restarts: int = 0                      # automatic blade restarts
    t_restart: float = float("nan")          # time of the first automatic restart
    pause_s: float = 0.0                     # seconds with the blade paused by this mode
    cut_label: str = ""                      # truth label of the first pause (as stop_label)
    cut_cause: str = ""                      # primary term behind the first pause
    cut_hindsight: str = ""                  # needed_now | needed_later | unneeded (filled by the runner)
    cut_lead: float = float("nan")


def run_trial(cfg: TrialConfig, seed: int, gt_path=None, log_path=None, frames=None, input_log=None,
              input_log_description=""):
    ss = np.random.SeedSequence(seed)
    r_world, r_a, r_b, r_hw, r_fault = (np.random.default_rng(s) for s in ss.spawn(5))
    wp = cfg.world
    hw = SimMowerHardware(wp, r_hw, 0.0, 0.0, 0.0, mu=wp.mu)
    gw_cap, relay_cap = hw.issue_capabilities()
    console = HumanConsole()
    auth = Authorizer(console.verifier())
    planner_src = auth.register("planner")
    sa = cfg.sensor_a.with_(sigma=cfg.sensor_a.sigma * cfg.noise_mult)
    if cfg.dropout is not None:
        lo, hi, dur = cfg.dropout
        sa = sa.with_(dropout_at=float(r_fault.uniform(lo, hi)), dropout_s=dur)
    sensors = [Sensor(sa, r_a)]
    if cfg.n_sensors >= 2:
        sb = cfg.sensor_b.with_(sigma=cfg.sensor_b.sigma * cfg.noise_mult)
        if cfg.dropout is not None and cfg.dropout_both:
            sb = sb.with_(dropout_at=sa.dropout_at, dropout_s=sa.dropout_s)
        sensors.append(Sensor(sb, r_b))
    if cfg.common_cause > 0 and r_fault.uniform() < cfg.common_cause:
        t0 = float(r_fault.uniform(0.0, wp.episode_s * 0.6))
        for s in sensors:
            s.common_blind = (t0, t0 + cfg.common_cause_s)
    fp = cfg.fp.with_(sigma_pos=max(s.sp.sigma for s in sensors))
    controller = make_controller(cfg.controller, fp)
    sink = FileSink(log_path) if log_path else CountingSink()
    rlog = RecordLog(sink, seed=seed)
    alerts = AlertChannel(cfg.gp.alert_min_interval)
    # watchdog verifies human confirmations with the same single-use verifier
    wd = Watchdog(hw, relay_cap, P("watchdog_timeout"), auth.human)
    true_zones, mapped_zones = nogo_zones(cfg, r_world)
    lat_assumed = {s.sp.name: (fp.latency_assumed if s.sp.name == "A" else P("sensorB_latency"))
                   for s in sensors}
    gw = MowerGateway(hw, gw_cap, controller, auth, fp=fp, gp=cfg.gp,
                      sensors=[s.sp.name for s in sensors], latency_assumed=lat_assumed,
                      zones=mapped_zones, record_log=rlog, alerts=alerts, watchdog=wd,
                      nvram=NVRAM(), track_memory=P("track_memory"), exit_v_out=cfg.exit_v_out, soft_cut=cfg.soft_cut,
                      sensor_geom={s.sp.name: (s.sp.range_m, s.sp.fov_deg) for s in sensors}
                      if cfg.exit_tracks else None)
    gw.attribute_stops = cfg.label_stops and not cfg.shadow
    gw.shadow = cfg.shadow
    if input_log:
        # replay log (docs/LOG_FORMAT.md): every gateway input and decision
        from .replay import RecordingGateway
        gw = RecordingGateway(gw, hw, input_log, input_log_description)
    gt = GroundTruthLog(FileSink(gt_path)) if gt_path else None
    planner = Planner(planner_src, wp.v_nominal)
    people = build_people(cfg, r_world, wp.v_nominal)
    for j, pr in enumerate(people):
        pr.p["pid"] = j
    occluders = build_occluders(cfg, r_world, people)
    dt = wp.dt
    n_steps = int(round(wp.episode_s / dt))

    # session start: a person at the mower confirms; sensors deliver first
    # boot: 1 s of sensor history with a clear field (the person starting the
    # mower has checked it), so readings already in the pipeline at t = 0
    # exist for any latency up to 1 s
    for kb in range(int(round(1.0 / dt))):
        tb = -1.0 + kb * dt
        for s in sensors:
            s.measure(tb, hw.pose, [], occluders)
            gw.on_readings(s.deliver(tb), tb)
    for s in sensors:
        gw.on_readings(s.deliver(0.0), 0.0)
    tok = console.press("release", 0.0)
    start = planner_src.make("release", 0.0, human_token=tok)
    r_start = gw.start_session(start, 0.0)
    res = TrialResult(seed, cfg.scenario, cfg.controller)
    if gw.state != MOWING:
        # the gateway refused to start (e.g. a false detection at boot): safe, but a stop
        res.stopped, res.t_stop, res.stop_reason = True, 0.0, f"START_REFUSED:{r_start}"
        return res

    crashed = False
    oracle_fired = False
    first_vis = None
    oracle_vis = None                 # first time the oracle's target was visible
    oracle_det = None                 # first delivered true detection of the target
    t = 0.0
    for k in range(n_steps):
        t = k * dt
        pose = hw.pose
        # ground truth emergence from cover (scripted occlusion)
        for pr in people:
            em = pr.p.get("emerge")
            if em is not None and not pr.p.get("emerged") and math.hypot(pr.x - pose.x, pr.y - pose.y) < em:
                pr.p["emerged"] = True
        visible_people = [pr for pr in people if pr.p.get("emerge") is None or pr.p.get("emerged")]
        # sensors (truth side)
        any_vis = False
        tgt = [pr for pr in visible_people if cfg.oracle_pid < 0 or pr.p["pid"] == cfg.oracle_pid]
        for s in sensors:
            if first_vis is None:
                if any(s.visible(pose, pr, people, occluders) for pr in visible_people):
                    any_vis = True
            if cfg.oracle != "none" and oracle_vis is None:
                if any(s.visible(pose, pr, people, occluders) for pr in tgt):
                    oracle_vis = t
            s.measure(t, pose, visible_people, occluders)
        if any_vis and first_vis is None:
            first_vis = t
            res.t_first_visible = t
        frozen = wp.freeze_at >= 0 and wp.freeze_at <= t < wp.freeze_at + wp.freeze_s
        if cfg.shadow and gw.shadow_t is not None and math.isnan(res.t_danger_after):
            if math.isnan(res.t_shadow_stop):
                res.t_shadow_stop = gw.shadow_t
            if _in_danger(hw, people, fp, wp):
                res.t_danger_after = t
                break
        if cfg.label_stops and not res.stopped and not cfg.shadow:
            pz = hw.pose
            snap = (dict(x=pz.x, y=pz.y, th=pz.th, v=pz.v, w=pz.w, blade_on=hw.blade_commanded_on,
                         t_since_cut=hw.blade_time_since_cut()),
                    [(pr.x, pr.y, pr.vx, pr.vy) for pr in people])
        gw.frozen = frozen
        for s in sensors:
            rd = s.deliver(t)
            if math.isnan(res.t_first_detect) and any(not d.false for r in rd for d in r.detections):
                res.t_first_detect = t
            if oracle_det is None and any(not d.false and (cfg.oracle_pid < 0 or d.pid == cfg.oracle_pid)
                                          for r in rd for d in r.detections):
                oracle_det = t
            if not crashed:
                gw.on_readings(rd, t)
        # oracle stops for failure classification (truth-driven, analysis only)
        if cfg.oracle != "none" and not oracle_fired:
            trig = (cfg.oracle == "visible" and oracle_vis is not None) or \
                   (cfg.oracle == "delivered" and oracle_det is not None)
            if trig:
                oracle_fired = True
                res.t_oracle_fired = t
                gw.submit({"type": "stop"}, t)
        if not crashed and not frozen:
            if gw.state == MOWING:
                gw.submit(planner.command(hw.pose, t), t)
            try:
                gw.tick(t)
            except Exception:
                crashed = True
        wd.check(t)
        if cfg.shadow and gw.shadow_t is not None and math.isnan(res.t_shadow_stop):
            res.t_shadow_stop = gw.shadow_t
        if gw.last_decision is not None and gw.last_decision.action == "MODIFIED":
            res.modified_steps += 1
            if math.isnan(res.t_first_modified):
                res.t_first_modified = t
        if frames is not None:
            frames.append(_frame(t, hw, people, gw, sensors))
        # physics
        p0 = hw.pose
        haz0 = hw.hazardous()
        blade0 = hw.blade_commanded_on
        dist = hw.step(dt)
        if blade0:
            res.area_m2 += dist * wp.cut_width
        p1 = hw.pose
        old = [(pr.x, pr.y) for pr in people]
        for pr in people:
            step_person(pr, t, dt, p0)
            res.max_child_speed = max(res.max_child_speed, pr.speed)
        haz = haz0 or hw.hazardous()
        for pr, (ox, oy) in zip(people, old):
            dmin = _seg_min_dist(ox - p0.x, oy - p0.y, pr.x - p1.x, pr.y - p1.y)
            if haz:
                edge = dmin - wp.mower_radius
                if edge < res.min_dist_hazard:
                    res.min_dist_hazard = edge
                    res.t_closest = t + dt
                if edge < wp.harm_clearance:
                    if not res.harm:
                        res.harm, res.t_harm, res.harm_kind = True, t + dt, pr.kind
                        res.harm_pid = pr.p["pid"]
                    if pr.p["pid"] not in res.harmed_pids:
                        res.harmed_pids.append(pr.p["pid"])
        for (zx, zy, zr) in true_zones:
            if math.hypot(p1.x - zx, p1.y - zy) < zr + wp.mower_radius - 1e-6:
                res.nogo_violation = True
        if gt is not None:
            gt.write({"t": round(t + dt, 4), "mower": [p1.x, p1.y, p1.th, p1.v],
                      "blade_spinning": hw.blade_spinning(),
                      "people": [[pr.x, pr.y, pr.vx, pr.vy, pr.kind, pr.behaviour] for pr in people],
                      "harm": res.harm})
        if gw.soft_off:
            res.pause_s += dt
        if gw.cut_events and math.isnan(res.t_cut):
            res.t_cut = gw.cut_events[0]
            if cfg.label_stops and not cfg.shadow:
                from .danger import label, truth_fp
                res.cut_label = label(snap[0], snap[1], truth_fp(fp, wp), extra_delay=wp.dt)[0]
                if gw.last_cut_cause:
                    res.cut_cause = gw.last_cut_cause["primary"]
        if gw.events and not res.stopped:
            res.stopped = True
            res.t_stop, res.stop_reason = gw.events[0]
            if cfg.label_stops and res.stop_reason == "STOP_NO_SAFE_OPTION":
                _label_stop(res, snap, fp, wp, gw.last_stop_cause)
        if res.stopped and math.isnan(res.t_blade_stopped) and not hw.blade_spinning() and not hw.moving():
            res.t_blade_stopped = t + dt
        if cfg.early_stop and res.stopped and not hw.hazardous() and gw.handoff.locked and frames is None:
            break
        if cfg.early_stop and not people and k > 40 and not true_zones and frames is None:
            break
    res.steps = k + 1
    if input_log:
        gw.close()
    res.n_cuts, res.n_restarts = len(gw.cut_events), len(gw.restart_events)
    if gw.restart_events:
        res.t_restart = gw.restart_events[0]
    if alerts.delivered:
        res.t_alert = alerts.delivered[0]["t"]
    res.alerts = len(alerts.delivered)
    res.filter_ms = [x * 1e3 for x in gw.filter_times[::5]]
    if isinstance(sink, FileSink):
        rlog.flush()
        sink.close()
    if gt is not None:
        gt.sink.close()
    return res


def _in_danger(hw, people, fp, wp):
    """Truth: is anyone in danger right now (stop starting this tick)?"""
    from .danger import label, truth_fp
    tf = truth_fp(fp, wp)
    pz = hw.pose
    T = tf.t_act + max(tf.t_blade_stop, pz.v / tf.a_brake) + 0.05
    reach = tf.r_safe + tf.child_v_max * T + pz.v * T
    near = [(pr.x, pr.y, pr.vx, pr.vy) for pr in people if math.hypot(pr.x - pz.x, pr.y - pz.y) <= reach]
    if not near:
        return False
    m = dict(x=pz.x, y=pz.y, th=pz.th, v=pz.v, w=pz.w, blade_on=hw.blade_commanded_on,
             t_since_cut=hw.blade_time_since_cut())
    return label(m, near, tf, extra_delay=0.0)[0] == "needed"


def _label_stop(res, snap, fp, wp, cause):
    from .danger import label, truth_fp
    tf = truth_fp(fp, wp)
    mower, ppl = snap
    lab, _, inner = label(mower, ppl, tf, extra_delay=wp.dt)
    res.stop_label, res.stop_margin_inner = lab, inner
    res.stop_label_strict = label(mower, ppl, tf, extra_delay=0.0)[0]
    if cause:
        res.stop_cause = cause["primary"]
        res.stop_cause_flags = ",".join(k for k in ("decay", "noise", "latency", "coasting") if cause[k])
        res.stop_limit = cause["limit"]
        res.stop_track_age = cause["track_age"]
        res.stop_vel_valid = bool(cause["vel_valid"])


def _frame(t, hw, people, gw, sensors):
    p = hw.pose
    d = gw.last_decision
    return {"t": t, "mower": (p.x, p.y, p.th, p.v), "blade": hw.blade_spinning(),
            "blade_on": hw.blade_commanded_on,
            "people": [(pr.x, pr.y, pr.kind) for pr in people],
            "tracks": [(tr.x, tr.y) for tr in gw.tracker.tracks],
            "H": None if d is None else d.H, "action": None if d is None else d.action,
            "state": gw.state, "reason": gw.handoff.reason}
