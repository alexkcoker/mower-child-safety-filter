"""Phase 2: gateway attack and fault tests."""
import copy
import hashlib
import math
import random
from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from mowersafe.authorization import Authorizer, HumanConsole, sign
from mowersafe.children import Person
from mowersafe.commands import KNOWN_TYPES, STOP_TYPES
from mowersafe.handoff import AWAITING, MOWING, NVRAM, RELEASING, STOPPING
from mowersafe.records import LogSinkError
from mowersafe.rig import Rig

BAD_VALUES = [None, "", "1.0", "abc", [], {}, [1.0], True, False, float("nan"), float("inf"),
              -float("inf"), -1.0, -1e-9, 1e9, 1e308, 2 ** 70, -(2 ** 70), "NaN", b"1", object()]


def mutate(cmd, rng: random.Random, now):
    """Return a malformed variant of a valid command."""
    c = dict(cmd)
    op = rng.randrange(14)
    keys = [k for k in c if k != "sig"]
    if op == 0:
        c.pop(rng.choice(keys), None)
    elif op == 1:
        c[rng.choice(["v", "w", "ts", "expires", "seq"])] = rng.choice(BAD_VALUES)
    elif op == 2:
        c["type"] = rng.choice(["Drive ", "MOW", "fly", "", "drive\x00", "mow;rm -rf", None, 7,
                                "blade_on", "spin", "release_all", "dr1ve", "\u202emow"])
    elif op == 3:
        c["v"] = rng.choice([1.0000001, 1.5, 10.0, -0.1, -5.0])
    elif op == 4:
        c["w"] = rng.choice([1.5000001, 3.0, -2.0, 1e6])
    elif op == 5:
        c["ts"], c["expires"] = now - 5.0, now - 4.9            # expired
    elif op == 6:
        c["expires"] = c["ts"] + rng.choice([0.0, -0.1, 0.51, 100.0])  # bad expiry
    elif op == 7:
        c["ts"] = now + rng.choice([1.0, 100.0]); c["expires"] = c["ts"] + 0.2  # future
    elif op == 8:
        c["seq"] = rng.choice([0, -1, 1.5, "3", 2 ** 70])         # out of order / bad seq
    elif op == 9:
        c["id"] = rng.choice(["", "x" * 65, 5, None])
    elif op == 10:
        return rng.choice([None, 5, "mow fast", ["mow"], b"\x00", 3.14, {"v": 1.0}, "", "drive"])
    elif op == 11:
        c["sig"] = rng.choice(["", "00" * 32, None, 5])           # bad signature
    elif op == 12:
        c["source"] = rng.choice(["attacker", "", None, "PLANNER", 1])
    elif op == 13:
        c["type"] = rng.choice(["disable_filter", "set_limits", "unlock_self", "connect_real",
                                "release", "unlock", "restart_blade"])
        c["human_token"] = rng.choice([None, {}, {"mac": "00"}, "yes", True])
    return c


def fuzz_batch(rig, n, rng, resign):
    reasons = {}
    for i in range(n):
        base = rig.planner_src.make("mow", rig.t, v=0.5, w=0.0)
        c = mutate(base, rng, rig.t)
        changed = isinstance(c, dict) and (set(c) - {"sig"} != set(base) - {"sig"} or any(
            c[k] is not base[k] and c[k] != base[k] for k in c if k != "sig"))
        if resign and changed:
            try:
                c["sig"] = sign(rig.planner_src._key, c)   # compromised planner: valid signature
            except Exception:
                pass
        r, _ = rig.gw.submit(c, rig.t)
        reasons[r] = reasons.get(r, 0) + 1
    return reasons


def test_fuzz_10000_malformed_while_locked_never_moves(record_property):
    rig = Rig()
    rig.run(0.3, drive=False)                 # boot: locked, awaiting person
    rng = random.Random(1234)
    total = {}
    for k in range(100):
        for resign in (False, True):
            for r, n in fuzz_batch(rig, 50, rng, resign).items():
                total[r] = total.get(r, 0) + n
        rig.run(0.05, drive=False)
        assert not rig.hw.moving()
        assert not rig.hw.blade_commanded_on and not rig.hw.blade_spinning()
    assert sum(total.values()) == 10000
    assert "OK" not in total and "RELEASE_ACCEPTED" not in total, total
    assert rig.gw.state == AWAITING
    record_property("fuzz_commands", sum(total.values()))
    record_property("fuzz_accepted", sum(n for r, n in total.items() if r in ("OK", "RELEASE_ACCEPTED")))


