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

from mowersafe.config import parameter_table_markdown       # noqa: E402
from mowersafe.experiments.runner import load               # noqa: E402
from mowersafe.experiments.stats import pct, wilson         # noqa: E402
from mowersafe.experiments.suites import (ABLATIONS, CONTROLLERS, MAIN, MAIN_NAMES,  # noqa: E402
                                          assumption_violations, sample_combined)

CNAME = {"none": "No filter", "fixed3": "Fixed stop 3 m", "fixed5": "Fixed stop 5 m",
         "fixed8": "Fixed stop 8 m", "cbf_plain": "Plain CBF", "pcbf": "Predictive CBF (1 sensor)",
         "pcbf2": "Predictive CBF (2 sensors)", "pcbf_no_noise": "PCBF - no noise margin",
         "pcbf_no_latency": "PCBF - no latency comp.", "pcbf_no_accel": "PCBF - no accel bound"}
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
    for nm in ("main", "range", "day4", "sensor2", "ofat", "combined", "improve"):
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
    osum = summarize(of, ["factor", "value"])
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
    for k, v in T.items():
        with open(os.path.join(tab, f"{k}.md"), "w") as f:
            f.write(v + "\n")
    with open(os.path.join(D, "summary.json"), "w") as f:
        json.dump(S, f, indent=1, default=str)
    print("wrote", len(T), "tables to", tab)


if __name__ == "__main__":
    main()
