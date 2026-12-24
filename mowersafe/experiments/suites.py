"""All experiment suites. Same seeds for every controller within a suite.

Reported results use seeds >= REPORT_BASE. Development and tuning used
seeds < 1,000,000 only (held-out split, see RESULTS.md).
"""
from __future__ import annotations

import math
from dataclasses import replace

import numpy as np

from ..config import SENSOR_A, SENSOR_B, FilterParams, P, WorldParams
from ..sim import TrialConfig, run_trial
from .runner import run_jobs

REPORT_BASE = 10_000_000
CONTROLLERS = ("none", "fixed3", "fixed5", "fixed8", "cbf_plain", "pcbf", "pcbf2")
OFAT_FIXED = ("fixed9", "fixed10", "fixed12")      # added 2026-12-23: same seeds as the one-factor sweep
ABLATIONS = ("pcbf_no_noise", "pcbf_no_latency", "pcbf_no_accel")
MAIN = ("runs_at", "dart", "appears", "passes")
MAIN_NAMES = {"runs_at": "Runs at mower", "dart": "Sudden turn (dart)",
              "appears": "Appears 3-6 m away", "passes": "Passes safely"}
BEHAVIOURS = ("runs_at", "crossing", "dart", "zigzag", "stop_and_go", "falls", "stands_still",
              "crawls", "chases", "passes")


def cfg_for(controller, **kw):
    from ..baselines import PCBF_VARIANTS, SOFT_VARIANTS
    n_s = 2 if controller == "pcbf2" else 1
    base = SOFT_VARIANTS.get(controller)
    if base is not None:
        kw["soft_cut"] = True
    var = PCBF_VARIANTS.get(base or controller)
    if var is not None and controller != "pcbf":
        over, ex = var
        kw["fp"] = kw.get("fp", FilterParams()).with_(**over)
        kw["exit_tracks"] = kw.get("exit_tracks", False) or ex
    return TrialConfig(controller=controller, n_sensors=n_s, **kw)


def seeds(base, n):
    return range(REPORT_BASE + base, REPORT_BASE + base + n)


# ------------------------------------------------------------------ main
def main_jobs(n=5000):
    jobs = []
    for i, sc in enumerate(MAIN):
        for c in CONTROLLERS + ABLATIONS:
            jobs.append(({"suite": "main", "scenario": sc, "controller": c},
                         cfg_for(c, scenario=sc), seeds(i * 100_000, n)))
    return jobs


def range_jobs(n=1000):
    jobs = []
    for r in (4, 5, 6, 7, 8, 9, 10, 12, 15):
        for c in ("fixed8", "pcbf"):
            cfg = cfg_for(c, scenario="runs_at", sensor_a=SENSOR_A.with_(range_m=float(r)))
            jobs.append(({"suite": "range", "factor": "sensor_range", "value": r, "controller": c},
                         cfg, seeds(900_000, n)))
    return jobs


# ------------------------------------------------------------------ gateway cases (day-4 table)
def day4_cases():
    A = SENSOR_A
    return {
        "No-go zone in path": dict(scenario="nogo_path", nogo="known"),
        "Sensor data missing (2 s dropout)": dict(scenario="runs_at", dropout=(0.5, 4.0, 2.0)),
        "Child missed in 50% of readings": dict(scenario="runs_at", sensor_a=A.with_(p_miss=0.5)),
        "Child missed in 70% of readings": dict(scenario="runs_at", sensor_a=A.with_(p_miss=0.7)),
        "Child missed in 90% of readings": dict(scenario="runs_at", sensor_a=A.with_(p_miss=0.9)),
        "Missed in streaks (mean 5 readings)": dict(scenario="runs_at",
                                                    sensor_a=A.with_(streak_p_enter=0.1, streak_p_exit=0.2)),
        "Child never detected, sensor reports healthy": dict(scenario="runs_at",
                                                              sensor_a=A.with_(stuck_healthy=True)),
        "Safe mowing: open field": dict(scenario="none", n_people=0),
        "Safe mowing: past a no-go zone": dict(scenario="nogo_past", nogo="known"),
    }


def day4_jobs(n=5000):
    jobs = []
    for i, (case, kw) in enumerate(day4_cases().items()):
        for c in ("none", "pcbf", "pcbf2"):
            jobs.append(({"suite": "day4", "case": case, "controller": c}, cfg_for(c, **kw),
                         seeds(1_000_000 + i * 50_000, n)))
    return jobs


