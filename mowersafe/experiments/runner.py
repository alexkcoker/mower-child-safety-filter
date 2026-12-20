"""Parallel trial runner. Every controller sees exactly the same seeds."""
from __future__ import annotations

import gzip
import json
import math
import os
import time
from dataclasses import asdict, replace
from multiprocessing import Pool

from ..sim import TrialConfig, run_trial

LABEL_KEYS = ("suite", "scenario", "controller", "factor", "value", "case", "sensors", "idx")
FIELDS = ("harm", "t_harm", "harm_kind", "min_dist_hazard", "stopped", "t_stop", "stop_reason",
          "t_first_visible", "t_first_detect", "t_blade_stopped", "t_alert", "t_closest", "area_m2",
          "nogo_violation", "max_child_speed", "modified_steps", "steps")


def _row(res, keep_ms):
    r = {k: getattr(res, k) for k in FIELDS}
    for k, v in list(r.items()):
        if isinstance(v, float) and not math.isfinite(v):
            r[k] = None
    if keep_ms:
        r["filter_ms"] = [round(x, 4) for x in res.filter_ms]
    return r


def _work(job):
    label, cfg, seeds, keep_ms = job
    out = []
    for s in seeds:
        res = run_trial(cfg, s)
        row = _row(res, keep_ms)
        row["seed"] = s
        row.update(label)
        out.append(row)
    return out


def run_jobs(jobs, out_path=None, processes=None, chunk=50, keep_ms=False, verbose=True):
    """jobs: list of (label: dict, cfg: TrialConfig, seeds: list[int])."""
    tasks = []
    for label, cfg, seeds in jobs:
        seeds = list(seeds)
        for i in range(0, len(seeds), chunk):
            tasks.append((label, cfg, seeds[i:i + chunk], keep_ms))
    processes = processes or max(1, (os.cpu_count() or 2) - 1)
    rows = []
    t0 = time.time()
    with Pool(processes) as pool:
        for i, part in enumerate(pool.imap_unordered(_work, tasks, chunksize=1)):
            rows.extend(part)
            if verbose and (i + 1) % max(1, len(tasks) // 10) == 0:
                print(f"  {i+1}/{len(tasks)} chunks, {len(rows)} trials, {time.time()-t0:.0f}s", flush=True)
    rows.sort(key=lambda r: (json.dumps({k: v for k, v in r.items() if k in LABEL_KEYS}, sort_keys=True, default=str), r["seed"]))
    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with gzip.open(out_path, "wt") as f:
            for r in rows:
                f.write(json.dumps(r, default=str) + "\n")
    return rows


def load(path):
    with gzip.open(path, "rt") as f:
        return [json.loads(l) for l in f]
