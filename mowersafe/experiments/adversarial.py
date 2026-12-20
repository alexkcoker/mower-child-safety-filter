"""Adversarial search for the mildest conditions that cause harm.

Each candidate condition is a vector of factor deviations from the filter's
assumptions. Mildness score = sum of normalised deviations (0 = everything
inside the assumptions). A condition "causes harm" if at least one of
``n_seeds`` seeds produces harm. Search = random sampling, then greedy
shrinking of each deviation toward nominal while harm persists (same seeds).
"""
from __future__ import annotations

import json
import math
from multiprocessing import Pool

import numpy as np

from ..config import SENSOR_A, FilterParams, WorldParams
from ..sim import TrialConfig, run_trial
from .suites import BEHAVIOURS, REPORT_BASE, cfg_for, classify

# name: (nominal, worst, scale)
FACTORS = {
    "child_speed": (4.0, 7.0, 3.0),
    "child_accel": (3.0, 6.0, 3.0),
    "latency": (0.15, 0.5, 0.35),
    "blade_stop": (1.5, 5.0, 3.5),
    "brake_factor": (1.0, 0.25, 0.75),
    "p_miss": (0.0, 0.95, 0.95),
    "streak_enter": (0.0, 0.4, 0.4),
    "first_visible": (15.0, 1.0, 14.0),
    "noise_mult": (1.0, 4.0, 3.0),
    "slope": (0.0, 20.0, 20.0),
    "blade_cut_delay": (0.0, 1.0, 1.0),
}


def score(dev):
    return sum(abs(dev[k] - FACTORS[k][0]) / FACTORS[k][2] for k in dev)


def make_cfg(controller, scenario, dev):
    d = {k: dev.get(k, FACTORS[k][0]) for k in FACTORS}
    a = SENSOR_A.with_(latency=d["latency"], p_miss=d["p_miss"],
                       streak_p_enter=d["streak_enter"], streak_p_exit=0.2)
    w = WorldParams(t_blade_stop=d["blade_stop"], brake_factor=d["brake_factor"],
                    slope_deg=d["slope"], blade_cut_delay=d["blade_cut_delay"])
    kw = dict(scenario=scenario, child_speed=(d["child_speed"], d["child_speed"]),
              child_accel=d["child_accel"], sensor_a=a, world=w, noise_mult=d["noise_mult"])
    if d["first_visible"] < 15.0:
        e = d["first_visible"]
        kw.update(emerge_dist=(e, e), start_dist=(e + 1.0, e + 3.0))
    return cfg_for(controller, **kw)


def harmful(args):
    controller, scenario, dev, seeds = args
    cfg = make_cfg(controller, scenario, dev)
    hits = [s for s in seeds if run_trial(cfg, s).harm]
    return hits


def search(controller="pcbf", n_random=600, n_seeds=10, n_keep=12, seed=7, processes=15):
    rng = np.random.default_rng(seed)
    seeds = [REPORT_BASE + 8_000_000 + i for i in range(n_seeds)]
    cands = []
    for _ in range(n_random):
        sc = str(rng.choice(BEHAVIOURS[:-1]))   # exclude 'passes' (never targets the mower)
        dev = {}
        for k, (nom, worst, sc_) in FACTORS.items():
            if rng.uniform() < 0.35:
                dev[k] = float(nom + (worst - nom) * rng.uniform() ** 2)
        cands.append((sc, dev))
    with Pool(processes) as pool:
        res = pool.map(harmful, [(controller, sc, dev, seeds) for sc, dev in cands])
    found = [(score(dev), sc, dev, hits) for (sc, dev), hits in zip(cands, res) if hits]
    found.sort(key=lambda e: e[0])
    n_tested = len(cands)
    n_harm_any = len(found)
    # greedy shrink of the mildest ones
    shrunk = []
    with Pool(processes) as pool:
        for sc_, sc, dev, hits in found[:n_keep]:
            dev = dict(dev)
            for _ in range(4):
                improved = False
                trials = []
                for k in list(dev):
                    for frac in (0.0, 0.5):
                        nd = dict(dev)
                        nom = FACTORS[k][0]
                        nd[k] = nom + (dev[k] - nom) * frac
                        if frac == 0.0:
                            nd.pop(k)
                        trials.append(nd)
                outs = pool.map(harmful, [(controller, sc, nd, seeds) for nd in trials])
                best = None
                for nd, h in zip(trials, outs):
                    if h and (best is None or score(nd) < score(best[0])):
                        best = (nd, h)
                if best and score(best[0]) < score(dev) - 1e-9:
                    dev, hits = best
                    improved = True
                if not improved:
                    break
            shrunk.append({"score": round(score(dev), 3), "scenario": sc,
                           "deviations": {k: round(v, 3) for k, v in dev.items()},
                           "harm_seeds": len(hits), "of_seeds": n_seeds, "seeds": list(hits)})
    # several random starts can shrink to the same condition: keep one of each
    uniq = {}
    for e in shrunk:
        uniq.setdefault((e["scenario"], json.dumps(e["deviations"], sort_keys=True)), e)
    shrunk = sorted(uniq.values(), key=lambda e: e["score"])
    # conditions that shrank all the way back inside the assumptions: classify each harm
    for e in shrunk:
        if e["score"] == 0:
            cfg = make_cfg(controller, e["scenario"], e["deviations"])
            e["classes"] = {str(s): classify(cfg, s) for s in e["seeds"]}
    within_random = sum(1 for (sc, dev), hits in zip(cands, res) if hits and score(dev) == 0)
    return {"controller": controller, "n_random": n_tested, "n_seeds": n_seeds,
            "n_conditions_with_harm": n_harm_any,
            "n_random_within_assumptions_with_harm": within_random,
            "n_shrunk_to_within_assumptions": sum(1 for e in shrunk if e["score"] == 0),
            "mildest": shrunk}


def within_assumption_search(controller="pcbf", n=3000, processes=15):
    """Random conditions strictly inside the filter's assumptions (perfect
    sensor apart from nominal noise and latency): every harm here must be
    (a) physically unavoidable, otherwise it is a filter error."""
    rng = np.random.default_rng(11)
    jobs = []
    for i in range(n):
        sc = str(rng.choice(BEHAVIOURS))
        v = float(rng.uniform(0.5, 4.5))
        a = float(rng.uniform(1.0, 3.0))
        jobs.append((controller, sc, {"child_speed": v, "child_accel": a},
                     [REPORT_BASE + 8_500_000 + i]))
    with Pool(processes) as pool:
        res = pool.map(harmful, jobs)
    harms = [(j[1], j[2], j[3][0]) for j, h in zip(jobs, res) if h]
    return {"controller": controller, "n": n, "harms": harms}