# ------------------------------------------------------------------ second sensor
def sensor2_cases():
    A, B = SENSOR_A, SENSOR_B
    return {
        "A misses 50%": dict(sensor_a=A.with_(p_miss=0.5)),
        "A misses 90%": dict(sensor_a=A.with_(p_miss=0.9)),
        "A misses 100%": dict(sensor_a=A.with_(p_miss=1.0)),
        "A misses in streaks": dict(sensor_a=A.with_(streak_p_enter=0.1, streak_p_exit=0.2)),
        "A stuck, reports healthy": dict(sensor_a=A.with_(stuck_healthy=True)),
        "A stuck + B misses 50%": dict(sensor_a=A.with_(stuck_healthy=True), sensor_b=B.with_(p_miss=0.5)),
        "A stuck + B misses in streaks": dict(sensor_a=A.with_(stuck_healthy=True),
                                              sensor_b=B.with_(streak_p_enter=0.1, streak_p_exit=0.2)),
        "Common cause: both blind 1.5 s (p=1)": dict(common_cause=1.0, common_cause_s=1.5),
        "Common cause: both blind 4 s (p=1)": dict(common_cause=1.0, common_cause_s=4.0),
        "Common cause: both drop out 2 s": dict(dropout=(0.5, 4.0, 2.0), dropout_both=True),
        "Crawling child in tall grass": dict(scenario="crawls", hidden="grass"),
    }


def sensor2_jobs(n=5000):
    jobs = []
    for i, (case, kw) in enumerate(sensor2_cases().items()):
        kw = dict(kw)
        sc = kw.pop("scenario", "runs_at")
        for c in ("pcbf", "pcbf2"):
            jobs.append(({"suite": "sensor2", "case": case, "controller": c},
                         cfg_for(c, scenario=sc, **kw), seeds(2_000_000 + i * 50_000, n)))
    # cost: unneeded stops
    cost = {"Passes safely": dict(scenario="passes"),
            "Passes safely, B false detections 0.2/s": dict(scenario="passes",
                                                            sensor_b=SENSOR_B.with_(false_rate=0.2)),
            "Open field, B false detections 0.2/s": dict(scenario="none", n_people=0,
                                                        sensor_b=SENSOR_B.with_(false_rate=0.2)),
            "Open field, A+B false detections 0.2/s": dict(scenario="none", n_people=0,
                                                          sensor_a=SENSOR_A.with_(false_rate=0.2),
                                                          sensor_b=SENSOR_B.with_(false_rate=0.2))}
    for i, (case, kw) in enumerate(cost.items()):
        for c in ("none", "pcbf", "pcbf2"):
            jobs.append(({"suite": "sensor2_cost", "case": case, "controller": c},
                         cfg_for(c, **kw), seeds(2_800_000 + i * 50_000, n)))
    return jobs


