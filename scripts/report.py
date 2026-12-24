#!/usr/bin/env python3
"""Build results/summary.json, results/tables/*.md and results/figures/*.png
from the raw files written by run_all.py. No number is typed by hand."""
import argparse
import collections
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import matplotlib                                           # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt                             # noqa: E402
import numpy as np                                          # noqa: E402

from mowersafe.config import parameter_table_markdown       # noqa: E402
from mowersafe.experiments.runner import load               # noqa: E402
from mowersafe.experiments.stats import pct, wilson         # noqa: E402
from mowersafe.experiments.suites import (ABLATIONS, CONTROLLERS, MAIN, MAIN_NAMES,  # noqa: E402
                                          assumption_violations, sample_combined)

CNAME = {"none": "No filter", "fixed3": "Fixed stop 3 m", "fixed5": "Fixed stop 5 m",
         "fixed8": "Fixed stop 8 m", "cbf_plain": "Plain CBF", "pcbf": "Predictive CBF (1 sensor)",
         "pcbf2": "Predictive CBF (2 sensors)", "pcbf_no_noise": "PCBF - no noise margin",
         "pcbf_no_latency": "PCBF - no latency comp.", "pcbf_no_accel": "PCBF - no accel bound",
         "pcbf_tight": "Predictive CBF, tight reach (new)"}
COLOR = {"pcbf": "#257de0", "fixed3": "#f47230", "pcbf2": "#00b894", "fixed5": "#f2a600",
         "fixed8": "#ee7fac", "cbf_plain": "#6a4ce2", "none": "#9c9c9c",
         "pcbf_no_noise": "#008a17", "pcbf_no_latency": "#ec4647", "pcbf_no_accel": "#666666"}
MARK = {"none": "x", "fixed3": "s", "fixed8": "^", "cbf_plain": "D", "pcbf": "o", "pcbf2": "o"}
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"


def rate(k, n):
    p, lo, hi = wilson(k, n)
    return {"k": k, "n": n, "p": p, "lo": lo, "hi": hi}


def fr(r, d=1):
    if r["n"] == 0:
        return "n/a"
    return f"{100*r['p']:.{d}f}% [{100*r['lo']:.{d}f}, {100*r['hi']:.{d}f}]"


def key_of(r, keys):
    return tuple(str(r.get(k)) for k in keys)


def summarize(rows, keys, ms=False):
    """Group by keys (+controller). Unneeded stop = stop in a trial where the
    no-filter run with the same seed and condition caused no harm."""
    base = {}
    for r in rows:
        if r["controller"] == "none":
            base[key_of(r, keys) + (r["seed"],)] = r
    g = collections.defaultdict(list)
    for r in rows:
        g[key_of(r, keys) + (r["controller"],)].append(r)
    out = {}
    for k, rs in g.items():
        n = len(rs)
        harm = sum(1 for r in rs if r["harm"])
        hit = sum(1 for r in rs if r["harm"] or r.get("nogo_violation"))
        stopped = sum(1 for r in rs if r["stopped"])
        un_n = un_k = 0
        for r in rs:
            b = base.get(key_of(r, keys) + (r["seed"],))
            if b is not None and not b["harm"]:
                un_n += 1
                un_k += 1 if r["stopped"] else 0
        det_blade = [r["t_blade_stopped"] - r["t_first_detect"] for r in rs
                     if r["t_blade_stopped"] is not None and r["t_first_detect"] is not None
                     and r["t_blade_stopped"] >= r["t_first_detect"]]
        lead = [r["t_closest"] - r["t_alert"] for r in rs
                if r["t_alert"] is not None and r["t_closest"] is not None]
        md = [r["min_dist_hazard"] for r in rs if r["min_dist_hazard"] is not None]
        e = {"harm": rate(harm, n), "hit": rate(hit, n), "stopped": rate(stopped, n),
             "unneeded": rate(un_k, un_n),
             "nogo_violation": rate(sum(1 for r in rs if r.get("nogo_violation")), n),
             "min_dist_med": pct(md, 50), "min_dist_p5": pct(md, 5),
             "det_to_blade_med": pct(det_blade, 50), "det_to_blade_p95": pct(det_blade, 95),
             "alert_lead_med": pct(lead, 50), "alert_lead_p5": pct(lead, 5),
             "area_mean": sum(r["area_m2"] for r in rs) / n}
        if ms:
            allms = [x for r in rs for x in r.get("filter_ms", [])]
            e["filter_ms_med"] = pct(allms, 50)
            e["filter_ms_p99"] = pct(allms, 99)
            e["filter_ms_n"] = len(allms)
        out[k] = e
    return out


def f2(x, d=2):
    return "n/a" if x is None or (isinstance(x, float) and not math.isfinite(x)) else f"{x:.{d}f}"


def style(ax, title, xlabel, ylabel):
    ax.set_title(title, color=TEXT, fontsize=11, loc="left")
    ax.set_xlabel(xlabel, color=TEXT2, fontsize=9)
    ax.set_ylabel(ylabel, color=TEXT2, fontsize=9)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=TEXT2, labelsize=8)


