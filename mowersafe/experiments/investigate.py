"""Investigation of every class (c) failure in the combined suite.

For each (c) trial (the delivered-detection oracle avoided harm, the filter did
not) we re-run the same seed with
  1. every violated filter assumption put back inside the assumption, and
  2. each violated assumption put back on its own (others left violated).
If harm disappears in (1), the failure is attributed to the assumption
violation(s); the single-factor runs say which ones are sufficient on their
own. If harm persists in (1), that trial is classified again: an (a) or (b) there
means the restored trial is itself unavoidable or a perception failure; a (c)
is a filter error inside the filter's assumptions and must be fixed or
documented.
"""
from __future__ import annotations

from dataclasses import replace
from multiprocessing import Pool

from ..config import FilterParams
from ..sim import run_trial
from .suites import assumption_violations, cfg_for, classify, sample_combined


def _fix(kw, name):
    fp = FilterParams()
    kw = dict(kw)
    w = kw["world"]
    a = kw["sensor_a"]
    if name == "child faster than assumed":
        v = min(kw["child_speed"][1], fp.child_v_max)
        kw["child_speed"] = (v, v)
    elif name == "child accel above assumed":
        kw["child_accel"] = min(kw["child_accel"], fp.child_a_max)
    elif name == "latency above assumed":
        kw["sensor_a"] = a.with_(latency=min(a.latency, fp.latency_assumed))
    elif name == "blade slower than assumed":
        kw["world"] = w.with_(t_blade_stop=min(w.t_blade_stop, fp.t_blade_stop))
    elif name == "blade cut-off delayed/failed":
        kw["world"] = w.with_(blade_cut_delay=0.0, blade_cut_fails=False)
    elif name == "braking below assumed":
        kw["world"] = w.with_(brake_factor=1.0, slope_deg=0.0, wheel_slip=0.0, mu=0.6)
    elif name == "timing fault":
        kw["world"] = w.with_(clock_jitter=0.0, freeze_at=-1.0)
    elif name == "noise above assumed":
        kw["noise_mult"] = 1.0
    elif name == "map error":
        kw["nogo"] = "known"
    return kw


def _one(args):
    controller, idx, seed = args
    kw = sample_combined(idx)
    viol = assumption_violations(kw)
    base = run_trial(cfg_for(controller, **kw), seed).harm
    allfix = dict(kw)
    for v in viol:
        allfix = _fix(allfix, v)
    harm_all_fixed = run_trial(cfg_for(controller, **allfix), seed).harm if viol else base
    # if harm remains with every assumption restored, classify that trial afresh:
    # only a (c) here is a filter error inside the filter's assumptions
    cls_all = classify(cfg_for(controller, **allfix), seed) if harm_all_fixed else None
    single = {}
    for v in viol:
        single[v] = bool(run_trial(cfg_for(controller, **_fix(kw, v)), seed).harm)
    return {"controller": controller, "idx": idx, "seed": seed, "scenario": kw["scenario"],
            "violations": viol, "harm_reproduced": bool(base),
            "harm_with_all_assumptions_restored": bool(harm_all_fixed),
            "class_with_all_assumptions_restored": cls_all,
            "harm_with_one_restored": single,
            "sufficient_alone": [v for v, h in single.items() if not h]}


def investigate(class_rows, processes=15):
    todo = [(r["controller"], r["idx"], r["seed"]) for r in class_rows if r["class"] == "c_filter"]
    with Pool(processes) as pool:
        out = pool.map(_one, todo)
    return sorted(out, key=lambda r: (r["controller"], r["idx"]))