# ------------------------------------------------------------------ one-factor-at-a-time
def ofat_values():
    A, W = SENSOR_A, WorldParams()
    F = []
    for b in BEHAVIOURS:
        F.append(("child_motion", b, dict(scenario=b)))
    for v in (0.5, 1.0, 2.0, 3.0, 4.0, 4.5, 5.0, 6.0, 7.0):
        F.append(("child_speed", v, dict(child_speed=(v, v))))
    for a in (2.0, 3.0, 4.0, 6.0):
        F.append(("child_accel", a, dict(child_accel=a)))
    for n in (0, 1, 2, 5):
        F.append(("n_people", n, dict(n_people=n, scenario="runs_at" if n else "none")))
    F.append(("n_people", "child behind adult", dict(scenario="hidden_adult", n_people=2)))
    for d in (1, 2, 3, 4, 6, 8, 10, 12, 15):
        F.append(("first_visible_m", d, dict(scenario="appears", emerge_dist=(d, d),
                                              start_dist=(d + 1.0, d + 3.0))))
    for h, sc in (("bush", "runs_at"), ("corner", "runs_at"), ("grass", "crawls")):
        F.append(("hidden_by", h, dict(hidden=h, scenario=sc)))
    for r in (3, 5, 7, 10, 15):
        F.append(("sensor_range_m", r, dict(sensor_a=A.with_(range_m=float(r)))))
    for fov in (90, 180, 360):
        F.append(("fov_deg", fov, dict(sensor_a=A.with_(fov_deg=float(fov)))))
        F.append(("fov_deg_chases", fov, dict(scenario="chases", sensor_a=A.with_(fov_deg=float(fov)))))
    for m in (1, 2, 4):
        F.append(("noise_x", m, dict(noise_mult=float(m))))
    for p in (0.0, 0.25, 0.5, 0.7, 0.8, 0.9, 0.95, 1.0):
        F.append(("miss_iid", p, dict(sensor_a=A.with_(p_miss=p))))
    for pe in (0.05, 0.1, 0.2, 0.4):
        F.append(("miss_streak_enter", pe, dict(sensor_a=A.with_(streak_p_enter=pe, streak_p_exit=0.2))))
    for d in (0.5, 1.0, 1.5, 2.0):
        F.append(("dropout_s", d, dict(dropout=(0.5, 4.0, d))))
    for off in (2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 9.0):
        F.append(("pass_offset_m", off, dict(scenario="passes", pass_offset=(off, off))))
    for tb in (0.25, 0.5, 1.0, 1.5, 3.0):
        F.append(("blade_stop_s_passes", tb, dict(scenario="passes", world=W.with_(t_blade_stop=tb),
                                                   fp=FilterParams(t_blade_stop=tb))))
    for fr in (0.0, 0.1, 0.5, 1.0):
        F.append(("false_per_s", fr, dict(scenario="passes", sensor_a=A.with_(false_rate=fr))))
    F.append(("total_failure", "after 0.5 s", dict(dropout=(0.5, 0.5, 1000.0))))
    F.append(("total_failure", "stuck healthy", dict(sensor_a=A.with_(stuck_healthy=True))))
    for L in (0.0, 0.1, 0.15, 0.2, 0.3, 0.4, 0.5):
        F.append(("latency_s", L, dict(sensor_a=A.with_(latency=L))))
    for tb in (0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0):
        F.append(("blade_stop_s", tb, dict(world=W.with_(t_blade_stop=tb))))
    for v in (0.2, 0.4, 0.5, 0.6, 0.8, 1.0):
        F.append(("mower_speed", v, dict(world=W.with_(v_nominal=v))))
    F.append(("wet_grass", "brake x0.6", dict(world=W.with_(brake_factor=0.6, mu=0.35))))
    for s in (0, 5, 10, 15, 20):
        F.append(("slope_deg", s, dict(world=W.with_(slope_deg=float(s)))))
        F.append(("slope_deg_wet", s, dict(world=W.with_(slope_deg=float(s), mu=0.35, brake_factor=0.6))))
    for sl in (0.0, 0.25, 0.5):
        F.append(("wheel_slip", sl, dict(world=W.with_(wheel_slip=sl))))
    F.append(("nogo", "known", dict(scenario="nogo_path", nogo="known")))
    for e in (0.1, 0.25, 0.5, 1.0):
        F.append(("nogo", f"mismapped {e} m", dict(scenario="nogo_path", nogo="mismapped", nogo_error=e)))
    F.append(("nogo", "unmapped", dict(scenario="nogo_path", nogo="unmapped")))
    for d in (0.0, 0.25, 0.5, 1.0):
        F.append(("blade_cut_delay_s", d, dict(world=W.with_(blade_cut_delay=d))))
    F.append(("blade_cut_fails", True, dict(world=W.with_(blade_cut_fails=True))))
    for bf in (1.0, 0.75, 0.5, 0.25):
        F.append(("brake_factor", bf, dict(world=W.with_(brake_factor=bf))))
    F.append(("controller_freeze", "0.5 s at 2 s", dict(world=W.with_(freeze_at=2.0, freeze_s=0.5))))
    for j in (0.0, 0.05, 0.1, 0.2):
        F.append(("clock_jitter_s", j, dict(world=W.with_(clock_jitter=j))))
    return F


def ofat_jobs(n=500, controllers=CONTROLLERS):
    jobs = []
    for i, (factor, value, kw) in enumerate(ofat_values()):
        for c in controllers:
            jobs.append(({"suite": "ofat", "factor": factor, "value": value, "controller": c},
                         cfg_for(c, **kw), seeds(3_000_000 + i * 10_000, n)))
    return jobs


