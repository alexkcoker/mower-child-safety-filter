"""A small full-stack rig (hardware + sensors + gateway + watchdog) for tests and demos."""
import math

import numpy as np

from mowersafe.authorization import Authorizer, HumanConsole
from mowersafe.baselines import make_controller
from mowersafe.children import Person, step_person
from mowersafe.config import SENSOR_A, SENSOR_B, FilterParams, GatewayParams, P, WorldParams
from mowersafe.dynamics import SimMowerHardware
from mowersafe.gateway import MowerGateway
from mowersafe.handoff import NVRAM
from mowersafe.perception import Sensor
from mowersafe.records import AlertChannel, MemorySink, RecordLog
from mowersafe.sim import Planner
from mowersafe.watchdog import Watchdog


class Rig:
    def __init__(self, controller="pcbf", n_sensors=1, zones=(), sensor_a=SENSOR_A, seed=0,
                 nvram=None, hw=None, caps=None, people=None, gp=GatewayParams(), wp=WorldParams()):
        self.rng = np.random.default_rng(seed)
        self.wp = wp
        if hw is None:
            hw = SimMowerHardware(wp, np.random.default_rng(seed))
            caps = hw.issue_capabilities()
        self.hw = hw
        self.gw_cap, self.relay_cap = caps
        self.console = HumanConsole()
        self.auth = Authorizer(self.console.verifier())
        self.planner_src = self.auth.register("planner")
        self.fp = FilterParams()
        self.sensors = [Sensor(sensor_a, np.random.default_rng(seed + 1))]
        if n_sensors > 1:
            self.sensors.append(Sensor(SENSOR_B, np.random.default_rng(seed + 2)))
        self.sink = MemorySink()
        self.log = RecordLog(self.sink, seed=seed)
        self.alerts = AlertChannel(gp.alert_min_interval)
        self.wd = Watchdog(hw, self.relay_cap, P("watchdog_timeout"), self.auth.human)
        self.nv = nvram or NVRAM()
        self.gw = MowerGateway(hw, self.gw_cap, make_controller(controller, self.fp), self.auth,
                               fp=self.fp, gp=gp, sensors=[s.sp.name for s in self.sensors],
                               latency_assumed={s.sp.name: s.sp.latency for s in self.sensors},
                               zones=zones, record_log=self.log, alerts=self.alerts,
                               watchdog=self.wd, nvram=self.nv)
        self.planner = Planner(self.planner_src, wp.v_nominal)
        self.people = people if people is not None else []
        self.t = 0.0
        self.gateway_alive = True

    def sense(self):
        for s in self.sensors:
            s.measure(self.t, self.hw.pose, self.people, [])
            self.gw.on_readings(s.deliver(self.t), self.t)

    def start(self):
        for _ in range(int(0.3 / 0.05)):
            self.sense()
            self.wd.check(self.t)
            self.t += 0.05
        tok = self.console.press("release", self.t)
        cmd = self.planner_src.make("release", self.t, human_token=tok)
        return self.gw.start_session(cmd, self.t)

    def release(self, tok=None):
        tok = tok or self.console.press("release", self.t)
        cmd = self.planner_src.make("release", self.t, human_token=tok)
        return self.gw.submit(cmd, self.t)

    def step(self, drive=True, tick=True, sense=True):
        if sense:
            self.sense()
        if drive and tick:
            self.gw.submit(self.planner.command(self.hw.pose, self.t), self.t)
        if tick and self.gateway_alive:
            try:
                self.gw.tick(self.t)
            except Exception:
                self.gateway_alive = False
        self.wd.check(self.t)
        p0 = self.hw.pose
        self.hw.step(0.05)
        for pr in self.people:
            step_person(pr, self.t, 0.05, p0)
        self.t += 0.05

    def run(self, seconds, **kw):
        for _ in range(int(round(seconds / 0.05))):
            self.step(**kw)

    def min_person_dist(self):
        p = self.hw.pose
        return min((math.hypot(pr.x - p.x, pr.y - p.y) for pr in self.people), default=math.inf)
