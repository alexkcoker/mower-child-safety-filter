#!/usr/bin/env python3
"""Mechanism of the blade-pause filter errors (simulation).

Reads results/raw/soft_c_investigation.json, takes every combined trial whose
harm remains with all assumptions restored and is classified as a filter error
(class c), re-runs it with the assumptions restored under the tight-reach
filter with blade pause and without it (stop and lock), and records whether
the blade had restarted on its own before the harm. Writes
results/soft_mechanism.json, which report.py merges into the summary.

    python scripts/soft_mechanism.py
"""
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from mowersafe.experiments.investigate import _fix                                    # noqa: E402
from mowersafe.experiments.suites import assumption_violations, cfg_for, sample_combined  # noqa: E402
from mowersafe.sim import run_trial                                                    # noqa: E402


def main():
    inv = json.load(open(os.path.join(ROOT, "results", "raw", "soft_c_investigation.json")))
    cases = [r for r in inv if r["harm_with_all_assumptions_restored"]
             and r["class_with_all_assumptions_restored"] == "c_filter"]
    rows = []
    for c in cases:
        kw = sample_combined(int(c["idx"]))
        for v in assumption_violations(kw):
            kw = _fix(kw, v)
        soft = run_trial(cfg_for("pcbf_tight_soft", **kw), c["seed"])
        lock = run_trial(cfg_for("pcbf_tight", **kw), c["seed"])
        restarted = bool(soft.n_restarts) and soft.t_restart == soft.t_restart and soft.t_restart < soft.t_harm
        rows.append({"idx": c["idx"], "seed": c["seed"], "scenario": kw["scenario"],
                     "harm_blade_pause": bool(soft.harm), "harm_stop_and_lock": bool(lock.harm),
                     "blade_restarted_before_harm": restarted, "harm_kind": soft.harm_kind})
    out = {"n": len(rows),
           "harm_blade_pause": sum(r["harm_blade_pause"] for r in rows),
           "harm_stop_and_lock": sum(r["harm_stop_and_lock"] for r in rows),
           "restarted_before_harm": sum(r["blade_restarted_before_harm"] for r in rows),
           "no_restart": sum(not r["blade_restarted_before_harm"] for r in rows),
           "scenarios": dict(collections.Counter(r["scenario"] for r in rows)),
           "cases": rows}
    p = os.path.join(ROOT, "results", "soft_mechanism.json")
    with open(p, "w") as f:
        json.dump(out, f, indent=1)
    print(f"wrote {p}: {out['n']} cases, harm with blade pause {out['harm_blade_pause']}, "
          f"with stop and lock {out['harm_stop_and_lock']}, restarted first {out['restarted_before_harm']}")


if __name__ == "__main__":
    main()