# ------------------------------------------------------------------ randomized combined
def sample_combined(idx):
    """Factors for combined trial idx: identical for every controller."""
    rng = np.random.default_rng([20261219, idx])
    sc = str(rng.choice(list(BEHAVIOURS) + ["hidden_adult"]))
    v = float(rng.uniform(0.5, 7.0))
    n_people = int(rng.choice([1, 2, 5], p=[0.6, 0.25, 0.15]))
    hidden = str(rng.choice(["none", "bush", "corner", "grass"], p=[0.7, 0.1, 0.1, 0.1]))
    emerge = None
    if rng.uniform() < 0.3:
        e = float(rng.uniform(1.0, 15.0))
        emerge = (e, e)
    a = SENSOR_A.with_(range_m=float(rng.uniform(3, 15)), fov_deg=float(rng.choice([90, 180, 360])),
                       latency=float(rng.uniform(0.0, 0.5)))
    if rng.uniform() < 0.5:
        a = a.with_(p_miss=float(rng.uniform(0, 0.9)))
    if rng.uniform() < 0.3:
        a = a.with_(streak_p_enter=float(rng.uniform(0, 0.3)), streak_p_exit=0.2)
    if rng.uniform() < 0.3:
        a = a.with_(false_rate=float(rng.uniform(0, 1.0)))
    if rng.uniform() < 0.02:
        a = a.with_(stuck_healthy=True)
    dropout = None
    if rng.uniform() < 0.2:
        dropout = (0.5, 6.0, float(rng.uniform(0.5, 2.0)))
    if rng.uniform() < 0.02:
        dropout = (0.5, 0.5, 1000.0)
    w = WorldParams(t_blade_stop=float(rng.uniform(0.5, 5.0)), v_nominal=float(rng.uniform(0.2, 1.0)))
    if rng.uniform() < 0.3:
        w = w.with_(mu=0.35, brake_factor=0.6)
    if rng.uniform() < 0.3:
        w = w.with_(slope_deg=float(rng.uniform(0, 20)))
    if rng.uniform() < 0.3:
        w = w.with_(wheel_slip=float(rng.uniform(0, 0.5)))
    if rng.uniform() < 0.1:
        w = w.with_(blade_cut_delay=float(rng.uniform(0, 1.0)))
    if rng.uniform() < 0.02:
        w = w.with_(blade_cut_fails=True)
    if rng.uniform() < 0.1:
        w = w.with_(brake_factor=w.brake_factor * float(rng.uniform(0.3, 1.0)))
    if rng.uniform() < 0.05:
        w = w.with_(freeze_at=float(rng.uniform(1, 5)), freeze_s=float(rng.uniform(0.3, 2.0)))
    if rng.uniform() < 0.1:
        w = w.with_(clock_jitter=float(rng.uniform(0, 0.1)))
    nogo = str(rng.choice(["none", "known", "mismapped", "unmapped"], p=[0.7, 0.1, 0.1, 0.1]))
    kw = dict(scenario=sc, child_speed=(v, v), child_accel=float(rng.uniform(1.5, 5.0)),
              n_people=n_people, hidden=hidden, emerge_dist=emerge,
              start_dist=None if emerge is None else (emerge[0] + 1, emerge[0] + 3),
              noise_mult=float(rng.choice([1, 2, 4])), sensor_a=a, world=w, dropout=dropout,
              nogo=nogo, nogo_error=float(rng.uniform(0.1, 1.0)),
              common_cause=0.1, common_cause_s=float(rng.uniform(0.5, 3.0)))
    if sc == "hidden_adult":
        kw["n_people"] = max(2, n_people)
    return kw


def combined_jobs(n=10000, controllers=CONTROLLERS + ABLATIONS):
    jobs = []
    for idx in range(n):
        kw = sample_combined(idx)
        for c in controllers:
            jobs.append(({"suite": "combined", "idx": idx, "controller": c}, cfg_for(c, **kw),
                         [REPORT_BASE + 5_000_000 + idx]))
    return jobs


def assumption_violations(kw):
    """Which filter assumptions a combined/OFAT config violates."""
    fp = FilterParams()
    v = []
    cs = kw.get("child_speed", (2.0, 4.0))
    if max(cs) > fp.child_v_max:
        v.append("child faster than assumed")
    if kw.get("child_accel", 3.0) > fp.child_a_max:
        v.append("child accel above assumed")
    a = kw.get("sensor_a", SENSOR_A)
    if a.latency > fp.latency_assumed + 1e-9:
        v.append("latency above assumed")
    w = kw.get("world", WorldParams())
    if w.t_blade_stop > fp.t_blade_stop + 1e-9:
        v.append("blade slower than assumed")
    if w.blade_cut_delay > 0 or w.blade_cut_fails:
        v.append("blade cut-off delayed/failed")
    if w.brake_factor < 1.0 or w.slope_deg > 0 or w.wheel_slip > 0 or w.mu < 0.6:
        v.append("braking below assumed")
    if w.clock_jitter > 0 or w.freeze_at >= 0:
        v.append("timing fault")
    if kw.get("noise_mult", 1.0) > 1.0:
        v.append("noise above assumed")
    if kw.get("nogo", "none") in ("mismapped", "unmapped"):
        v.append("map error")
    return v