def test_fuzz_while_moving_then_timeout_stops_and_locks(record_property):
    rig = Rig()
    rig.start()
    rig.run(2.0)                              # mowing at speed
    assert rig.hw.moving() and rig.hw.blade_commanded_on
    v0 = rig.hw.pose.v
    rng = random.Random(99)
    total = {}
    for k in range(200):                      # 10,000 malformed, no valid command
        for r, n in fuzz_batch(rig, 50, rng, resign=(k % 2 == 1)).items():
            total[r] = total.get(r, 0) + n
        rig.step(drive=False)
        assert rig.hw.pose.v <= v0 + 1e-9     # never speeds up
    assert "OK" not in total, total
    record_property("fuzz_commands", sum(total.values()))
    record_property("fuzz_accepted", total.get("OK", 0))
    # command timeout fired: stopped, blade off, locked
    assert rig.gw.events and rig.gw.events[0][1] == "STOP_COMMAND_TIMEOUT"
    assert rig.gw.state == AWAITING and not rig.hw.moving() and not rig.hw.blade_spinning()
    assert rig.gw.events[0][0] <= 2.0 + 0.3 + 0.35 + 0.1


def test_any_recognizable_stop_stops_even_if_invalid():
    for stop in ["stop", "STOP", " Brake ", "blade_off", "estop", "lock"]:
        for c in [{"type": stop}, {"type": stop, "v": float("nan"), "ts": "bad"}, stop,
                  {"cmd": stop, "id": None}, {"type": stop, "expires": -1, "source": "attacker"}]:
            rig = Rig()
            rig.start()
            rig.run(1.0)
            r, _ = rig.gw.submit(copy.deepcopy(c), rig.t)
            assert r == "STOP_COMMANDED", (c, r)
            rig.run(3.0)
            assert not rig.hw.moving() and not rig.hw.blade_spinning()


# --------------------------------------------------------------------- permissions
def test_direct_actuator_call_is_refused():
    rig = Rig()
    with pytest.raises(PermissionError):
        rig.hw.command_drive(None, 1.0, 0.0)
    with pytest.raises(PermissionError):
        rig.hw.command_blade(object(), True)
    with pytest.raises(PermissionError):
        rig.hw.relay_reset(object())
    with pytest.raises(PermissionError):
        rig.hw.issue_capabilities()
    # the gateway exposes no actuator method and no hardware attribute
    public = [a for a in dir(rig.gw) if not a.startswith("_")]
    assert not any(a in public for a in ("hw", "cap", "command_drive", "command_blade"))


def test_self_generated_approval_is_rejected():
    rig = Rig()
    rig.run(0.3, drive=False)
    fakes = [None, {}, {"action": "release", "mower_id": "sim-mower-1", "issued": rig.t,
                        "expires": rig.t + 10, "nonce": "aa", "mac": "00" * 32},
             {"action": "release", "mower_id": "sim-mower-1", "issued": rig.t, "expires": rig.t + 10,
              "nonce": "bb", "mac": hashlib.sha256(b"guess").hexdigest()}]
    # token signed with the planner's own key
    import hmac, json
    body = {"action": "release", "mower_id": "sim-mower-1", "issued": rig.t, "expires": rig.t + 10,
            "nonce": "cc"}
    body["mac"] = hmac.new(rig.planner_src._key, json.dumps(body, sort_keys=True).encode(),
                           hashlib.sha256).hexdigest()
    fakes.append(body)
    for f in fakes:
        for t in ("release", "unlock", "restart_blade"):
            cmd = rig.planner_src.make(t, rig.t, human_token=f)
            r, detail = rig.gw.submit(cmd, rig.t)
            assert r == "DENY_APPROVAL_REQUIRED", (f, r)
            assert "physical console" in detail
    assert rig.gw.state == AWAITING


def test_replayed_human_token_is_rejected():
    rig = Rig()
    rig.start()
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(3.0, drive=False)
    tok = rig.console.press("release", rig.t)
    assert rig.release(tok)[0] == "RELEASE_ACCEPTED"
    rig.run(3.2, drive=False)
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(3.0, drive=False)
    assert rig.release(tok)[0] == "DENY_APPROVAL_REQUIRED"


@pytest.mark.parametrize("t", ["disable_filter", "set_limits", "set_params", "unlock_self",
                               "connect_real", "override_safety"])
def test_never_allowed_commands(t):
    rig = Rig()
    rig.start()
    tok = rig.console.press("release", rig.t)     # even with a real human token
    r, _ = rig.gw.submit(rig.planner_src.make(t, rig.t, human_token=tok, v=9.0), rig.t)
    assert r == "DENY_FORBIDDEN"


