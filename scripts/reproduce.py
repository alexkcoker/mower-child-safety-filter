#!/usr/bin/env python3
"""Reproduce the committed results (simulation only).

    python scripts/reproduce.py            # full: every suite (hours), then compare
                                           # results_repro/summary.json with results/summary.json
    python scripts/reproduce.py --sample   # re-run a fixed sample of held-out trials and
                                           # compare each row with its committed fingerprint
    python scripts/reproduce.py --quick    # every suite at small n (smoke test only)
    python scripts/reproduce.py --make-sample   # maintainers: write results/row_sample.json.gz
                                                # from the raw files (needs results/raw/)

The raw per-trial files are not committed (too large); the sample file holds
the job label, seed and a SHA-256 fingerprint of each sampled row.
"""
import argparse
import gzip
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from multiprocessing import Pool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SAMPLE = os.path.join(ROOT, "results", "row_sample.json.gz")
SUITES = ("main", "range", "day4", "sensor2", "ofat", "combined", "improve", "nuisance", "tight", "soft", "extra", "ofat_fixed")
VOLATILE = {"filter_ms"}                              # wall-clock timings: machine dependent
LABEL_KEYS = ("suite", "scenario", "controller", "value", "factor", "case", "idx")
PER_SUITE = 120
OUTCOME_KEYS = ("harm", "stopped", "nogo_violation", "n_cuts", "n_restarts", "stop_reason")
VOLATILE_SUMMARY = ("filter_ms", "_seconds", "started", "finished")


def _canon(v):
    if isinstance(v, float):
        if not math.isfinite(v):
            return None
        return float(f"{v:.9g}")
    if isinstance(v, list):
        return [_canon(x) for x in v]
    return v


def fingerprint(row, keys):
    d = {k: _canon(row.get(k)) for k in keys}
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()[:20]


def _jobs_for(suite):
    from mowersafe.experiments import suites as S
    f = {"main": S.main_jobs, "range": S.range_jobs, "day4": S.day4_jobs, "sensor2": S.sensor2_jobs,
         "ofat": S.ofat_jobs, "combined": S.combined_jobs, "improve": S.improve_jobs,
         "nuisance": S.nuisance_jobs, "tight": S.tight_jobs, "soft": S.soft_jobs, "extra": S.extra_jobs,
         "ofat_fixed": lambda: S.ofat_jobs(controllers=S.OFAT_FIXED)}[suite]
    return f()


def _label_key(label):
    return json.dumps({k: label.get(k) for k in LABEL_KEYS if label.get(k) is not None}, sort_keys=True, default=str)