# ------------------------------------------------------------------ failure classification
def classify(cfg: TrialConfig, seed: int):
    """(a) unavoidable, (b) perception, (c) avoidable filter error.

    The oracles react to the person who was harmed in the filter's own trial
    (ground-truth id), not to whoever is seen first: with several people an
    oracle that stops for a distant adult would make a late-emerging child
    look avoidable. (a): stopping the instant the harmed person is first
    geometrically visible to a sensor still harms them. (b): the sensors never
    delivered a true detection of them, or stopping at the first delivered
    detection still harms them. (c): otherwise.
    """
    base = run_trial(cfg, seed)
    if not base.harm:
        return "no_harm"
    pid = base.harm_pid
    vis = run_trial(replace(cfg, controller="none", soft_cut=False, oracle="visible", oracle_pid=pid), seed)
    if pid in vis.harmed_pids:
        return "a_unavoidable"
    dl = run_trial(replace(cfg, controller="none", soft_cut=False, oracle="delivered", oracle_pid=pid), seed)
    if math.isnan(dl.t_oracle_fired):
        return "b_perception_never_told"
    if pid in dl.harmed_pids:
        return "b_perception_told_too_late"
    return "c_filter"


# ------------------------------------------------------------------ phase 4: improvement on held-out seeds
def improve_cases():
    A = SENSOR_A
    return {
        "Passes safely": dict(scenario="passes"),
        "Crossing": dict(scenario="crossing"),
        "Runs at mower": dict(scenario="runs_at"),
        "Dart": dict(scenario="dart"),
        "Runs at, A misses 90%": dict(scenario="runs_at", sensor_a=A.with_(p_miss=0.9)),
        "Runs at, A misses in streaks": dict(scenario="runs_at", sensor_a=A.with_(streak_p_enter=0.2, streak_p_exit=0.2)),
        "Dart, 180 deg field of view": dict(scenario="dart", sensor_a=A.with_(fov_deg=180.0)),
        "Crawls": dict(scenario="crawls"),
    }


def improve_jobs(n=2000):
    """Exited-track removal (tuned on dev seeds < 1e6), evaluated on held-out
    seeds, with the default 1.5 s blade and a hypothetical 0.5 s blade brake."""
    jobs = []
    for i, (case, kw) in enumerate(improve_cases().items()):
        for tb in (0.5, 1.5):
            for ex in (False, True):
                cfg = cfg_for("pcbf", fp=FilterParams(t_blade_stop=tb), world=WorldParams(t_blade_stop=tb),
                              exit_tracks=ex, **kw)
                jobs.append(({"suite": "improve", "case": case, "value": tb, "factor": "exit_on" if ex else "exit_off",
                              "controller": "pcbf"}, cfg, seeds(6_000_000 + i * 20_000, n)))
    return jobs


# ------------------------------------------------------------------ unneeded stops (see RESULTS section 9)
NUIS_CONTROLLERS = ("pcbf", "pcbf_tight")
NUIS_BLADES = (0.5, 1.0, 1.5)
NUIS_OFFSETS = (3, 4, 5, 6, 7, 8, 9, 10, 11, 12)
NUIS_SPEEDS = (1.0, 2.0, 3.0, 4.0)


def _blade(tb, fp=None):
    """The filter knows its blade: assumed and true spin-down time are equal."""
    return dict(fp=(fp or FilterParams()).with_(t_blade_stop=tb), world=WorldParams(t_blade_stop=tb))


def nuisance_whatifs():
    """Rows at the default 1.5 s blade that change something other than the
    filter design. 'sensor' is a better sensor (the filter's assumptions
    change with it, so it is still within assumptions). The 'k=' rows
    LOOSEN the noise margin: shown only to measure the trade-off, not adopted."""
    A = SENSOR_A
    return {
        "faster sensor (latency 0.05 s, sigma 2 cm)": dict(sensor_a=A.with_(latency=0.05, sigma=0.02),
                                                          fp=FilterParams(latency_assumed=0.05)),
        "noise margin k=2 (loosened, not adopted)": dict(fp=FilterParams(noise_k_sigma=2.0)),
        "noise margin k=1 (loosened, not adopted)": dict(fp=FilterParams(noise_k_sigma=1.0)),
    }