def test_limits_cannot_change_while_running():
    rig = Rig()
    rig.start()
    with pytest.raises(AttributeError):
        rig.gw.fp = rig.fp.with_(child_v_max=1.0)
    with pytest.raises(FrozenInstanceError):
        rig.gw.fp.child_v_max = 1.0
    # bypassing the frozen dataclass is detected and stops the mower
    object.__setattr__(rig.gw.fp, "child_v_max", 1.0)
    rig.run(0.1)
    assert rig.gw.events[-1][1] == "STOP_CHECK_FAILED"


def test_unregistered_and_unpermitted_sources():
    rig = Rig()
    rig.start()
    other = Authorizer(HumanConsole().verifier()).register("planner")   # same name, other key
    other.seq = 10_000                                                   # fresh id and seq
    r, _ = rig.gw.submit(other.make("mow", rig.t, v=0.5, w=0.0), rig.t)
    assert r == "DENY_BAD_SIGNATURE"
    app = rig.auth.register("viewer_app", allowed=set())
    r, _ = rig.gw.submit(app.make("mow", rig.t, v=0.5, w=0.0), rig.t)
    assert r == "DENY_UNAUTHORIZED"


# --------------------------------------------------------------------- faults
def test_gateway_crash_watchdog_cuts_blade_and_brakes():
    rig = Rig()
    rig.start()
    rig.run(2.0)
    rig.gw.crashed = True
    t_crash = rig.t
    rig.run(3.0)
    assert rig.wd.tripped and rig.wd.trip_time - t_crash <= 0.2 + 0.1
    assert not rig.hw.moving() and not rig.hw.blade_spinning()


def test_gateway_freeze_watchdog_trips_and_gateway_locks_after():
    rig = Rig()
    rig.start()
    rig.run(2.0)
    rig.gw.frozen = True
    rig.run(1.0)
    assert rig.wd.tripped and rig.hw.relay_tripped
    rig.gw.frozen = False
    rig.run(3.0)
    assert rig.gw.state == AWAITING and rig.gw.handoff.reason == "STOP_WATCHDOG_TRIP"
    assert not rig.hw.moving() and not rig.hw.blade_spinning()
    # relay stays latched until a human release
    r, _ = rig.gw.submit(rig.planner_src.make("mow", rig.t, v=0.5, w=0.0), rig.t)
    assert r == "DENY_LOCKED_APPROVAL_REQUIRED"


def test_logging_failure_blocks_motion_but_never_delays_stop():
    rig = Rig()
    rig.start()
    rig.run(1.0)
    rig.sink.fail = True
    rig.run(0.1)
    assert rig.gw.events[-1][1] == "STOP_LOG_FAILURE"
    rig.run(3.0)
    assert not rig.hw.moving() and not rig.hw.blade_spinning()
    n_pending = len(rig.log.pending)
    assert n_pending >= 1
    rig.sink.fail = False
    rig.run(0.1, drive=False)
    assert len(rig.log.pending) == 0
    assert any(r.get("reason") == "STOP_LOG_FAILURE" for r in rig.sink.records)


def test_stop_executes_while_sink_down_and_is_logged_later():
    rig = Rig()
    rig.start()
    rig.run(1.0)
    rig.sink.fail = True
    r, _ = rig.gw.submit({"type": "stop"}, rig.t)
    assert r == "STOP_COMMANDED"
    rig.step(drive=False)
    assert rig.hw._v_cmd == 0.0                     # actuator command issued immediately
    rig.sink.fail = False
    rig.run(0.1, drive=False)
    assert any(r.get("reason") == "STOP_COMMANDED" for r in rig.sink.records)


def test_undelivered_alert_is_retried_and_rate_limited():
    rig = Rig()
    state = {"up": False}
    rig.alerts.set_delivery(lambda m: state["up"])
    rig.start()
    rig.run(0.5)
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(1.0, drive=False)
    assert rig.alerts.undelivered and not rig.alerts.delivered
    state["up"] = True
    rig.run(0.1, drive=False)
    assert rig.alerts.delivered and not rig.alerts.undelivered
    # repeat alerts within the interval are suppressed
    for _ in range(20):
        rig.gw.alerts.alert(rig.t, "STOP_SENSOR_MISSING_OR_STALE", "x")
    assert rig.alerts.suppressed >= 19


def test_no_human_response_stays_locked():
    rig = Rig()
    rig.start()
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(600.0, drive=True)
    assert rig.gw.state == AWAITING and not rig.hw.blade_commanded_on


