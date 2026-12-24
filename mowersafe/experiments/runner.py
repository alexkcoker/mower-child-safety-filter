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
          "nogo_violation", "max_child_speed", "modified_steps", "steps",
          "stop_label", "stop_label_strict", "stop_margin_inner", "stop_cause", "stop_cause_flags",
          "stop_limit", "stop_track_age", "stop_vel_valid", "t_first_modified",
          "stop_hindsight", "t_danger_lead",
          "n_cuts", "t_cut", "n_restarts", "pause_s", "cut_label", "cut_cause", "cut_hindsight", "cut_lead")


def _row(res, keep_ms):
    r = {k: getattr(res, k) for k in FIELDS}
    for k, v in list(r.items()):
        if isinstance(v, float) and not math.isfinite(v):
            r[k] = None
    if keep_ms:
        r["filter_ms"] = [round(x, 4) for x in res.filter_ms]
    return r


def hindsight(cfg, seed, res):
    """Counterfactual label for a filter stop: re-run the same seed, skip the
    stop, keep mowing, and see whether anyone actually comes into danger."""
    if res.stop_label == "needed":
        res.stop_hindsight, res.t_danger_lead = "needed_now", 0.0
        return
    sh = run_trial(replace(cfg, shadow=True), seed)
    if math.isnan(sh.t_shadow_stop) or abs(sh.t_shadow_stop - res.t_stop) > 1e-6:
        res.stop_hindsight = "mismatch"          # counterfactual diverged: reported, never hidden
        return
    if math.isnan(sh.t_danger_after) and res.t_stop >= cfg.world.episode_s - 1.5 * cfg.world.dt:
        res.stop_hindsight = "episode_end"       # stop on the last tick: no time left to observe
        return
    if math.isnan(sh.t_danger_after):
        res.stop_hindsight = "unneeded"
    else:
        res.stop_hindsight = "needed_later"
        res.t_danger_lead = sh.t_danger_after - res.t_stop


def hindsight_cut(cfg, seed, res):
    """Same counterfactual for the first blade pause (blade pause mode)."""
    if res.cut_label == "needed":
        res.cut_hindsight, res.cut_lead = "needed_now", 0.0
        return
    sh = run_trial(replace(cfg, shadow=True), seed)
    if math.isnan(sh.t_shadow_stop) or abs(sh.t_shadow_stop - res.t_cut) > 1e-6:
        res.cut_hindsight = "mismatch"
        return
    if math.isnan(sh.t_danger_after) and res.t_cut >= cfg.world.episode_s - 1.5 * cfg.world.dt:
        res.cut_hindsight = "episode_end"
        return
    if math.isnan(sh.t_danger_after):
        res.cut_hindsight = "unneeded"
    else:
        res.cut_hindsight = "needed_later"
        res.cut_lead = sh.t_danger_after - res.t_cut


def _work(job):
    label, cfg, seeds, keep_ms = job
    out = []
    for s in seeds:
        res = run_trial(cfg, s)
        if cfg.label_stops and res.stop_reason == "STOP_NO_SAFE_OPTION" and getattr(cfg, "hindsight", False):
            hindsight(cfg, s, res)
        if cfg.label_stops and getattr(cfg, "soft_cut", False) and res.n_cuts > 0 and getattr(cfg, "hindsight", False):
            hindsight_cut(cfg, s, res)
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