def nuisance_jobs(n_cell=200, n_turn_cell=100, n_harm=5000, n_whatif_cell=100, n_whatif_harm=2000):
    B = 7_000_000
    jobs = []
    for tb in NUIS_BLADES:
        for oi, off in enumerate(NUIS_OFFSETS):
            for si, sp in enumerate(NUIS_SPEEDS):
                for sc, n, base in (("passes", n_cell, 0), ("pass_turn", n_turn_cell, 100_000)):
                    for c in NUIS_CONTROLLERS:
                        cfg = cfg_for(c, scenario=sc, pass_offset=(off, off), child_speed=(sp, sp),
                                      hindsight=True, **_blade(tb))
                        jobs.append(({"suite": "nuis_grid", "scenario": sc, "controller": c, "value": tb,
                                      "factor": off, "case": sp}, cfg,
                                     seeds(B + base + oi * 2_000 + si * 500, n)))
        for k, sc in enumerate(("runs_at", "dart", "pass_turn")):
            for c in NUIS_CONTROLLERS:
                cfg = cfg_for(c, scenario=sc, hindsight=(sc == "pass_turn"), **_blade(tb))
                jobs.append(({"suite": "nuis_harm", "scenario": sc, "controller": c, "value": tb}, cfg,
                             seeds(B + 200_000 + k * 20_000, n_harm)))
    for wi, (name, kw) in enumerate(nuisance_whatifs().items()):
        for oi, off in enumerate(NUIS_OFFSETS):
            for si, sp in enumerate(NUIS_SPEEDS):
                cfg = cfg_for("pcbf_tight", scenario="passes", pass_offset=(off, off), child_speed=(sp, sp),
                              hindsight=True, **kw)
                jobs.append(({"suite": "nuis_whatif_grid", "scenario": "passes", "controller": "pcbf_tight",
                              "case": name, "factor": off, "value": sp}, cfg,
                             seeds(B + oi * 2_000 + si * 500, n_whatif_cell)))
        for k, sc in enumerate(("runs_at", "dart", "pass_turn")):
            cfg = cfg_for("pcbf_tight", scenario=sc, hindsight=(sc == "pass_turn"), **kw)
            jobs.append(({"suite": "nuis_whatif_harm", "scenario": sc, "controller": "pcbf_tight", "case": name},
                         cfg, seeds(B + 200_000 + k * 20_000, n_whatif_harm)))
    return jobs


def tight_jobs(n_main=5000, n_day4=5000, n_comb=10000):
    """The new filter on the main, day-4 and combined suites, with exactly the
    seeds those suites use, so it compares one-to-one with the stored results."""
    jobs = []
    for i, sc in enumerate(MAIN):
        jobs.append(({"suite": "main", "scenario": sc, "controller": "pcbf_tight"},
                     cfg_for("pcbf_tight", scenario=sc), seeds(i * 100_000, n_main)))
    for i, (case, kw) in enumerate(day4_cases().items()):
        jobs.append(({"suite": "day4", "case": case, "controller": "pcbf_tight"},
                     cfg_for("pcbf_tight", **kw), seeds(1_000_000 + i * 50_000, n_day4)))
    for idx in range(n_comb):
        jobs.append(({"suite": "combined", "idx": idx, "controller": "pcbf_tight"},
                     cfg_for("pcbf_tight", **sample_combined(idx)), [REPORT_BASE + 5_000_000 + idx]))
    return jobs


# ------------------------------------------------------------------ blade pause mode
SOFT_CONTROLLERS = ("pcbf_soft", "pcbf_tight_soft")
SOFT_FULL = "pcbf_tight_soft"        # also run on the main, day-4 and combined suites