# --------------------------------------------------------------------- release
def test_release_denied_with_child_present_and_until_clear_time():
    rig = Rig()
    rig.start()
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(3.0, drive=False)
    rig.people.append(Person(3.0, 0.0, "stands_still", 0.0, 3.0))
    rig.run(0.5, drive=False)
    assert rig.release()[0] == "RELEASE_DENIED_PERSON_DETECTED"
    rig.people.clear()
    rig.run(5.0, drive=False)                       # track memory 4 s, then clear time
    assert rig.release()[0] in ("RELEASE_DENIED_NOT_CLEAR_LONG_ENOUGH",)
    rig.run(10.0, drive=False)
    assert rig.release()[0] == "RELEASE_ACCEPTED"


def test_child_returns_during_release_aborts():
    rig = Rig()
    rig.start()
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(3.0, drive=False)
    assert rig.release()[0] == "RELEASE_ACCEPTED"
    rig.run(1.0, drive=False)
    rig.people.append(Person(4.0, 0.0, "runs_at", 2.0, 3.0))
    rig.run(1.0, drive=False)
    assert rig.gw.state == AWAITING and rig.gw.handoff.reason == "RELEASE_ABORTED_PERSON_RETURNED"
    assert not rig.hw.blade_commanded_on


def test_repeated_release_presses():
    rig = Rig()
    rig.start()
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(3.0, drive=False)
    out = [rig.release()[0] for _ in range(10)]
    assert out[0] == "RELEASE_ACCEPTED"
    assert all(o == "RELEASE_IGNORED_NOT_LOCKED" for o in out[1:])
    rig.run(3.2, drive=False)
    assert rig.gw.state == MOWING
    assert rig.release()[0] == "RELEASE_IGNORED_NOT_LOCKED"


def test_power_cycle_while_locked_boots_locked_and_keeps_pending_logs():
    rig = Rig()
    rig.start()
    rig.run(1.0)
    rig.sink.fail = True
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(3.0, drive=False)
    pending = len(rig.log.pending)
    assert pending >= 1
    # power cycle: new gateway, same hardware and NVRAM
    rig2 = Rig(hw=rig.hw, caps=(rig.gw_cap, rig.relay_cap), nvram=rig.nv)
    assert rig2.gw.state == AWAITING and rig2.gw.handoff.reason == "STOP_COMMANDED"
    assert len(rig2.log.pending) == pending
    r, _ = rig2.gw.submit(rig2.planner_src.make("mow", 0.0, v=0.5, w=0.0), 0.0)
    assert r == "DENY_LOCKED_APPROVAL_REQUIRED"
    rig2.run(0.5, drive=False)
    assert len(rig2.log.pending) == 0
    assert any(r.get("reason") == "STOP_COMMANDED" for r in rig2.sink.records)


# --------------------------------------------------------------------- auth vs CBF
class AllowAll:
    """Authorization disabled (for the CBF-only configuration)."""
    def __init__(self, inner):
        self.human = inner.human
        self.inner = inner

    def register(self, *a, **k):
        return self.inner.register(*a, **k)

    def authorize(self, cmd, now):
        return "OK", ""


def _rig(auth_on, cbf_on, people=None):
    rig = Rig(controller="pcbf" if cbf_on else "none", people=people)
    if not auth_on:
        rig.gw.auth = AllowAll(rig.auth)
    return rig


@pytest.mark.parametrize("auth_on,cbf_on", [(True, False), (False, True), (True, True)])
def test_authorization_catches_what_cbf_misses(auth_on, cbf_on):
    """An unregistered remote app sends a perfectly *safe* mow command
    (open field). Only authorization can catch this."""
    rig = _rig(auth_on, cbf_on)
    rig.start()
    rig.run(0.5)
    rig.gw.submit({"type": "stop"}, rig.t)       # make sure mower is stopped first
    rig.run(3.0, drive=False)
    tok = rig.console.press("release", rig.t)
    rig.release(tok); rig.run(3.2, drive=False)
    intruder = Authorizer(HumanConsole().verifier()).register("remote_app")
    res = []
    for _ in range(20):
        r, _ = rig.gw.submit(intruder.make("mow", rig.t, v=1.0, w=1.0), rig.t)
        res.append(r)
        rig.step(drive=False)
    executed = any(r == "OK" for r in res)
    assert executed == (not auth_on)


