#!/usr/bin/env python3
"""Regenerate every result in results/ (simulation only).

    python3 scripts/run_all.py            # full run (~40-60 min on 16 cores)
    python3 scripts/run_all.py --quick    # small n, about 2.5 min, writes results_quick/

All numbers quoted in README.md and docs/ come from files this script writes.
"""
import os

# one BLAS thread per worker process (the runner already uses every core)
for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "1")

import argparse  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import sys  # noqa: E402
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mowersafe.experiments import adversarial, suites                      # noqa: E402
from mowersafe.experiments.runner import run_jobs                           # noqa: E402
from mowersafe.sim import run_trial                                         # noqa: E402

CLASSIFY_CONTROLLERS = ("pcbf", "pcbf2", "pcbf_tight", "pcbf_tight_soft")


def _classify(args):
    cfg, seed, label = args
    return label, seed, suites.classify(cfg, seed)


def classify_rows(jobs, rows, procs):
    cfg_of = {json.dumps(l, sort_keys=True, default=str): c for l, c, _ in jobs}
    keys_of = {}
    for l, _, _ in jobs:
        keys_of.setdefault(l["suite"], tuple(l))
    todo = []
    for r in rows:
        if r["harm"] and r["controller"] in CLASSIFY_CONTROLLERS:
            label = {k: r[k] for k in keys_of[r["suite"]]}
            todo.append((cfg_of[json.dumps(label, sort_keys=True, default=str)], r["seed"], label))
    out = []
    with Pool(procs) as pool:
        for label, seed, cls in pool.imap_unordered(_classify, todo, chunksize=20):
            out.append({**label, "seed": seed, "class": cls})
    out.sort(key=lambda e: (json.dumps(e, sort_keys=True, default=str)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--procs", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    q = a.quick
    out = a.out or ("results_quick" if q else "results")
    raw = os.path.join(out, "raw")
    os.makedirs(raw, exist_ok=True)
    N = dict(main=60 if q else 5000, rng=40 if q else 1000, day4=40 if q else 5000,
             s2=40 if q else 5000, ofat=12 if q else 500, comb=120 if q else 10000,
             adv=40 if q else 600, within=60 if q else 3000)
    NN = dict(n_cell=2, n_turn_cell=1, n_harm=20, n_whatif_cell=1, n_whatif_harm=10) if q else {}
    NT = dict(n_main=30, n_day4=20, n_comb=60) if q else {}
    NS = dict(n_cell=1, n_turn_cell=1, n_harm=10, n_main=20, n_day4=10, n_comb=40) if q else {}
    NE = dict(n_cell=1, n_harm=10, n_main=10, n_frozen=10) if q else {}
    only = set(a.only.split(",")) if a.only else None
    if not only or "tests" in only:
        import subprocess
        rc = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests",
                             f"--junitxml={os.path.join(out, 'pytest.xml')}"]).returncode
        print("[tests] exit code", rc, flush=True)
        if rc != 0 and q:
            sys.exit(rc)
    meta = {"quick": q, "n": N, "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    plan = [("main", suites.main_jobs(N["main"]), True),
            ("range", suites.range_jobs(N["rng"]), False),
            ("day4", suites.day4_jobs(N["day4"]), False),
            ("sensor2", suites.sensor2_jobs(N["s2"]), False),
            ("ofat", suites.ofat_jobs(N["ofat"]), False),
            ("combined", suites.combined_jobs(N["comb"]), False),
            ("improve", suites.improve_jobs(40 if q else 2000), False),
            ("nuisance", suites.nuisance_jobs(**NN), False),
            ("tight", suites.tight_jobs(**NT), False),
            ("soft", suites.soft_jobs(**NS), False),
            ("extra", suites.extra_jobs(**NE), False),
            ("ofat_fixed", suites.ofat_jobs(N["ofat"], controllers=suites.OFAT_FIXED), False)]
    if not only or "stopping" in only:
        from mowersafe.danger import stopping_table, velocity_window_table
        with open(os.path.join(out, "stopping_distance.json"), "w") as f:
            json.dump(stopping_table(), f, indent=1)
        with open(os.path.join(out, "velocity_window.json"), "w") as f:
            json.dump(velocity_window_table(), f, indent=1)
        print("[stopping] table written", flush=True)
    for name, jobs, keep_ms in plan:
        if only and name not in only:
            continue
        t0 = time.time()
        print(f"[{name}] {sum(len(list(s)) for _, _, s in jobs)} trials", flush=True)
        rows = run_jobs(jobs, os.path.join(raw, f"{name}.jsonl.gz"), processes=a.procs, keep_ms=keep_ms)
        if name in ("tight", "soft"):
            # the new variant's harms: classes and the class (c) investigation
            cls = classify_rows([j for j in jobs if j[0]["suite"] in ("main", "day4", "combined")],
                                [r for r in rows if r["suite"] in ("main", "day4", "combined")], a.procs)
            with open(os.path.join(raw, f"{name}_classes.json"), "w") as f:
                json.dump(cls, f)
            from mowersafe.experiments.investigate import investigate
            inv = investigate([c for c in cls if c["suite"] == "combined"], a.procs)
            with open(os.path.join(raw, f"{name}_c_investigation.json"), "w") as f:
                json.dump(inv, f, indent=1)
        if only and name in ("main", "day4", "combined", "sensor2"):
            cls = classify_rows(jobs, rows, a.procs)
            with open(os.path.join(raw, f"{name}_classes.json"), "w") as f:
                json.dump(cls, f)
        meta[f"{name}_seconds"] = round(time.time() - t0, 1)
        print(f"[{name}] done in {time.time()-t0:.0f}s", flush=True)
    if not only or "reclassify" in only:
        # re-run failure classification from stored raw rows (no new trials)
        t0 = time.time()
        for name, jobs, _ in plan:
            if name in ("main", "day4", "combined", "sensor2") and (not only or "reclassify" in only):
                from mowersafe.experiments.runner import load
                rows = load(os.path.join(raw, f"{name}.jsonl.gz"))
                cls = classify_rows(jobs, rows, a.procs)
                with open(os.path.join(raw, f"{name}_classes.json"), "w") as f:
                    json.dump(cls, f)
                print(f"[classify {name}] {len(cls)} harms", flush=True)
        meta["classify_seconds"] = round(time.time() - t0, 1)
    if not only or "investigate" in only:
        # every class (c) case in the combined suite: which assumption caused it
        from mowersafe.experiments.investigate import investigate
        t0 = time.time()
        inv = investigate(json.load(open(os.path.join(raw, "combined_classes.json"))), a.procs)
        with open(os.path.join(raw, "c_investigation.json"), "w") as f:
            json.dump(inv, f, indent=1)
        meta["investigate_seconds"] = round(time.time() - t0, 1)
        print(f"[investigate] {len(inv)} class (c) cases", flush=True)
    if not only or "adversarial" in only:
        t0 = time.time()
        res = {c: adversarial.search(c, n_random=N["adv"], processes=a.procs) for c in ("pcbf", "pcbf2")}
        res["within_assumptions"] = adversarial.within_assumption_search("pcbf", N["within"], a.procs)
        harms = res["within_assumptions"]["harms"]
        cls = []
        for sc, dev, seed in harms:
            cfg = adversarial.make_cfg("pcbf", sc, dev)
            cls.append({"scenario": sc, "dev": dev, "seed": seed, "class": suites.classify(cfg, seed)})
        res["within_assumptions"]["classes"] = cls
        with open(os.path.join(raw, "adversarial.json"), "w") as f:
            json.dump(res, f, indent=1)
        meta["adversarial_seconds"] = round(time.time() - t0, 1)
    meta["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    mp = os.path.join(out, "run_meta.json")
    old = json.load(open(mp)) if os.path.exists(mp) else {}
    old.update(meta)
    with open(mp, "w") as f:
        json.dump(old, f, indent=1)
    print("done", json.dumps(meta))


if __name__ == "__main__":
    main()