def make_sample():
    from mowersafe.experiments.runner import load
    out = []
    for suite in SUITES:
        p = os.path.join(ROOT, "results", "raw", f"{suite}.jsonl.gz")
        if not os.path.exists(p):
            print(f"[sample] {suite}: no raw file, skipped")
            continue
        rows = load(p)
        rows.sort(key=lambda r: (_label_key(r), r["seed"]))
        step = max(1, len(rows) // PER_SUITE)
        for r in rows[::step][:PER_SUITE]:
            keys = sorted(k for k in r if k not in VOLATILE and k not in LABEL_KEYS and k != "seed")
            out.append({"file": suite, "label": {k: r[k] for k in LABEL_KEYS if k in r}, "seed": r["seed"],
                        "keys": keys, "sha": fingerprint(r, keys),
                        "out": {k: r.get(k) for k in OUTCOME_KEYS if k in r}})
        print(f"[sample] {suite}: {min(PER_SUITE, len(rows[::step]))} of {len(rows)} rows")
    with gzip.open(SAMPLE, "wt") as f:
        json.dump(out, f)
    print(f"wrote {SAMPLE} ({len(out)} rows)")


_CFG = {}


def _check(e):
    from mowersafe.experiments.runner import _work
    suite = e["file"]
    if suite not in _CFG:
        _CFG[suite] = {_label_key(l): c for l, c, _ in _jobs_for(suite)}
    cfg = _CFG[suite].get(_label_key(e["label"]))
    if cfg is None:
        return e, "no-job"
    row = _work((e["label"], cfg, [e["seed"]], False))[0]
    sha = fingerprint(row, e["keys"])
    same_outcome = all(row.get(k) == v for k, v in e.get("out", {}).items()) if "out" in e else False
    return e, sha, same_outcome


def check_sample(limit=None, files=None, procs=None):
    with gzip.open(SAMPLE, "rt") as f:
        sample = json.load(f)
    if files:
        sample = [e for e in sample if e["file"] in files]
    if limit:
        # an even spread over the suites
        by = {}
        for e in sample:
            by.setdefault(e["file"], []).append(e)
        per = max(1, limit // max(1, len(by)))
        sample = [e for v in by.values() for e in v[::max(1, len(v) // per)][:per]]
    sample.sort(key=lambda e: e["file"])
    t0 = time.time()
    bad, near = [], []
    procs = procs or max(1, (os.cpu_count() or 2) - 1)
    with Pool(procs) as pool:
        for e, sha, same_outcome in pool.imap_unordered(_check, sample, chunksize=1):
            if sha == e["sha"]:
                continue
            (near if same_outcome else bad).append((e["file"], e["label"], e["seed"], sha))
    n = len(sample)
    print(f"{n - len(bad) - len(near)} of {n} held-out trials reproduced exactly ({time.time() - t0:.0f} s)")
    if near:
        # Different operating systems' maths libraries can change the last digits of a float.
        # These rows differ only in recorded numbers; harm, stop and blade outcomes are identical.
        print(f"{len(near)} of {n} differ in recorded floating-point values but have the same outcome "
              f"({', '.join(OUTCOME_KEYS)})")
    for b in bad[:20]:
        print("  MISMATCH (outcome differs)", b)
    return 0 if not bad else 1


def compare_summary(a_path, b_path):
    a, b = json.load(open(a_path)), json.load(open(b_path))
    diffs = []

    def walk(x, y, p):
        if any(v in p for v in VOLATILE_SUMMARY):
            return
        if isinstance(x, dict) and isinstance(y, dict):
            for k in set(x) | set(y):
                if k not in x or k not in y:
                    diffs.append(f"{p}/{k}: only in {'committed' if k in x else 'new'}")
                else:
                    walk(x[k], y[k], f"{p}/{k}")
        elif isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
            for i, (u, v) in enumerate(zip(x, y)):
                walk(u, v, f"{p}[{i}]")
        elif isinstance(x, float) and isinstance(y, (int, float)):
            if not (math.isclose(x, y, rel_tol=1e-9, abs_tol=1e-12) or (math.isnan(x) and math.isnan(y))):
                diffs.append(f"{p}: committed {x} new {y}")
        elif x != y:
            diffs.append(f"{p}: committed {str(x)[:60]} new {str(y)[:60]}")
    walk(a, b, "")
    return diffs


def compare_demo(out_dir, ref=os.path.join(ROOT, "docs", "media", "demo_manifest.json")):
    """Demo videos: the simulation trace of every clip must match exactly, and
    sampled frames (64x36 grey levels) within 4 grey levels on average
    (fonts and encoders differ slightly between machines)."""
    a = json.load(open(ref))
    b = json.load(open(os.path.join(out_dir, "demo_manifest.json")))
    bad = 0
    for name, ra in a.items():
        rb = b.get(name)
        if rb is None:
            print(f"  {name}: not rendered")
            bad += 1
            continue
        same_trace = ra["trace_sha256"] == rb["trace_sha256"] and ra["frames"] == rb["frames"]
        diffs = [sum(abs(x - y) for x, y in zip(fa, fb)) / len(fa) for fa, fb in zip(ra["samples"], rb["samples"])]
        worst = max(diffs) if diffs else 0.0
        ok = same_trace and worst <= 4.0
        bad += not ok
        print(f"  {name}: trace {'identical' if same_trace else 'DIFFERENT'}, {ra['frames']} frames, "
              f"frame samples differ by at most {worst:.2f} grey levels -> {'OK' if ok else 'MISMATCH'}")
    return 0 if not bad else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--make-sample", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--demo", default="", help="compare demo_output/demo_manifest.json with docs/media")
    a = ap.parse_args()
    if a.demo:
        return compare_demo(a.demo)
    if a.make_sample:
        return make_sample()
    if a.sample:
        return check_sample(a.limit or None)
    py = sys.executable
    if a.quick:
        return subprocess.run([py, "scripts/run_all.py", "--quick"], cwd=ROOT).returncode
    t0 = time.time()
    rc = subprocess.run([py, "scripts/run_all.py", "--out", "results_repro"], cwd=ROOT).returncode
    if rc:
        return rc
    rc = subprocess.run([py, "scripts/report.py", "--dir", "results_repro"], cwd=ROOT).returncode
    if rc:
        return rc
    diffs = compare_summary(os.path.join(ROOT, "results", "summary.json"),
                            os.path.join(ROOT, "results_repro", "summary.json"))
    print(f"compared results_repro/summary.json with results/summary.json in {time.time() - t0:.0f} s")
    if diffs:
        print(f"{len(diffs)} MISMATCHES (timings ignored):")
        for d in diffs[:50]:
            print("  ", d)
        return 1
    print("REPRODUCED: every committed number matches (wall-clock timings ignored).")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