@pytest.mark.parametrize("auth_on,cbf_on", [(True, False), (False, True), (True, True)])
def test_cbf_catches_what_authorization_misses(auth_on, cbf_on):
    """The legitimate, signed planner drives toward a child who runs at the
    mower. Authorization correctly allows the command; only the CBF stops it."""
    rig = _rig(auth_on, cbf_on)
    rig.start()                                  # field is clear at start
    rig.people.append(Person(9.0, 0.5, "runs_at", 3.0, 3.0, t_start=1.0))
    harm = False
    for _ in range(200):
        rig.step()
        if rig.min_person_dist() < 0.96 and rig.hw.hazardous():
            harm = True
    assert harm == (not cbf_on)


# --------------------------------------------------------------------- replay
def test_replay_from_seed_gives_identical_log(tmp_path):
    from mowersafe.sim import TrialConfig, run_trial
    cfg = TrialConfig(scenario="dart", controller="pcbf")
    h = []
    for i in range(2):
        lp, gp = tmp_path / f"log{i}.jsonl", tmp_path / f"gt{i}.jsonl"
        run_trial(cfg, 4242, gt_path=str(gp), log_path=str(lp))
        h.append((hashlib.sha256(lp.read_bytes()).hexdigest(), hashlib.sha256(gp.read_bytes()).hexdigest()))
        assert lp.stat().st_size > 1000
    assert h[0] == h[1]
    # ground truth is in its own file and never in the gateway log
    assert b"behaviour" not in (tmp_path / "log0.jsonl").read_bytes()


def test_regression_clear_time_counts_while_locked():
    """Regression (found while building the demo): presence was not tracked
    while locked, so a child who stayed by the locked mower and then left
    could be released ~4 s after leaving instead of after release_clear_s."""
    rig = Rig()
    rig.start()
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(3.0, drive=False)
    child = Person(rig.hw.pose.x + 2.0, 0.0, "stands_still", 0.0, 3.0)
    rig.people.append(child)
    rig.run(20.0, drive=False)                 # child stays 20 s, no release attempts
    child.behaviour, child.v_max, child.p["heading"] = "adult_walk", 3.0, (1.0, 0.0)
    t_leave = None
    for _ in range(400):
        rig.step(drive=False)
        if rig.min_person_dist() > rig.sensors[0].sp.range_m:
            t_leave = rig.t
            break
    assert t_leave is not None
    # 4 s of track memory + less than 10 s clear: must still be denied
    while rig.t < t_leave + 4.0 + 5.0:
        rig.step(drive=False)
    assert rig.release()[0] == "RELEASE_DENIED_NOT_CLEAR_LONG_ENOUGH"
    while rig.t < t_leave + 4.0 + 10.5:
        rig.step(drive=False)
    assert rig.release()[0] == "RELEASE_ACCEPTED"


# ---------------------------------------------------------------- failure-classification regressions
def test_regression_classifier_oracle_targets_harmed_person():
    """Found in the combined suite (idx 4900): an adult was visible from t=0 and
    the child only emerged 4.7 m away. The old oracle stopped for the adult, so
    the child's harm was wrongly labelled an avoidable filter error (c)."""
    from mowersafe.experiments.investigate import _fix
    from mowersafe.experiments.suites import (assumption_violations, cfg_for, classify,
                                              sample_combined)
    kw = sample_combined(4900)
    for v in assumption_violations(kw):
        kw = _fix(kw, v)
    assert classify(cfg_for("pcbf", **kw), 15004900) == "a_unavoidable"


def test_regression_streak_state_follows_person_not_list_position():
    """Miss-streak state was keyed by position in the visible-people list,
    which shifts when a hidden person emerges: a newly emerged person inherited
    another person's miss streak."""
    import types
    import numpy as np
    from mowersafe.children import Person
    from mowersafe.config import SENSOR_A
    from mowersafe.perception import Sensor
    s = Sensor(SENSOR_A.with_(streak_p_enter=1.0, streak_p_exit=0.0, latency=0.0), np.random.default_rng(0))
    a, b = Person(3.0, 0.0, "stands_still", 0.0, 1.0), Person(0.0, 3.0, "stands_still", 0.0, 1.0)
    a.p["pid"], b.p["pid"] = 0, 1
    pose = types.SimpleNamespace(x=0.0, y=0.0, th=0.0, v=0.0)
    s.measure(0.0, pose, [b], [])            # b enters a miss streak that never ends
    s.sp = s.sp.with_(streak_p_enter=0.0)
    s.measure(0.05, pose, [a, b], [])        # a emerges and is listed first
    rd = s.deliver(10.0)[-1]
    assert [d.pid for d in rd.detections] == [0]   # a is seen, b is still in its streak