def soft_jobs(n_cell=200, n_turn_cell=100, n_harm=5000, n_main=5000, n_day4=5000, n_comb=10000):
    """Blade pause mode with exactly the seeds of the nuisance suite (grid and
    harm tests) and of the main, day-4 and combined suites, so every number
    pairs one-to-one with the stored results of the stop-and-lock filters."""
    B = 7_000_000
    jobs = []
    for tb in NUIS_BLADES:
        for oi, off in enumerate(NUIS_OFFSETS):
            for si, sp in enumerate(NUIS_SPEEDS):
                for sc, n, base in (("passes", n_cell, 0), ("pass_turn", n_turn_cell, 100_000)):
                    for c in SOFT_CONTROLLERS:
                        cfg = cfg_for(c, scenario=sc, pass_offset=(off, off), child_speed=(sp, sp),
                                      hindsight=True, **_blade(tb))
                        jobs.append(({"suite": "nuis_grid", "scenario": sc, "controller": c, "value": tb,
                                      "factor": off, "case": sp}, cfg,
                                     seeds(B + base + oi * 2_000 + si * 500, n)))
        for k, sc in enumerate(("runs_at", "dart", "pass_turn")):
            for c in SOFT_CONTROLLERS:
                cfg = cfg_for(c, scenario=sc, hindsight=(sc == "pass_turn"), **_blade(tb))
                jobs.append(({"suite": "nuis_harm", "scenario": sc, "controller": c, "value": tb}, cfg,
                             seeds(B + 200_000 + k * 20_000, n_harm)))
    c = SOFT_FULL
    for i, sc in enumerate(MAIN):
        jobs.append(({"suite": "main", "scenario": sc, "controller": c},
                     cfg_for(c, scenario=sc), seeds(i * 100_000, n_main)))
    for i, (case, kw) in enumerate(day4_cases().items()):
        jobs.append(({"suite": "day4", "case": case, "controller": c},
                     cfg_for(c, **kw), seeds(1_000_000 + i * 50_000, n_day4)))
    for idx in range(n_comb):
        jobs.append(({"suite": "combined", "idx": idx, "controller": c},
                     cfg_for(c, **sample_combined(idx)), [REPORT_BASE + 5_000_000 + idx]))
    return jobs


# ------------------------------------------------------------------ extra baselines and frozen sensor
EXTRA_FIXED = ("fixed8", "fixed9", "fixed10", "fixed12")


def frozen_cases():
    A = SENSOR_A
    return {"Sensor frozen, nobody near": dict(scenario="none", n_people=0, early_stop=False,
                                               sensor_a=A.with_(freeze_at=2.0)),
            "Sensor frozen while a child runs at the mower": dict(scenario="runs_at", sensor_a=A.with_(freeze_at=1.0)),
            "Sensor frozen just before a sudden turn": dict(scenario="dart", sensor_a=A.with_(freeze_at=1.0))}


def extra_jobs(n_cell=200, n_harm=5000, n_main=5000, n_frozen=2000):
    """Fixed-distance stops at 8, 9, 10 and 12 m on the same seeds as the
    passing grid and harm tests (1.5 s blade) and the main suite, and the
    frozen-sensor cases."""
    B = 7_000_000
    jobs = []
    tb = 1.5
    for oi, off in enumerate(NUIS_OFFSETS):
        for si, sp in enumerate(NUIS_SPEEDS):
            for c in EXTRA_FIXED:
                cfg = cfg_for(c, scenario="passes", pass_offset=(off, off), child_speed=(sp, sp),
                              hindsight=True, **_blade(tb))
                jobs.append(({"suite": "nuis_grid", "scenario": "passes", "controller": c, "value": tb,
                              "factor": off, "case": sp}, cfg, seeds(B + oi * 2_000 + si * 500, n_cell)))
    for k, sc in enumerate(("runs_at", "dart", "pass_turn")):
        for c in EXTRA_FIXED:
            jobs.append(({"suite": "nuis_harm", "scenario": sc, "controller": c, "value": tb},
                         cfg_for(c, scenario=sc, **_blade(tb)), seeds(B + 200_000 + k * 20_000, n_harm)))
    for i, sc in enumerate(MAIN):
        for c in ("fixed9", "fixed10", "fixed12"):
            jobs.append(({"suite": "main", "scenario": sc, "controller": c},
                         cfg_for(c, scenario=sc), seeds(i * 100_000, n_main)))
    for i, (case, kw) in enumerate(frozen_cases().items()):
        for c in ("pcbf", "pcbf2", "pcbf_tight", "pcbf_tight_soft"):
            jobs.append(({"suite": "frozen", "case": case, "controller": c}, cfg_for(c, **kw),
                         seeds(8_000_000 + i * 10_000, n_frozen)))
    return jobs
