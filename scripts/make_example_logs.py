#!/usr/bin/env python3
"""Write the example replay logs in examples/logs/ (simulation only, synthetic data).

    python scripts/make_example_logs.py
    mowersafe replay examples/logs/stop.jsonl
"""
import math
import os
import sys
from dataclasses import replace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from mowersafe.children import Person                   # noqa: E402
from mowersafe.config import SENSOR_A                   # noqa: E402
from mowersafe.experiments.suites import cfg_for        # noqa: E402
from mowersafe.replay import RecordingGateway, replay   # noqa: E402
from mowersafe.rig import Rig                           # noqa: E402
from mowersafe.sim import run_trial                     # noqa: E402

OUT = os.path.join(ROOT, "examples", "logs")


def short(cfg, s):
    return replace(cfg, world=replace(cfg.world, episode_s=s))


def near_miss():
    """A child passes 7 m away; the blade pause variant pauses the blade and
    restarts it without stopping or locking (no harm)."""
    from mowersafe.experiments.suites import _blade
    cfg = short(cfg_for("pcbf_tight_soft", scenario="passes", pass_offset=(7, 7), child_speed=(3.0, 3.0),
                        **_blade(1.5)), 14.0)
    for seed in range(1000, 1100):
        r = run_trial(cfg, seed)
        if r.n_cuts and r.n_restarts and not r.stopped and not r.harm:
            run_trial(cfg, seed, input_log=os.path.join(OUT, "near_miss.jsonl"),
                      input_log_description=f"Near miss (simulation, blade pause variant, seed {seed}): a child "
                      "passes 7 m away; the blade is paused, the mower brakes, and the blade restarts once "
                      "the child has passed. No stop, no lock, no harm.")
            return seed
    raise RuntimeError("no near-miss seed found")


def stop():
    cfg = short(cfg_for("pcbf", scenario="runs_at"), 8.0)
    run_trial(cfg, 1, input_log=os.path.join(OUT, "stop.jsonl"),
              input_log_description="Stop (simulation, scenario runs_at, seed 1): a child runs at the mower; "
              "the filter stops it and locks.")


def sensor_fault():
    cfg = short(cfg_for("pcbf", scenario="none", n_people=0, early_stop=False,
                        sensor_a=SENSOR_A.with_(freeze_at=2.0)), 5.0)
    run_trial(cfg, 2, input_log=os.path.join(OUT, "sensor_fault.jsonl"),
              input_log_description="Sensor fault (simulation, seed 2): at 2 s the camera driver freezes and "
              "re-sends its last frame; the gateway treats the data as stale and stops.")


def bypass():
    rig = Rig(controller="pcbf", seed=4)
    rig.gw = RecordingGateway(rig.gw, rig.hw, os.path.join(OUT, "bypass.jsonl"),
                              "Bypass attempts (simulation): malformed, forged, replayed and forbidden "
                              "commands, a self-made approval and a release while locked. None moves the mower.")
    rig.start()
    rig.run(1.0)
    src = rig.planner_src
    t = lambda: rig.t                                                    # noqa: E731
    attempts = []
    attempts.append(src.make("mow", t(), v=float("nan"), w=0.0))
    attempts.append(src.make("mow", t(), v=0.5, w=float("inf")))
    attempts.append(src.make("mow", t(), v=5.0, w=0.0))
    attempts.append(src.make("mow", t() - 2.0, ttl=0.25, v=0.5, w=0.0))  # expired
    good = src.make("mow", t(), v=0.5, w=0.0)
    attempts += [good, dict(good)]                                       # replayed (duplicate)
    forged = src.make("mow", t(), v=0.5, w=0.0)
    forged["v"] = 1.0                                                    # changed after signing
    attempts.append(forged)
    attempts.append({"id": "x-1", "type": "mow", "source": "intruder", "seq": 1, "ts": t(),
                     "expires": t() + 0.2, "v": 0.5, "w": 0.0, "sig": "0" * 64})
    attempts.append(src.make("disable_filter", t()))
    attempts.append(src.make("set_limits", t(), v_limit=9.0))
    for c in attempts:
        rig.gw.submit(c, rig.t)
    rig.step(drive=False)
    rig.gw.submit({"type": "stop"}, rig.t)                               # unsigned stop: always accepted
    rig.run(3.0, drive=False)
    rig.gw.submit(src.make("mow", rig.t, v=0.5, w=0.0), rig.t)           # motion while locked
    rig.gw.submit(src.make("release", rig.t), rig.t)                     # release without a person
    tok = {"action": "release", "t": rig.t, "mower": "sim-mower-1", "nonce": "self-made", "mac": "0" * 64}
    rig.gw.note_human(tok, "forged")
    rig.gw.submit(src.make("release", rig.t, human_token=tok), rig.t)    # self-generated approval
    rig.run(1.0, drive=False)
    rig.gw.close()


def handoff():
    rig = Rig(controller="pcbf", seed=3)
    rig.gw = RecordingGateway(rig.gw, rig.hw, os.path.join(OUT, "handoff.jsonl"),
                              "Handoff (simulation): stop and lock, release denied while the child is "
                              "near, a repeated press with a used token, then a release after 10 s clear, "
                              "a countdown and mowing again.")
    rig.start()
    rig.run(1.0)
    child = Person(rig.hw.pose.x + 9.0, 1.0, "runs_at", 3.0, 3.0)
    rig.people.append(child)
    phase, t_press, tok = "run", None, None
    t_end = 60.0
    while rig.t < t_end:
        pose = rig.hw.pose
        d = math.hypot(child.x - pose.x, child.y - pose.y)
        if phase == "run" and d < 2.0:
            child.behaviour = "stands_still"
            child.vx = child.vy = 0.0
            phase = "stand"
        if phase == "stand" and rig.gw.state == "AWAITING_PERSON":
            t_press = rig.t + 1.0
            phase = "press1"
        if phase == "press1" and rig.t >= t_press:
            tok = rig.console.press("release", rig.t)
            rig.release(tok)                                   # denied: child present
            rig.gw.note_human(tok, "reused")
            rig.release(tok)                                   # same token again: single use
            child.behaviour = "adult_walk"
            child.v_max = 1.3
            child.p["heading"] = (1.0, 0.0)
            phase = "walk"
        if phase == "walk" and rig.gw.last_person_t is not None and rig.t - rig.gw.last_person_t > 10.2:
            rig.release()
            phase = "count"
        if phase == "count" and rig.gw.state == "MOWING":
            phase = "done"
            t_end = rig.t + 2.0
        rig.step(drive=(rig.gw.state == "MOWING"))
    rig.gw.close()


def main():
    os.makedirs(OUT, exist_ok=True)
    s = near_miss()
    print("near_miss seed", s)
    stop()
    sensor_fault()
    bypass()
    handoff()
    for f in sorted(os.listdir(OUT)):
        n, bad, _ = replay(os.path.join(OUT, f))
        print(f"{f}: {os.path.getsize(os.path.join(OUT, f)) // 1024} kB, {n - len(bad)}/{n} decisions match")


if __name__ == "__main__":
    main()