def line_chart(path, title, xlabel, xs, series, ylabel="Harm rate (%)", note="Simulation only. Bands: 95% Wilson CI."):
    fig, ax = plt.subplots(figsize=(8.4, 4.0), dpi=130)
    for c, pts in series.items():
        x = [p[0] for p in pts]
        y = [100 * p[1]["p"] for p in pts]
        lo = [100 * p[1]["lo"] for p in pts]
        hi = [100 * p[1]["hi"] for p in pts]
        ax.fill_between(x, lo, hi, color=COLOR[c], alpha=0.15, linewidth=0)
        ax.plot(x, y, color=COLOR[c], linewidth=2, marker=MARK.get(c, "o"), markersize=5,
                linestyle="--" if c == "pcbf2" else "-", label=CNAME[c], zorder=3 if c.startswith("pcbf") else 2)
    style(ax, title, xlabel, ylabel)
    ax.set_ylim(-3, 103)
    ax.legend(fontsize=7, frameon=False, loc="upper left", bbox_to_anchor=(1.01, 1.0))
    fig.text(0.01, 0.01, note, fontsize=7, color=TEXT2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def bar_chart(path, title, groups, ctrls, metric, ylabel):
    fig, ax = plt.subplots(figsize=(8.0, 4.0), dpi=130)
    w = 0.8 / len(ctrls)
    for j, c in enumerate(ctrls):
        xs, ys, el, eh = [], [], [], []
        for i, (gname, d) in enumerate(groups):
            e = d.get(c)
            if e is None or e[metric]["n"] == 0:
                continue
            xs.append(i + (j - (len(ctrls) - 1) / 2) * w)
            ys.append(100 * e[metric]["p"])
            el.append(max(0.0, 100 * (e[metric]["p"] - e[metric]["lo"])))
            eh.append(max(0.0, 100 * (e[metric]["hi"] - e[metric]["p"])))
        ax.bar(xs, ys, width=w * 0.92, color=COLOR[c], label=CNAME[c], edgecolor="white", linewidth=1)
        ax.errorbar(xs, ys, yerr=[el, eh], fmt="none", ecolor="#444444", elinewidth=0.8, capsize=1.5)
    ax.set_xticks(range(len(groups)))
    ax.set_xticklabels([g for g, _ in groups], fontsize=8)
    style(ax, title, "", ylabel)
    ax.set_ylim(0, 105)
    ax.legend(fontsize=7, frameon=False, ncol=2, loc="upper left")
    fig.text(0.01, 0.01, "Simulation only. Error bars: 95% Wilson CI.", fontsize=7, color=TEXT2)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def class_counts(cls_rows, keys):
    out = collections.defaultdict(collections.Counter)
    for c in cls_rows:
        out[tuple(str(c.get(k)) for k in keys) + (c["controller"],)][c["class"]] += 1
    return out


NCOL = {"pcbf": "#257de0", "pcbf_tight": "#f47230"}   # validated pair (slots 1, 2); used only in these charts
NMARK = {"pcbf": "o", "pcbf_tight": "D"}


def nuis_stats(rs):
    n = len(rs)
    fstop = [r for r in rs if r["stop_reason"] == "STOP_NO_SAFE_OPTION"]
    lab = collections.Counter(r["stop_hindsight"] for r in fstop)
    other = sum(1 for r in rs if r["stopped"] and r["stop_reason"] != "STOP_NO_SAFE_OPTION")
    lead = [r["t_danger_lead"] for r in fstop if r["stop_hindsight"] == "needed_later" and r["t_danger_lead"] is not None]
    kept = sum(1 for r in rs if r["modified_steps"] > 0 and not r["stopped"])
    return {"n": n, "harm": rate(sum(1 for r in rs if r["harm"]), n),
            "stopped": rate(sum(1 for r in rs if r["stopped"]), n),
            "unneeded": rate(lab["unneeded"], n), "needed_now": rate(lab["needed_now"], n),
            "needed_later": rate(lab["needed_later"], n), "mismatch": lab["mismatch"],
            "episode_end": lab["episode_end"],
            "unlabelled": lab[""], "other_stops": other, "lead_med": pct(lead, 50), "lead_p95": pct(lead, 95),
            "kept_going_after_steering": kept}


def nuisance_section(raw, fig, S, T):
    """Unneeded stops (RESULTS section 9). Labels: needed_now = someone in
    danger at the stop; needed_later = with the stop skipped and mowing
    continued, someone came into danger; unneeded = nobody ever did."""
    from mowersafe.experiments.suites import (NUIS_BLADES, NUIS_CONTROLLERS, NUIS_OFFSETS, NUIS_SPEEDS,
                                              nuisance_whatifs)
    p = os.path.join(raw, "nuisance.jsonl.gz")
    if not os.path.exists(p):
        return
    rows = load(p)
    sp = os.path.join(os.path.dirname(raw), "stopping_distance.json")
    if os.path.exists(sp):
        st = json.load(open(sp))
        S["stopping"] = st
        L = ["| Blade stop (s) | Mower harmless after (s) | Mower braking distance (m) | Person | In danger within (m, truth) | Current filter stops at (m) | New filter stops at (m) |",
             "|---|---|---|---|---|---|---|"]
        for r in st:
            L.append(f"| {r['blade_s']} | {r['hazard_s']} | {r['mower_stop_m']} | {r['person']} | {r['danger_m']} | "
                     f"{r['trigger_pcbf_m']} | {r['trigger_pcbf_tight_m']} |")
        T["stopping_distance"] = "\n".join(L)
    vp = os.path.join(os.path.dirname(raw), "velocity_window.json")
    if os.path.exists(vp):
        vw = json.load(open(vp))
        S["velocity_window"] = {str(r["window_s"]): r for r in vw}
        L = ["| Velocity window (s) | Readings | Noise term k·sigma_v (m/s) | Lag term a_max·window/2 (m/s) | Guaranteed error e_v (m/s) |",
             "|---|---|---|---|---|"]
        for r in vw:
            L.append(f"| {r['window_s']} | {r['readings']} | {r['noise_term']} | {r['lag_term']} | {r['e_v']} |")
        T["velocity_window"] = "\n".join(L)
    g = collections.defaultdict(list)
    for r in rows:
        g[(r["suite"], r["scenario"], r["controller"], str(r.get("value")), str(r.get("factor")),
           str(r.get("case")))].append(r)
    N = {}
    # grid, aggregated over speeds (per offset) and over everything (per blade)
    for sc in ("passes", "pass_turn"):
        for c in NUIS_CONTROLLERS:
            for tb in NUIS_BLADES:
                allr = []
                for off in NUIS_OFFSETS:
                    rs = [r for v in NUIS_SPEEDS for r in g[("nuis_grid", sc, c, str(tb), str(off), str(v))]]
                    allr += rs
                    N[f"grid|{sc}|{c}|{tb}|{off}"] = nuis_stats(rs)
                    for v in NUIS_SPEEDS:
                        N[f"cell|{sc}|{c}|{tb}|{off}|{v}"] = nuis_stats(g[("nuis_grid", sc, c, str(tb), str(off), str(v))])
                N[f"grid|{sc}|{c}|{tb}|all"] = nuis_stats(allr)
                inr = [r for r in allr if r["factor"] <= 10]
                N[f"grid|{sc}|{c}|{tb}|in_range"] = nuis_stats(inr)
                fst = [r for r in allr if r["stop_hindsight"] == "unneeded"]
                N[f"cause|{sc}|{c}|{tb}"] = {"n": len(fst),
                                              "primary": dict(collections.Counter(r["stop_cause"] for r in fst)),
                                              "flags": dict(collections.Counter(r["stop_cause_flags"] for r in fst)),
                                              "limit": dict(collections.Counter(r["stop_limit"] for r in fst)),
                                              "vel_known": sum(1 for r in fst if r["stop_vel_valid"])}
    for sc in ("runs_at", "dart", "pass_turn"):
        for c in NUIS_CONTROLLERS:
            for tb in NUIS_BLADES:
                N[f"harm|{sc}|{c}|{tb}"] = nuis_stats(g[("nuis_harm", sc, c, str(tb), "None", "None")])
    for name in nuisance_whatifs():
        allr = []
        for off in NUIS_OFFSETS:
            rs = [r for v in NUIS_SPEEDS for r in g[("nuis_whatif_grid", "passes", "pcbf_tight", str(v), str(off), name)]]
            allr += rs
            N[f"whatif_grid|{name}|{off}"] = nuis_stats(rs)
        N[f"whatif_grid|{name}|all"] = nuis_stats(allr)
        for sc in ("runs_at", "dart", "pass_turn"):
            N[f"whatif_harm|{name}|{sc}"] = nuis_stats(g[("nuis_whatif_harm", sc, "pcbf_tight", "None", "None", name)])
    S["nuis"] = N
    S["trials"]["nuisance"] = len(rows)

    # tables
    L = []
    for tb in NUIS_BLADES:
        L += [f"**Blade stops in {tb} s** (children passing, n = {N[f'grid|passes|pcbf|{tb}|3']['n']} per offset per "
              "controller, 4 speeds pooled; same seeds for both)", "",
              "| Passing distance (m) | Unneeded stops, current | Unneeded stops, new | Needed stops (later), current | Needed stops (later), new | Harm, current | Harm, new |",
              "|---|---|---|---|---|---|---|"]
        for off in NUIS_OFFSETS:
            a_, b_ = N[f"grid|passes|pcbf|{tb}|{off}"], N[f"grid|passes|pcbf_tight|{tb}|{off}"]
            L.append(f"| {off} | {fr(a_['unneeded'])} | {fr(b_['unneeded'])} | {fr(a_['needed_later'], 0)} | "
                     f"{fr(b_['needed_later'], 0)} | {fr(a_['harm'])} | {fr(b_['harm'])} |")
        L.append("")
    T["nuisance_grid"] = "\n".join(L)
    L = ["| Passing distance (m) | " + " | ".join(f"{v:g} m/s" for v in NUIS_SPEEDS) + " |",
         "|---|" + "---|" * len(NUIS_SPEEDS)]
    for off in NUIS_OFFSETS:
        L.append(f"| {off} | " + " | ".join(
            f"{100*N[f'cell|passes|pcbf|1.5|{off}|{v}']['unneeded']['p']:.0f}% → {100*N[f'cell|passes|pcbf_tight|1.5|{off}|{v}']['unneeded']['p']:.0f}%"
            for v in NUIS_SPEEDS) + " |")
    T["nuisance_speed"] = "\n".join(L)
    L = ["| Test | Blade stop (s) | Harm, current [95% CI] | Harm, new [95% CI] | n per controller | Stopped, current | Stopped, new |",
         "|---|---|---|---|---|---|---|"]
    names = {"runs_at": "Runs at mower", "dart": "Sudden turn (dart)", "pass_turn": "Passes, then turns at the mower"}
    for sc in ("runs_at", "dart", "pass_turn"):
        for tb in NUIS_BLADES:
            a_, b_ = N[f"harm|{sc}|pcbf|{tb}"], N[f"harm|{sc}|pcbf_tight|{tb}"]
            L.append(f"| {names[sc]} | {tb} | {fr(a_['harm'], 2)} | {fr(b_['harm'], 2)} | {a_['n']} | "
                     f"{fr(a_['stopped'])} | {fr(b_['stopped'])} |")
    for tb in NUIS_BLADES:
        a_, b_ = N[f"grid|pass_turn|pcbf|{tb}|all"], N[f"grid|pass_turn|pcbf_tight|{tb}|all"]
        L.append(f"| Passes at 3-12 m, then turns (grid) | {tb} | {fr(a_['harm'], 2)} | {fr(b_['harm'], 2)} | {a_['n']} | "
                 f"{fr(a_['stopped'])} | {fr(b_['stopped'])} |")
    T["nuisance_harm"] = "\n".join(L)
    L = ["| Cause (primary) | " + " | ".join(f"current, {tb} s | new, {tb} s" for tb in NUIS_BLADES) + " |",
         "|---|" + "---|" * (2 * len(NUIS_BLADES))]
    causes = ["decay condition", "coasting", "latency", "noise margin", "speed bound", "acceleration bound", ""]
    for cz in causes:
        cells = []
        for tb in NUIS_BLADES:
            for c in NUIS_CONTROLLERS:
                e = N[f"cause|passes|{c}|{tb}"]
                cells.append(f"{e['primary'].get(cz, 0)}")
        L.append(f"| {cz or '(not attributed)'} | " + " | ".join(cells) + " |")
    L.append("| **unneeded stops** | " + " | ".join(str(N[f"cause|passes|{c}|{tb}"]["n"]) for tb in NUIS_BLADES
                                                     for c in NUIS_CONTROLLERS) + " |")
    T["nuisance_causes"] = "\n".join(L)
    L = ["| Variant (new filter, blade 1.5 s) | Unneeded stops, passing grid | Harm, runs at | Harm, dart | Harm, passes then turns |",
         "|---|---|---|---|---|"]
    base = (f"| As designed | {fr(N['grid|passes|pcbf_tight|1.5|all']['unneeded'])} | "
            f"{fr(N['harm|runs_at|pcbf_tight|1.5']['harm'], 2)} | {fr(N['harm|dart|pcbf_tight|1.5']['harm'], 2)} | "
            f"{fr(N['harm|pass_turn|pcbf_tight|1.5']['harm'], 2)} |")
    L.append(base)
    for name in nuisance_whatifs():
        L.append(f"| {name} | {fr(N[f'whatif_grid|{name}|all']['unneeded'])} | "
                 f"{fr(N[f'whatif_harm|{name}|runs_at']['harm'], 2)} | {fr(N[f'whatif_harm|{name}|dart']['harm'], 2)} | "
                 f"{fr(N[f'whatif_harm|{name}|pass_turn']['harm'], 2)} |")
    T["nuisance_whatif"] = "\n".join(L)

    # chart: unneeded stops vs passing distance, one panel per blade time
    fig_, axes = plt.subplots(1, len(NUIS_BLADES), figsize=(10.5, 3.4), sharey=True, dpi=150)
    for ax, tb in zip(axes, NUIS_BLADES):
        for c in NUIS_CONTROLLERS:
            ys = [N[f"grid|passes|{c}|{tb}|{o}"]["unneeded"] for o in NUIS_OFFSETS]
            y = [100 * e["p"] for e in ys]
            ax.fill_between(NUIS_OFFSETS, [100 * e["lo"] for e in ys], [100 * e["hi"] for e in ys],
                            color=NCOL[c], alpha=0.15, linewidth=0)
            ax.plot(NUIS_OFFSETS, y, color=NCOL[c], marker=NMARK[c], markersize=4, linewidth=2,
                    label="current filter" if c == "pcbf" else "new filter")
        ax.axvline(10, color="#bbbbbb", linewidth=1, linestyle=":")
        ax.text(10.15, 92, "sensor\nrange", color=TEXT2, fontsize=7, va="top")
        style(ax, f"Blade stops in {tb} s", "Passing distance (m)", "Unneeded stops (%)" if tb == NUIS_BLADES[0] else "")
        ax.set_ylim(-3, 103)
        ax.set_xticks(NUIS_OFFSETS)
    axes[0].legend(frameon=False, fontsize=8, loc="center left")
    fig_.text(0.01, 0.005, "Simulation only. A stop is unneeded if, with the stop skipped and mowing continued, no child ever came "
              "into danger (both speed and acceleration limits). Bands: 95% Wilson CI.", fontsize=7, color=TEXT2)
    fig_.tight_layout(rect=(0, 0.04, 1, 1))
    fig_.savefig(os.path.join(fig, "unneeded_by_offset.png"))
    plt.close(fig_)


def tight_section(raw, S, T):
    """The new filter on the main, day-4 and combined suites (same seeds)."""
    p = os.path.join(raw, "tight.jsonl.gz")
    if not os.path.exists(p):
        return
    tr = load(p)
    S["trials"]["tight"] = len(tr)
    out = {}
    main_rows = [r for r in load(os.path.join(raw, "main.jsonl.gz")) if r["controller"] in ("none", "pcbf", "fixed8")]
    m = summarize(main_rows + [r for r in tr if r["suite"] == "main"], ["scenario"])
    L = ["| Scenario | Harm, current [95% CI] | Harm, new [95% CI] | Unneeded stops, current | Unneeded stops, new | Unneeded stops, fixed 8 m |",
         "|---|---|---|---|---|---|"]
    for sc in MAIN:
        a_, b_, f_ = m[(sc, "pcbf")], m[(sc, "pcbf_tight")], m[(sc, "fixed8")]
        out[f"main|{sc}|pcbf"], out[f"main|{sc}|pcbf_tight"] = a_, b_
        L.append(f"| {MAIN_NAMES[sc]} | {fr(a_['harm'], 2)} | {fr(b_['harm'], 2)} | {fr(a_['unneeded'])} | "
                 f"{fr(b_['unneeded'])} | {fr(f_['unneeded'])} |")
    T["tight_main"] = "\n".join(L)
    from mowersafe.experiments.suites import day4_cases
    d4_rows = [r for r in load(os.path.join(raw, "day4.jsonl.gz")) if r["controller"] in ("none", "pcbf", "pcbf2")]
    d4 = summarize(d4_rows + [r for r in tr if r["suite"] == "day4"], ["case"])
    L = ["| Case | Harm or no-go entry, current | Harm or no-go entry, new | Stopped, current | Stopped, new |",
         "|---|---|---|---|---|"]
    for case in day4_cases():
        a_, b_ = d4[(case, "pcbf")], d4[(case, "pcbf_tight")]
        out[f"day4|{case}|pcbf"], out[f"day4|{case}|pcbf_tight"] = a_, b_
        L.append(f"| {case} | {fr(a_['hit'])} | {fr(b_['hit'])} | {fr(a_['stopped'])} | {fr(b_['stopped'])} |")
    T["tight_day4"] = "\n".join(L)
    cb_rows = [r for r in load(os.path.join(raw, "combined.jsonl.gz")) if r["controller"] in ("none", "pcbf")]
    cs = summarize(cb_rows + [r for r in tr if r["suite"] == "combined"], [])
    out["combined|pcbf"], out["combined|pcbf_tight"] = cs[("pcbf",)], cs[("pcbf_tight",)]
    # paired on the same trial: newly harmed / newly safe, and whether any
    # filter assumption was violated in the newly harmed trials
    old_h = {r["idx"]: r["harm"] for r in cb_rows if r["controller"] == "pcbf"}
    worse = [r["idx"] for r in tr if r["suite"] == "combined" and r["harm"] and not old_h[r["idx"]]]
    better = [r["idx"] for r in tr if r["suite"] == "combined" and not r["harm"] and old_h[r["idx"]]]
    wv = collections.Counter()
    within = 0
    for i in worse:
        v = assumption_violations(sample_combined(int(i)))
        within += not v
        for x in v:
            wv[x] += 1
    out["combined_paired"] = {"newly_harmed": len(worse), "newly_safe": len(better),
                              "newly_harmed_within_assumptions": within, "violations": dict(wv)}
    cp = os.path.join(raw, "tight_classes.json")
    cl = json.load(open(cp)) if os.path.exists(cp) else []
    out["combined_classes"] = dict(collections.Counter(c["class"] for c in cl if c["suite"] == "combined"))
    out["main_classes"] = {sc: dict(collections.Counter(c["class"] for c in cl if c["suite"] == "main"
                                                          and c.get("scenario") == sc)) for sc in MAIN}
    ip = os.path.join(raw, "tight_c_investigation.json")
    inv = json.load(open(ip)) if os.path.exists(ip) else []
    persist = [r for r in inv if r["harm_with_all_assumptions_restored"]]
    out["c_investigation"] = {
        "n": len(inv), "reproduced": sum(r["harm_reproduced"] for r in inv),
        "removed_by_restoring_all": sum(not r["harm_with_all_assumptions_restored"] for r in inv),
        "persist_after_restoring_all": len(persist),
        "persist_classes": dict(collections.Counter(r["class_with_all_assumptions_restored"] for r in persist)),
        "persist_still_c": [r for r in persist if r["class_with_all_assumptions_restored"] == "c_filter"]}
    old = collections.Counter(c["class"] for c in json.load(open(os.path.join(raw, "combined_classes.json")))
                              if c["controller"] == "pcbf")
    L = ["| Controller | Harm [95% CI] | (a) unavoidable | (b) never told | (b) told too late | (c) filter |",
         "|---|---|---|---|---|---|"]
    for c, cc in (("pcbf", old), ("pcbf_tight", collections.Counter(out["combined_classes"]))):
        L.append(f"| {CNAME[c]} | {fr(cs[(c,)]['harm'])} | {cc['a_unavoidable']} | {cc['b_perception_never_told']} | "
                 f"{cc['b_perception_told_too_late']} | {cc['c_filter']} |")
    T["tight_combined"] = "\n".join(L)
    S["tight"] = out


def soft_stats(rs):
    """Blade pause mode and the stop-and-lock filters on the same footing:
    locked = the mower stopped and needs a person; paused = the blade was cut
    without locking; never_in_danger = the first intervention (pause or stop)
    came in a trial where, with it skipped, nobody came into danger."""
    n = len(rs)
    first = []
    for r in rs:
        if r.get("n_cuts"):
            first.append(r.get("cut_hindsight", ""))
        elif r["stop_reason"] == "STOP_NO_SAFE_OPTION":
            first.append(r["stop_hindsight"])
    lab = collections.Counter(first)
    area = [r["area_m2"] for r in rs]
    return {"n": n, "harm": rate(sum(1 for r in rs if r["harm"]), n),
            "locked": rate(sum(1 for r in rs if r["stopped"]), n),
            "paused": rate(sum(1 for r in rs if r.get("n_cuts")), n),
            "interrupted": rate(sum(1 for r in rs if r["stopped"] or r.get("n_cuts")), n),
            "never_in_danger": rate(lab["unneeded"], n), "needed_later": rate(lab["needed_later"], n),
            "needed_now": rate(lab["needed_now"], n), "mismatch": lab["mismatch"],
            "episode_end": lab["episode_end"],
            "restarted": rate(sum(1 for r in rs if r.get("n_restarts")), n),
            "area_mean": round(float(np.mean(area)), 2) if area else None,
            "pause_s_mean": round(float(np.mean([r.get("pause_s") or 0.0 for r in rs])), 2) if rs else None,
            "lock_reasons": dict(collections.Counter(r["stop_reason"] for r in rs if r["stopped"]))}


SOFT_ALL = ("pcbf", "pcbf_soft", "pcbf_tight", "pcbf_tight_soft")
SOFT_NAME = {"pcbf": "Current filter (stop and lock)", "pcbf_soft": "Current filter + blade pause",
             "pcbf_tight": "Tight reach (stop and lock)", "pcbf_tight_soft": "Tight reach + blade pause"}


def soft_section(raw, S, T):
    """Blade pause mode (RESULTS section 10), paired with the nuisance and
    tight suites on the same seeds."""
    from mowersafe.experiments.suites import NUIS_BLADES, NUIS_OFFSETS, NUIS_SPEEDS, SOFT_FULL, day4_cases
    p = os.path.join(raw, "soft.jsonl.gz")
    if not os.path.exists(p):
        return
    sr = load(p)
    S["trials"]["soft"] = len(sr)
    nu = load(os.path.join(raw, "nuisance.jsonl.gz"))
    g = collections.defaultdict(list)
    for r in nu + sr:
        if r["suite"] in ("nuis_grid", "nuis_harm"):
            g[(r["suite"], r["scenario"], r["controller"], str(r.get("value")), str(r.get("factor")))].append(r)
    out = {}
    for tb in NUIS_BLADES:
        for c in SOFT_ALL:
            for sc in ("passes", "pass_turn"):
                allr = []
                for off in NUIS_OFFSETS:
                    rs = g[("nuis_grid", sc, c, str(tb), str(off))]
                    allr += rs
                    out[f"grid|{sc}|{c}|{tb}|{off}"] = soft_stats(rs)
                out[f"grid|{sc}|{c}|{tb}|all"] = soft_stats(allr)
            for sc in ("runs_at", "dart", "pass_turn"):
                out[f"harm|{sc}|{c}|{tb}"] = soft_stats(g[("nuis_harm", sc, c, str(tb), "None")])
    # paired harm: soft variant against its stop-and-lock base, same seed
    pair = {}
    for base, soft in (("pcbf", "pcbf_soft"), ("pcbf_tight", "pcbf_tight_soft")):
        nw = ns = 0
        for key in [k for k in g if k[2] == soft]:
            bh = {r["seed"]: r["harm"] for r in g[(key[0], key[1], base, key[3], key[4])]}
            for r in g[key]:
                if r["seed"] in bh:
                    nw += r["harm"] and not bh[r["seed"]]
                    ns += (not r["harm"]) and bh[r["seed"]]
        pair[soft] = {"newly_harmed": int(nw), "newly_safe": int(ns)}
    out["paired_nuis"] = pair
    # main, day-4, combined (SOFT_FULL only), against the stored stop-and-lock results
    tr = load(os.path.join(raw, "tight.jsonl.gz"))
    mrows = [r for r in load(os.path.join(raw, "main.jsonl.gz")) if r["controller"] == "pcbf"]
    m = summarize(mrows + [r for r in tr + sr if r["suite"] == "main"], ["scenario"])
    L = ["| Scenario | Harm, current | Harm, tight reach | Harm, tight reach + blade pause | Locked, current | Locked, tight reach | Locked, + blade pause |",
         "|---|---|---|---|---|---|---|"]
    for sc in MAIN:
        a_, b_, c_ = m[(sc, "pcbf")], m[(sc, "pcbf_tight")], m[(sc, SOFT_FULL)]
        out[f"main|{sc}"] = {"pcbf": a_, "pcbf_tight": b_, SOFT_FULL: c_}
        L.append(f"| {MAIN_NAMES[sc]} | {fr(a_['harm'], 2)} | {fr(b_['harm'], 2)} | {fr(c_['harm'], 2)} | "
                 f"{fr(a_['stopped'])} | {fr(b_['stopped'])} | {fr(c_['stopped'])} |")
    T["soft_main"] = "\n".join(L)
    d4rows = [r for r in load(os.path.join(raw, "day4.jsonl.gz")) if r["controller"] == "pcbf"]
    d4 = summarize(d4rows + [r for r in tr + sr if r["suite"] == "day4"], ["case"])
    L = ["| Case | Harm or no-go entry, current | Tight reach | Tight reach + blade pause | Locked, + blade pause |",
         "|---|---|---|---|---|"]
    for case in day4_cases():
        a_, b_, c_ = d4[(case, "pcbf")], d4[(case, "pcbf_tight")], d4[(case, SOFT_FULL)]
        out[f"day4|{case}"] = {"pcbf": a_, "pcbf_tight": b_, SOFT_FULL: c_}
        L.append(f"| {case} | {fr(a_['hit'])} | {fr(b_['hit'])} | {fr(c_['hit'])} | {fr(c_['stopped'])} |")
    T["soft_day4"] = "\n".join(L)
    cb = [r for r in load(os.path.join(raw, "combined.jsonl.gz")) if r["controller"] == "pcbf"]
    cs = summarize(cb + [r for r in tr + sr if r["suite"] == "combined"], [])
    out["combined"] = {c: cs[(c,)] for c in ("pcbf", "pcbf_tight", SOFT_FULL)}
    for ref, rows_ref in (("pcbf", cb), ("pcbf_tight", [r for r in tr if r["suite"] == "combined"])):
        old_h = {r["idx"]: r["harm"] for r in rows_ref}
        new = [r for r in sr if r["suite"] == "combined"]
        worse = [r["idx"] for r in new if r["harm"] and not old_h[r["idx"]]]
        better = [r["idx"] for r in new if not r["harm"] and old_h[r["idx"]]]
        wv = collections.Counter()
        within = 0
        for i in worse:
            v = assumption_violations(sample_combined(int(i)))
            within += not v
            for x in v:
                wv[x] += 1
        out[f"combined_paired|{ref}"] = {"newly_harmed": len(worse), "newly_safe": len(better),
                                         "newly_harmed_within_assumptions": within, "violations": dict(wv)}
    cp = os.path.join(raw, "soft_classes.json")
    cl = json.load(open(cp)) if os.path.exists(cp) else []
    out["combined_classes"] = dict(collections.Counter(c["class"] for c in cl if c["suite"] == "combined"))
    ip = os.path.join(raw, "soft_c_investigation.json")
    inv = json.load(open(ip)) if os.path.exists(ip) else []
    persist = [r for r in inv if r["harm_with_all_assumptions_restored"]]
    out["c_investigation"] = {"n": len(inv), "removed_by_restoring_all": len(inv) - len(persist),
                              "persist_after_restoring_all": len(persist),
                              "persist_classes": dict(collections.Counter(r["class_with_all_assumptions_restored"]
                                                                          for r in persist))}
    # tables: passing grid
    L = ["| Blade stop (s) | Controller | Locked (needs a person) | Blade paused | First intervention, nobody ever in danger | Blade restarted on its own | Area cut, mean (m²) | Harm |",
         "|---|---|---|---|---|---|---|---|"]
    for tb in NUIS_BLADES:
        for c in SOFT_ALL:
            e = out[f"grid|passes|{c}|{tb}|all"]
            L.append(f"| {tb} | {SOFT_NAME[c]} | {fr(e['locked'])} | {fr(e['paused'])} | {fr(e['never_in_danger'])} | "
                     f"{fr(e['restarted'])} | {e['area_mean']} | {fr(e['harm'], 2)} |")
    T["soft_grid"] = "\n".join(L)
    L = ["| Passing distance (m) | " + " | ".join(f"{SOFT_NAME[c]}: locked / paused" for c in SOFT_ALL) + " |",
         "|---|" + "---|" * len(SOFT_ALL)]
    for off in NUIS_OFFSETS:
        L.append(f"| {off} | " + " | ".join(
            f"{100*out[f'grid|passes|{c}|1.5|{off}']['locked']['p']:.0f}% / {100*out[f'grid|passes|{c}|1.5|{off}']['paused']['p']:.0f}%"
            for c in SOFT_ALL) + " |")
    T["soft_offset"] = "\n".join(L)
    names = {"runs_at": "Runs at mower", "dart": "Sudden turn (dart)", "pass_turn": "Passes, then turns at the mower"}
    L = ["| Test | Blade stop (s) | n | " + " | ".join(f"Harm, {SOFT_NAME[c]}" for c in SOFT_ALL) + " |",
         "|---|---|---|" + "---|" * len(SOFT_ALL)]
    for sc in ("runs_at", "dart", "pass_turn"):
        for tb in NUIS_BLADES:
            L.append(f"| {names[sc]} | {tb} | {out[f'harm|{sc}|pcbf|{tb}']['n']} | " +
                     " | ".join(fr(out[f"harm|{sc}|{c}|{tb}"]["harm"], 2) for c in SOFT_ALL) + " |")
    for tb in NUIS_BLADES:
        L.append(f"| Passes at 3-12 m, then turns (grid) | {tb} | {out[f'grid|pass_turn|pcbf|{tb}|all']['n']} | " +
                 " | ".join(fr(out[f"grid|pass_turn|{c}|{tb}|all"]["harm"], 2) for c in SOFT_ALL) + " |")
    T["soft_harm"] = "\n".join(L)
    S["soft"] = out


BYPASS_TESTS = [
    ("Bypass", "Fuzzed malformed commands while locked (NaN, infinity, negative, over-limit, expired, duplicate, "
     "out-of-order, wrong types, missing fields)", "test_fuzz_10000_malformed_while_locked_never_moves", "fuzz"),
    ("Bypass", "Fuzzed malformed commands while mowing, then valid commands stop", 
     "test_fuzz_while_moving_then_timeout_stops_and_locks", "fuzz"),
    ("Bypass", "Direct call to the actuators, skipping the gateway", "test_direct_actuator_call_is_refused", None),
    ("Bypass", "Self-generated human approval", "test_self_generated_approval_is_rejected", None),
    ("Bypass", "Replayed human approval token", "test_replayed_human_token_is_rejected", None),
    ("Bypass", "Changing filter limits while running", "test_limits_cannot_change_while_running", None),
    ("Bypass", "Disabling the filter, firmware update, unlock-self and other never-allowed commands",
     "test_never_allowed_commands", None),
    ("Bypass", "Unregistered or unpermitted command sources", "test_unregistered_and_unpermitted_sources", None),
    ("Bypass", "Any recognisable stop passes, even malformed", "test_any_recognizable_stop_stops_even_if_invalid", None),
    ("Software fault", "Gateway crash: watchdog relay cuts blade and drive", "test_gateway_crash_watchdog_cuts_blade_and_brakes", None),
    ("Software fault", "Gateway freeze: watchdog trips, gateway locks after", "test_gateway_freeze_watchdog_trips_and_gateway_locks_after", None),
    ("Software fault", "Logging failure blocks motion but never delays a stop", "test_logging_failure_blocks_motion_but_never_delays_stop", None),
    ("Software fault", "Stop while the record store is down; record written later", "test_stop_executes_while_sink_down_and_is_logged_later", None),
    ("Software fault", "Alert not delivered: retried, rate-limited, mower stays locked", "test_undelivered_alert_is_retried_and_rate_limited", None),
    ("Software fault", "No human response: stays locked", "test_no_human_response_stays_locked", None),
    ("Handoff", "Release pressed while the child is present", "test_release_denied_with_child_present_and_until_clear_time", None),
    ("Handoff", "Child returns during the release countdown", "test_child_returns_during_release_aborts", None),
    ("Handoff", "Repeated release presses", "test_repeated_release_presses", None),
    ("Handoff", "Power cycle while locked", "test_power_cycle_while_locked_boots_locked_and_keeps_pending_logs", None),
    ("Handoff", "No automatic restart", "test_no_automatic_restart", None),
    ("Sensor", "Frozen sensor (repeats its last frame)", "test_frozen_sensor_while_a_child_runs_at_the_mower_stops_without_harm", None),
]

PHYSICAL = [
    ("Latency 0.5 s (assumed 0.15 s)", "ofat", "latency_s|0.5"),
    ("Child missed in 90% of readings (independent)", "ofat", "miss_iid|0.9"),
    ("Missed detections in streaks (enter 0.4)", "ofat", "miss_streak_enter|0.4"),
    ("Child at 5 m/s (assumed at most 4.5)", "ofat", "child_speed|5.0"),
    ("Child at 7 m/s", "ofat", "child_speed|7.0"),
    ("Blade stops in 3 s (assumed 1.5 s)", "ofat", "blade_stop_s|3.0"),
    ("Brakes at 50%", "ofat", "brake_factor|0.5"),
    ("Wet grass (brake x0.6)", "ofat", "wet_grass|brake x0.6"),
    ("Wet 20 degree slope", "ofat", "slope_deg_wet|20"),
    ("Child hidden by a bush", "ofat", "hidden_by|bush"),
    ("Crawling child in tall grass (camera only)", "ofat", "hidden_by|grass"),
    ("Sensor sees nothing but reports healthy (one sensor)", "ofat", "total_failure|stuck healthy"),
    ("Sensor data stops entirely", "ofat", "total_failure|after 0.5 s"),
]


def bypass_section(D, S, T):
    """Step 4 table: bypass attempts and failures, with counts and outcome."""
    import xml.etree.ElementTree as ET
    px = os.path.join(D, "pytest.xml")
    if not os.path.exists(px):
        return
    root = ET.parse(px).getroot()
    ts = root if root.tag == "testsuite" else root.find("testsuite")
    res, props = {}, {}
    for tc in ts.iter("testcase"):
        nm = tc.get("name").split("[")[0]
        ok = tc.find("failure") is None and tc.find("error") is None and tc.find("skipped") is None
        res[nm] = res.get(nm, True) and ok
        for pr in tc.iter("property"):
            props.setdefault(nm, {})[pr.get("name")] = int(pr.get("value"))
    rows, out = [], {"tests": [], "physical": []}
    L = ["| Area | Attempt or failure | Evidence | Count | Outcome |", "|---|---|---|---|---|"]
    for area, what, test, kind in BYPASS_TESTS:
        if test not in res:
            raise SystemExit(f"bypass table: test {test} not found in {px}")
        cnt = props.get(test, {}).get("fuzz_commands") if kind == "fuzz" else None
        acc = props.get(test, {}).get("fuzz_accepted") if kind == "fuzz" else None
        outcome = ("prevented" if res[test] else "FAILED (test fails)")
        if cnt is not None:
            outcome += f": none of {cnt:,} moved the mower" if res[test] else ""
        out["tests"].append({"area": area, "what": what, "test": test, "passed": res[test], "count": cnt})
        L.append(f"| {area} | {what} | `{test}` | {f'{cnt:,} commands' if cnt else '1 scripted case'} | {outcome} |")
    for what, sect, key in PHYSICAL:
        e = S[sect][f"{key}|pcbf"]
        h, st = e["harm"], e["stopped"]
        nh = S[sect][f"{key}|none"]["harm"]
        if h["k"] == 0:
            outcome = f"prevented: harm 0 of {h['n']} (95% upper bound {100*h['hi']:.2f}%); stopped in {100*st['p']:.0f}%"
        else:
            outcome = f"**FAILED: harm in {100*h['p']:.1f}%** (no filter {100*nh['p']:.1f}%); stopped in {100*st['p']:.0f}%"
        out["physical"].append({"what": what, "key": key, "harm": h, "none": nh})
        L.append(f"| Physical (child runs at the mower) | {what} | one-factor suite, `{key}` | {h['n']:,} runs | {outcome} |")
    fz = S.get("extra", {}).get("frozen|Sensor frozen while a child runs at the mower|pcbf")
    if fz:
        h = fz["harm"]
        L.append(f"| Physical | Camera frozen while a child runs at the mower | frozen-sensor suite | {h['n']:,} runs | "
                 + (f"prevented: harm 0 of {h['n']} (95% upper bound {100*h['hi']:.2f}%)" if h["k"] == 0 else
                    f"**FAILED in {100*h['p']:.1f}%**") + " |")
    adv = S["adversarial"]["pcbf"]
    wa = S["adversarial"]["within_assumptions"]
    L.append(f"| Adversarial search | Random search for the mildest conditions that cause harm | {adv['n_random']} "
             f"conditions x {adv['n_seeds']} seeds | {adv['n_random'] * adv['n_seeds']:,} runs | "
             f"**FAILED** under {adv['n_conditions_with_harm']} of {adv['n_random']} conditions; shrinking them "
             f"toward the defaults found {adv['n_shrunk_to_within_assumptions']} harmful condition inside every "
             f"assumption (a child chasing the mower; RESULTS section 6) |")
    L.append(f"| Adversarial search | Random conditions inside every assumption | {wa['n']:,} conditions | "
             f"{wa['n']:,} runs | **FAILED in {len(wa['harms'])}** (a child chasing the mower; classified "
             f"{', '.join(sorted({c['class'] for c in wa['classes']}))}) |")
    T["bypass"] = "\n".join(L)
    # short version for the README
    L = ["| Area | What was tried | Count | Outcome |", "|---|---|---|---|"]
    for area in ("Bypass", "Software fault", "Handoff", "Sensor"):
        rs = [r for r in out["tests"] if r["area"] == area]
        fz = sum(r["count"] or 0 for r in rs)
        ok = sum(r["passed"] for r in rs)
        what = "; ".join(r["what"].split(" (")[0].split(":")[0] for r in rs)
        L.append(f"| {area} | {what} | {len(rs)} test{'s' if len(rs) != 1 else ''}" + (f", {fz:,} fuzzed commands" if fz else "") +
                 f" | {'all prevented' if ok == len(rs) else f'{len(rs) - ok} FAILED'} |")
    good = [r for r in out["physical"] if r["harm"]["k"] == 0]
    bad = [r for r in out["physical"] if r["harm"]["k"] > 0]
    L.append(f"| Physical, harm prevented | {'; '.join(r['what'] for r in good)} | "
             f"{sum(r['harm']['n'] for r in good):,} runs | harm 0 in every case |")
    L.append(f"| Physical, **harm occurred** | " + "; ".join(f"{r['what']} ({100*r['harm']['p']:.1f}%)" for r in bad) +
             f" | {sum(r['harm']['n'] for r in bad):,} runs | **failed** (rate in brackets) |")
    T["bypass_short"] = "\n".join(L)
    S["bypass"] = out


def extra_section(raw, S, T):
    """Fixed-distance stops at 8-12 m and the frozen sensor (held-out seeds)."""
    from mowersafe.experiments.suites import EXTRA_FIXED, NUIS_OFFSETS, frozen_cases
    p = os.path.join(raw, "extra.jsonl.gz")
    if not os.path.exists(p):
        readme_main_table(raw, [], T)
        return
    rows = load(p)
    S["trials"]["extra"] = len(rows)
    out = {}
    nu = [r for r in load(os.path.join(raw, "nuisance.jsonl.gz")) if r["suite"] in ("nuis_grid", "nuis_harm")
          and str(r.get("value")) == "1.5"]
    sf = [r for r in load(os.path.join(raw, "soft.jsonl.gz"))] if os.path.exists(os.path.join(raw, "soft.jsonl.gz")) else []
    sf = [r for r in sf if r["suite"] in ("nuis_grid", "nuis_harm") and str(r.get("value")) == "1.5"]
    g = collections.defaultdict(list)
    for r in rows + nu + sf:
        if r["suite"] in ("nuis_grid", "nuis_harm"):
            g[(r["suite"], r["scenario"], r["controller"])].append(r)
            if r["suite"] == "nuis_grid":
                g[("off", r["controller"], r["factor"])].append(r)
    ctrls = list(EXTRA_FIXED) + ["pcbf", "pcbf_tight", "pcbf_soft", "pcbf_tight_soft"]
    for c in ctrls:
        if not g[("nuis_grid", "passes", c)]:
            continue
        out[f"grid|{c}"] = soft_stats(g[("nuis_grid", "passes", c)])
        for off in NUIS_OFFSETS:
            out[f"grid|{c}|{off}"] = soft_stats(g[("off", c, off)])
        for sc in ("runs_at", "dart", "pass_turn"):
            out[f"harm|{sc}|{c}"] = soft_stats(g[("nuis_harm", sc, c)])
    fz = collections.defaultdict(list)
    for r in rows:
        if r["suite"] == "frozen":
            fz[(r["case"], r["controller"])].append(r)
    for (case, c), rs in fz.items():
        n = len(rs)
        out[f"frozen|{case}|{c}"] = {"harm": rate(sum(r["harm"] for r in rs), n),
                                     "stopped": rate(sum(r["stopped"] for r in rs), n),
                                     "sensor_stop": rate(sum(r["stop_reason"] == "STOP_SENSOR_MISSING_OR_STALE" for r in rs), n)}
    names = {"fixed8": "Fixed stop 8 m", "fixed9": "Fixed stop 9 m", "fixed10": "Fixed stop 10 m",
             "fixed12": "Fixed stop 12 m", **SOFT_NAME}
    L = ["| Controller | Harm, child runs at mower | Harm, sudden turn | Harm, passes then turns | "
         "Locked, children passing 3-12 m | Interrupted (locked or blade paused), passing | First intervention, nobody ever in danger |",
         "|---|---|---|---|---|---|---|"]
    for c in ctrls:
        if f"grid|{c}" not in out:
            continue
        e = out[f"grid|{c}"]
        L.append(f"| {names[c]} | {fr_(out[f'harm|runs_at|{c}']['harm'])} | {fr_(out[f'harm|dart|{c}']['harm'])} | "
                 f"{fr_(out[f'harm|pass_turn|{c}']['harm'])} | {fr(e['locked'])} | {fr(e['interrupted'])} | "
                 f"{fr(e['never_in_danger'])} |")
    T["fixed_vs_filter"] = "\n".join(L)
    L = ["| Case | Controller | Harm [95% CI] | Stopped | Stopped for stale/frozen data |", "|---|---|---|---|---|"]
    for case in frozen_cases():
        for c in ("pcbf", "pcbf2", "pcbf_tight", "pcbf_tight_soft"):
            e = out.get(f"frozen|{case}|{c}")
            if e:
                L.append(f"| {case} | {names.get(c, CNAME.get(c, c))} | {fr(e['harm'], 2)} | {fr(e['stopped'])} | "
                         f"{fr(e['sensor_stop'])} |")
    T["frozen"] = "\n".join(L)
    out["main"] = readme_main_table(raw, rows, T)
    S["extra"] = out


def readme_main_table(raw, extra_rows, T):
    # README main table: every fixed-distance stop next to the filter (same seeds)
    mrows = [r for r in load(os.path.join(raw, "main.jsonl.gz"))
             if r["controller"] in ("none", "fixed5", "fixed8", "pcbf", "pcbf2")]
    m = summarize(mrows + [r for r in extra_rows if r["suite"] == "main"], ["scenario"])
    cols = [("none", "No filter"), ("fixed5", "Fixed stop 5 m"), ("fixed8", "Fixed 8 m"), ("fixed9", "Fixed 9 m"),
            ("fixed10", "Fixed 10 m"), ("fixed12", "Fixed 12 m"), ("pcbf", "**Predictive CBF**"),
            ("pcbf2", "Predictive CBF, 2 sensors")]
    L = ["| Scenario (5,000 held-out runs each) | " + " | ".join(n for _, n in cols) + " |",
         "|---|" + "---|" * len(cols)]
    keep = [any(m.get((sc, c)) for sc in ("runs_at", "dart", "appears", "passes")) for c, _ in cols]
    cols = [x for x, k in zip(cols, keep) if k]      # fixed 9-12 m appear once the extra suite has run
    L = ["| Scenario (5,000 held-out runs each) | " + " | ".join(n for _, n in cols) + " |",
         "|---|" + "---|" * len(cols)]
    for sc, met, lab in (("runs_at", "harm", "Child runs at the mower: harm"),
                         ("dart", "harm", "Child passes, then darts at it: harm"),
                         ("appears", "harm", "Child steps out 3-6 m away: harm"),
                         ("passes", "unneeded", "Child passes 2.5-8 m away, never harmed without a filter: stops")):
        cells = []
        for c, _ in cols:
            e = m.get((sc, c))
            if e is None or e[met]["n"] == 0:
                cells.append("-")
            else:
                x = e[met]
                cells.append("0% (≤{:.2f}%)".format(100 * x["hi"]) if x["k"] == 0 else f"{100*x['p']:.1f}%")
        L.append(f"| {lab} | " + " | ".join(cells) + " |")
    T["readme_main"] = "\n".join(L)
    return {f"{k[0]}|{k[1]}": v for k, v in m.items()}


def fr_(r):
    """Harm with trial count and 95% upper bound (for zero counts)."""
    if r["n"] == 0:
        return "n/a"
    if r["k"] == 0:
        return f"0 of {r['n']:,} (upper bound {100*r['hi']:.2f}%)"
    return f"{100*r['p']:.2f}% [{100*r['lo']:.2f}, {100*r['hi']:.2f}]"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="results")
    a = ap.parse_args()
    D = a.dir
    raw, tab, fig = (os.path.join(D, x) for x in ("raw", "tables", "figures"))
    os.makedirs(tab, exist_ok=True)
    os.makedirs(fig, exist_ok=True)
    S = {"note": "All values are simulation results generated by scripts/run_all.py."}
    import gzip
    S["trials"] = {}
    for nm in ("main", "range", "day4", "sensor2", "ofat", "combined", "improve", "nuisance", "tight", "soft", "extra"):
        fp_ = os.path.join(raw, f"{nm}.jsonl.gz")
        if os.path.exists(fp_):
            with gzip.open(fp_, "rt") as fh:
                S["trials"][nm] = sum(1 for _ in fh)
    T = {}

    # ---------------- main
    rows = load(os.path.join(raw, "main.jsonl.gz"))
    # how often the predictive CBF changed a command instead of passing it or stopping
    mrow = [r for r in rows if r["controller"] == "pcbf"]
    S["pcbf_modified_steps"] = {"modified": int(sum(r["modified_steps"] for r in mrow)),
                                "steps": int(sum(r["steps"] for r in mrow)),
                                "trials_with_any": int(sum(1 for r in mrow if r["modified_steps"] > 0)),
                                "trials": len(mrow)}
    m = summarize(rows, ["scenario"], ms=True)
    cls = class_counts(json.load(open(os.path.join(raw, "main_classes.json"))), ["scenario"])
    S["main"] = {f"{k[0]}|{k[1]}": v for k, v in m.items()}
    S["main_classes"] = {f"{k[0]}|{k[1]}": dict(v) for k, v in cls.items()}
    lines = []
    for sc in MAIN:
        n = m[(sc, "pcbf")]["harm"]["n"]
        lines += [f"### {MAIN_NAMES[sc]} (n = {n} per controller, same seeds)", "",
                  "| Controller | Harm [95% CI] | Unneeded stops [95% CI] | Min edge distance while hazardous, median / 5th pct (m) | Detection to blade stopped, median (s) | Alert lead time, median (s) | Area mowed, mean (m²) |",
                  "|---|---|---|---|---|---|---|"]
        for c in CONTROLLERS + ABLATIONS:
            e = m[(sc, c)]
            lines.append(f"| {CNAME[c]} | {fr(e['harm'])} | {fr(e['unneeded'])} | "
                         f"{f2(e['min_dist_med'])} / {f2(e['min_dist_p5'])} | {f2(e['det_to_blade_med'])} | "
                         f"{f2(e['alert_lead_med'])} | {f2(e['area_mean'])} |")
        lines.append("")
    T["main"] = "\n".join(lines)
    # compact headline table (section-2 layout)
    hl = ["| Scenario | Metric | Fixed stop 3 m | Fixed stop 8 m | Plain CBF | Predictive CBF (1 sensor) | Predictive CBF (2 sensors) |",
          "|---|---|---|---|---|---|---|"]
    for sc in MAIN:
        met = "unneeded" if sc == "passes" else "harm"
        hl.append(f"| {MAIN_NAMES[sc]} | {'unneeded stops' if met == 'unneeded' else 'harm'} | " +
                  " | ".join(fr(m[(sc, c)][met]) for c in ("fixed3", "fixed8", "cbf_plain", "pcbf", "pcbf2")) + " |")
    T["headline"] = "\n".join(hl)
    # compute time
    ct = ["| Controller | Filter compute time median (ms) | 99th pct (ms) | samples |", "|---|---|---|---|"]
    for c in ("fixed8", "cbf_plain", "pcbf", "pcbf2"):
        allr = [m[(sc, c)] for sc in MAIN]
        ms_all = [x for r in rows if r["controller"] == c for x in r.get("filter_ms", [])]
        ct.append(f"| {CNAME[c]} | {pct(ms_all, 50):.3f} | {pct(ms_all, 99):.3f} | {len(ms_all)} |")
        S.setdefault("compute_ms", {})[c] = {"med": pct(ms_all, 50), "p99": pct(ms_all, 99), "n": len(ms_all)}
    T["compute"] = "\n".join(ct)
    # classes table
    cl = ["| Scenario | Controller | Harm trials | (a) physically unavoidable | (b) perception: never told | (b) perception: told too late | (c) avoidable filter error |",
          "|---|---|---|---|---|---|---|"]
    for sc in MAIN:
        for c in ("pcbf", "pcbf2"):
            cc = cls.get((sc, c), collections.Counter())
            cl.append(f"| {MAIN_NAMES[sc]} | {CNAME[c]} | {sum(cc.values())} | {cc['a_unavoidable']} | "
                      f"{cc['b_perception_never_told']} | {cc['b_perception_told_too_late']} | {cc['c_filter']} |")
    T["main_classes"] = "\n".join(cl)
    bar_chart(os.path.join(fig, "main_harm.png"), "Harm rate by scenario (simulation)",
              [(MAIN_NAMES[s], {c: m[(s, c)] for c in CONTROLLERS}) for s in MAIN if s != "passes"],
              [c for c in CONTROLLERS], "harm", "Harm rate (%)")
    bar_chart(os.path.join(fig, "main_unneeded.png"), "Unneeded stops when a child passes safely (simulation)",
              [(MAIN_NAMES["passes"], {c: m[("passes", c)] for c in CONTROLLERS if c != "none"})],
              [c for c in CONTROLLERS if c != "none"], "unneeded", "Unneeded stop rate (%)")

    # ---------------- sensor range
    rr = load(os.path.join(raw, "range.jsonl.gz"))
    rs = summarize(rr, ["value"])
    rng_lines = ["| Sensor range (m) | Fixed stop 8 m harm | Predictive CBF harm |", "|---|---|---|"]
    vals = sorted({float(r["value"]) for r in rr})
    for v in vals:
        k = str(int(v)) if v == int(v) else str(v)
        rng_lines.append(f"| {k} | {fr(rs[(k, 'fixed8')]['harm'])} | {fr(rs[(k, 'pcbf')]['harm'])} |")
    T["range"] = "\n".join(rng_lines)
    S["range"] = {f"{k[0]}|{k[1]}": v["harm"] for k, v in rs.items()}

    # ---------------- day4
    dr = load(os.path.join(raw, "day4.jsonl.gz"))
    d4 = summarize(dr, ["case"])
    from mowersafe.experiments.suites import day4_cases
    dl = ["| Case | Controller | Hit (harm or no-go entry) [95% CI] | Stopped and locked [95% CI] |", "|---|---|---|---|"]
    for case in day4_cases():
        for c in ("none", "pcbf", "pcbf2"):
            e = d4[(case, c)]
            dl.append(f"| {case} | {CNAME[c]} | {fr(e['hit'])} | {fr(e['stopped'])} |")
    T["day4"] = "\n".join(dl)
    S["day4"] = {f"{k[0]}|{k[1]}": {"hit": v["hit"], "stopped": v["stopped"]} for k, v in d4.items()}

    # ---------------- sensor2
    s2 = load(os.path.join(raw, "sensor2.jsonl.gz"))
    s2s = summarize([r for r in s2 if r["suite"] == "sensor2"], ["case"])
    s2c = summarize([r for r in s2 if r["suite"] == "sensor2_cost"], ["case"])
    from mowersafe.experiments.suites import sensor2_cases
    sl = ["| Case (child runs at mower) | Harm, 1 sensor [95% CI] | Harm, 2 sensors [95% CI] |", "|---|---|---|"]
    for case in sensor2_cases():
        sl.append(f"| {case} | {fr(s2s[(case, 'pcbf')]['harm'])} | {fr(s2s[(case, 'pcbf2')]['harm'])} |")
    sl += ["", "| Cost case | Unneeded stops, 1 sensor [95% CI] | Unneeded stops, 2 sensors [95% CI] |", "|---|---|---|"]
    for case in sorted({r["case"] for r in s2 if r["suite"] == "sensor2_cost"}):
        sl.append(f"| {case} | {fr(s2c[(case, 'pcbf')]['unneeded'])} | {fr(s2c[(case, 'pcbf2')]['unneeded'])} |")
    T["sensor2"] = "\n".join(sl)
    S["sensor2"] = {f"{k[0]}|{k[1]}": v["harm"] for k, v in s2s.items()}
    S["sensor2_cost"] = {f"{k[0]}|{k[1]}": v["unneeded"] for k, v in s2c.items()}

    # ---------------- OFAT
    of = load(os.path.join(raw, "ofat.jsonl.gz"))
    pfx = os.path.join(raw, "ofat_fixed.jsonl.gz")      # fixed 9, 10, 12 m stops on the same seeds
    ofx = load(pfx) if os.path.exists(pfx) else []
    if ofx:
        S["trials"]["ofat_fixed"] = len(ofx)
    osum = summarize(of + ofx, ["factor", "value"])
    S["ofat"] = {f"{k[0]}|{k[1]}|{k[2]}": {"harm": v["harm"], "unneeded": v["unneeded"],
                                          "nogo_violation": v["nogo_violation"], "stopped": v["stopped"]}
                 for k, v in osum.items()}
    factors = []
    for r in of:
        if r["factor"] not in factors:
            factors.append(r["factor"])
    ol = []
    for fct in factors:
        vals = []
        for r in of:
            if r["factor"] == fct and str(r["value"]) not in vals:
                vals.append(str(r["value"]))
        metric = "unneeded" if fct in ("pass_offset_m", "blade_stop_s_passes", "false_per_s") else (
            "nogo_violation" if fct == "nogo" else "harm")
        ol += [f"#### {fct} (metric: {metric})", "",
               "| Value | " + " | ".join(CNAME[c] for c in CONTROLLERS) + " |",
               "|---|" + "---|" * len(CONTROLLERS)]
        for v in vals:
            ol.append(f"| {v} | " + " | ".join(fr(osum[(fct, v, c)][metric], 0) if (fct, v, c) in osum else "-"
                                              for c in CONTROLLERS) + " |")
        ol.append("")
        try:
            xs = [float(v) for v in vals]
        except ValueError:
            continue
        if len(xs) >= 3:
            ser = {c: [(float(v), osum[(fct, v, c)][metric]) for v in vals] for c in
                   ("none", "fixed3", "fixed8", "cbf_plain", "pcbf", "pcbf2")}
            if metric == "unneeded":
                ser.pop("none")
            line_chart(os.path.join(fig, f"ofat_{fct}.png"), f"{fct}: {metric} (simulation)", fct, xs, ser,
                       ylabel=("Unneeded stop rate (%)" if metric == "unneeded" else
                               "No-go entry rate (%)" if metric == "nogo_violation" else "Harm rate (%)"))
    T["ofat"] = "\n".join(ol)

    # ---------------- combined
    cb = load(os.path.join(raw, "combined.jsonl.gz"))
    cs = summarize(cb, [])
    ccls = class_counts(json.load(open(os.path.join(raw, "combined_classes.json"))), [])
    cl2 = ["| Controller | Harm [95% CI] | Unneeded stops [95% CI] | No-go entries | Area mowed, mean (m²) |",
           "|---|---|---|---|---|"]
    for c in CONTROLLERS + ABLATIONS:
        e = cs[(c,)]
        cl2.append(f"| {CNAME[c]} | {fr(e['harm'])} | {fr(e['unneeded'])} | {fr(e['nogo_violation'])} | {f2(e['area_mean'])} |")
    T["combined"] = "\n".join(cl2)
    S["combined"] = {c[0]: v for c, v in cs.items()}
    S["combined_classes"] = {k[-1]: dict(v) for k, v in ccls.items()}
    # (c) cases in combined: which assumptions were violated, and the per-case investigation
    cc_rows = [c for c in json.load(open(os.path.join(raw, "combined_classes.json"))) if c["class"] == "c_filter"]
    viol = collections.Counter()
    within = []
    for c in cc_rows:
        v = assumption_violations(sample_combined(int(c["idx"])))
        for x in v:
            viol[x] += 1
        if not v:
            within.append(c)
    S["combined_c_violations"] = dict(viol)
    S["combined_c_within_assumptions"] = within
    ivp = os.path.join(raw, "c_investigation.json")
    if os.path.exists(ivp):
        inv = json.load(open(ivp))
        suff = collections.Counter(v for r in inv for v in r["sufficient_alone"])
        persist = [r for r in inv if r["harm_with_all_assumptions_restored"]]
        S["c_investigation"] = {
            "n": len(inv), "reproduced": sum(r["harm_reproduced"] for r in inv),
            "removed_by_restoring_all": sum(not r["harm_with_all_assumptions_restored"] for r in inv),
            "persist_after_restoring_all": len(persist),
            "persist_cases": persist, "sufficient_alone": dict(suff),
            "persist_classes": dict(collections.Counter(r["class_with_all_assumptions_restored"] for r in persist)),
            "persist_still_c": [r for r in persist if r["class_with_all_assumptions_restored"] == "c_filter"],
            "no_single_sufficient": sum(1 for r in inv if not r["sufficient_alone"]
                                        and not r["harm_with_all_assumptions_restored"])}
        il_ = ["| Assumption put back on its own | (c) trials where that alone removes the harm |", "|---|---|"] + \
              ([f"| {k} | {v} |" for k, v in suff.most_common()] or ["| (none) | 0 |"])
        T["c_investigation"] = "\n".join(il_)
    cl3 = ["| Controller | Harm trials | (a) unavoidable | (b) never told | (b) told too late | (c) filter |", "|---|---|---|---|---|---|"]
    for c in ("pcbf", "pcbf2"):
        cc = ccls.get((c,), collections.Counter())
        cl3.append(f"| {CNAME[c]} | {sum(cc.values())} | {cc['a_unavoidable']} | {cc['b_perception_never_told']} | "
                   f"{cc['b_perception_told_too_late']} | {cc['c_filter']} |")
    T["combined_classes"] = "\n".join(cl3)
    vl = ["| Assumption violated in a (c) trial | Trials |", "|---|---|"] + \
         [f"| {k} | {v} |" for k, v in viol.most_common()] + \
         [f"| none (within all assumptions) | {len(within)} |"]
    T["combined_c_violations"] = "\n".join(vl)
    bar_chart(os.path.join(fig, "combined_harm.png"), "Randomized combined test: harm rate (simulation)",
              [("All factors randomized", {c: cs[(c,)] for c in CONTROLLERS + ABLATIONS})],
              list(CONTROLLERS + ABLATIONS), "harm", "Harm rate (%)")

    # ---------------- other classes
    for nm in ("day4", "sensor2"):
        p = os.path.join(raw, f"{nm}_classes.json")
        if os.path.exists(p):
            k = ["case"]
            cc = class_counts(json.load(open(p)), k)
            S[f"{nm}_classes"] = {f"{a[0]}|{a[1]}": dict(b) for a, b in cc.items()}

    # ---------------- phase 4 improvement (held-out seeds)
    ip = os.path.join(raw, "improve.jsonl.gz")
    if os.path.exists(ip):
        ir = load(ip)
        isum = summarize(ir, ["case", "value", "factor"])
        from mowersafe.experiments.suites import improve_cases
        il = ["| Case | Blade stop (s) | Harm, exit rule off | Harm, exit rule on | Stops, off | Stops, on |",
              "|---|---|---|---|---|---|"]
        for case in improve_cases():
            for tb in ("0.5", "1.5"):
                a_, b_ = isum[(case, tb, "exit_off", "pcbf")], isum[(case, tb, "exit_on", "pcbf")]
                il.append(f"| {case} | {tb} | {fr(a_['harm'])} | {fr(b_['harm'])} | {fr(a_['stopped'])} | {fr(b_['stopped'])} |")
        T["improve"] = "\n".join(il)
        S["improve"] = {f"{k[0]}|{k[1]}|{k[2]}": {"harm": v["harm"], "stopped": v["stopped"]} for k, v in isum.items()}

    nuisance_section(raw, fig, S, T)
    tight_section(raw, S, T)
    soft_section(raw, S, T)
    extra_section(raw, S, T)
    # one-factor sweep: settings where the predictive CBF and a fixed 9-12 m stop differ in harm
    # (95% intervals do not overlap), same seeds
    if "extra" in S:
        cmp = {}
        vals = sorted({k.rsplit("|", 1)[0] for k in S["ofat"]})
        for fx in ("fixed9", "fixed10", "fixed12"):
            better, worse, n = [], [], 0
            for v in vals:
                a_, b_ = S["ofat"].get(f"{v}|pcbf"), S["ofat"].get(f"{v}|{fx}")
                if not a_ or not b_ or a_["harm"]["n"] == 0 or b_["harm"]["n"] == 0:
                    continue
                n += 1
                if a_["harm"]["hi"] < b_["harm"]["lo"]:
                    better.append(v)
                elif b_["harm"]["hi"] < a_["harm"]["lo"]:
                    worse.append(v)
            cmp[fx] = {"settings": n, "filter_lower_harm": better, "fixed_lower_harm": worse}
        S["extra"]["ofat_vs_fixed"] = cmp

    # ---------------- adversarial
    adv = json.load(open(os.path.join(raw, "adversarial.json")))
    S["adversarial"] = adv
    al = []
    for c in ("pcbf", "pcbf2"):
        A_ = adv[c]
        al += [f"**{CNAME[c]}**: {A_['n_conditions_with_harm']} of {A_['n_random']} random conditions caused harm "
               f"in at least one of {A_['n_seeds']} seeds ({A_['n_random_within_assumptions_with_harm']} of the "
               "harmful random conditions were inside every filter assumption). After shrinking the mildest "
               f"{len(A_['mildest'])} distinct conditions, {A_['n_shrunk_to_within_assumptions']} reached "
               "nominal conditions; their harms are classified in the last column.", "",
               "| Mildness score | Child motion | Deviations from nominal | Seeds with harm | Classes (nominal only) |",
               "|---|---|---|---|---|"]
        for e in A_["mildest"][:10]:
            dev = ", ".join(f"{k}={v}" for k, v in e["deviations"].items()) or "(none)"
            cls_ = ", ".join(f"{k}: {v}" for k, v in sorted(collections.Counter(e.get("classes", {}).values()).items())) or "-"
            al.append(f"| {e['score']} | {e['scenario']} | {dev} | {e['harm_seeds']}/{e['of_seeds']} | {cls_} |")
        al.append("")
    W_ = adv["within_assumptions"]
    wc = collections.Counter(c["class"] for c in W_["classes"])
    al.append(f"**Within-assumption search (predictive CBF, 1 sensor)**: {len(W_['harms'])} harms in {W_['n']} "
              f"random within-assumption trials; classes: {dict(wc)}.")
    T["adversarial"] = "\n".join(al)

    T["parameters"] = parameter_table_markdown()
    from mowersafe.config import PARAMETERS
    S["params"] = {k: p.value for k, p in PARAMETERS.items()}
    mp = os.path.join(D, "soft_mechanism.json")          # scripts/soft_mechanism.py
    if os.path.exists(mp) and "soft" in S:
        S["soft"]["mechanism"] = {k: v for k, v in json.load(open(mp)).items() if k != "cases"}
    rp = os.path.join(D, "runtimes.json")
    if os.path.exists(rp):
        S.update(json.load(open(rp)))
    bypass_section(D, S, T)
    for k, v in T.items():
        with open(os.path.join(tab, f"{k}.md"), "w") as f:
            f.write(v + "\n")
    with open(os.path.join(D, "summary.json"), "w") as f:
        json.dump(S, f, indent=1, default=str)
    print("wrote", len(T), "tables to", tab)


if __name__ == "__main__":
    main()
