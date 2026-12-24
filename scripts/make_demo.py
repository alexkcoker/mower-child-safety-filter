#!/usr/bin/env python3
"""Render the captioned demo animation (simulation only).

Part 1: same child, same seed, three controllers side by side (no filter,
        fixed 5 m stop, predictive CBF) with the live safety margin.
Part 2: the predictive-CBF stop and the human handoff, run through the real
        gateway: alert, denied release while the child is present, clear
        timer, confirmed release, countdown, mowing resumes.
Part 3: headline numbers read from results/summary.json.

    python scripts/make_demo.py --out demo_output [--only overview,stop] [--gif]
    (or: mowersafe demo)
"""
import argparse
import contextlib
import shutil
import subprocess
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import matplotlib                                     # noqa: E402
matplotlib.use("Agg")
import matplotlib.pyplot as plt                       # noqa: E402
from matplotlib.animation import FFMpegWriter         # noqa: E402
from matplotlib.patches import Circle                 # noqa: E402

from mowersafe.children import Person                  # noqa: E402
from mowersafe.rig import Rig                          # noqa: E402
from mowersafe.sim import TrialConfig, run_trial      # noqa: E402


FPS = 20
W, H_ = 12.8, 7.2
C_MOWER, C_CHILD, C_TRACK, C_BLADE = "#257de0", "#f47230", "#6a4ce2", "#ec4647"
TXT, TXT2 = "#191919", "#666666"
CONTROLLERS = [("none", "No filter"), ("fixed5", "Fixed stop at 5 m"), ("pcbf", "Predictive CBF")]


def find_seed():
    """First seed where no filter and the fixed stop both harm and the CBF does not."""
    for s in range(200):
        cfg = TrialConfig(scenario="dart")
        r = {c: run_trial(TrialConfig(scenario="dart", controller=c, early_stop=False), s) for c, _ in CONTROLLERS}
        if r["none"].harm and r["fixed5"].harm and not r["pcbf"].harm:
            return s
    raise RuntimeError("no demo seed found")


def wrap(text, n=52):
    words, line, lines = text.split(), "", []
    for w in words:
        if len(line) + len(w) > n:
            lines.append(line.rstrip()); line = ""
        line += w + " "
    if line.strip():
        lines.append(line.rstrip())
    return lines


def text_card(fig, lines, sub=None):
    fig.clf()
    fig.patch.set_facecolor("white")
    y = 0.66 if len(lines) <= 5 else 0.78
    for i, l in enumerate(lines):
        fig.text(0.5, y - i * 0.08, l, ha="center", va="center", fontsize=26 if i == 0 else 15,
                 color=TXT if i == 0 else TXT2, weight="bold" if i == 0 else "normal")
    if sub:
        fig.text(0.5, 0.1, sub, ha="center", fontsize=12, color=TXT2)


def draw_world(ax, mower, people, tracks, blade, title, cx, cy, span=11.0, sensor_r=10.0, status=""):
    ax.clear()
    ax.set_xlim(cx - span, cx + span)
    ax.set_ylim(cy - span * 0.62, cy + span * 0.62)
    ax.set_aspect("equal")
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color("#cccccc")
    ax.set_facecolor("#f4f8f1")
    mx, my, th = mower[:3]
    ax.add_patch(Circle((mx, my), sensor_r, fill=False, ls=(0, (4, 4)), lw=0.8, color="#9c9c9c"))
    ax.add_patch(Circle((mx, my), 0.36, color=C_MOWER, zorder=4))
    if blade:
        ax.add_patch(Circle((mx, my), 0.5, fill=False, lw=2.2, color=C_BLADE, zorder=4))
    ax.plot([mx, mx + 0.6 * math.cos(th)], [my, my + 0.6 * math.sin(th)], color="white", lw=2, zorder=5)
    for p in people:
        ax.add_patch(Circle((p[0], p[1]), 0.22, color=C_CHILD, zorder=6))
    for t in tracks:
        ax.plot(t[0], t[1], marker="x", ms=9, mew=2, color=C_TRACK, zorder=7)
    ax.set_title(title, fontsize=13, color=TXT, loc="left")
    if status:
        ax.text(0.02, 0.03, status, transform=ax.transAxes, fontsize=10, color=TXT,
                bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#cccccc"))


def part1_frames(seed):
    runs = {}
    for c, _ in CONTROLLERS:
        fr = []
        r = run_trial(TrialConfig(scenario="dart", controller=c, early_stop=False), seed, frames=fr)
        runs[c] = (r, fr)
    t_end = max(min(r.t_harm if r.harm else r.t_stop or 0, 20) for r, _ in runs.values()) + 2.5
    t_start = max(0.0, min(r.t_first_detect for r, _ in runs.values() if r.t_first_detect == r.t_first_detect) - 3.0)
    return runs, t_start, t_end


def edge_dist(f):
    mx, my = f["mower"][:2]
    return min((math.hypot(p[0] - mx, p[1] - my) for p in f["people"]), default=float("inf")) - 0.36


def render_overview(OUT):
    from demo_clips import Clip
    seed = find_seed()
    runs, t0, t1 = part1_frames(seed)
    summ_path = "results/summary.json" if os.path.exists("results/summary.json") else "results_quick/summary.json"
    S = json.load(open(summ_path))
    clip = Clip(OUT)
    fig = clip.fig

    class _W:
        def grab_frame(self):
            clip.grab()
    writer = _W()
    for c, _ in CONTROLLERS:
        r, fr = runs[c]
        clip.note(c, r.harm, r.t_stop, [(f["t"], f["mower"], f["state"]) for f in fr])
    captions = []
    with contextlib.nullcontext():
        def hold(n_sec, draw):
            for _ in range(int(n_sec * FPS)):
                draw()
                writer.grab_frame()

        def card(lines, sub=None):
            return lambda: text_card(fig, lines, sub)

        # ---- title
        hold(4, card(["Stopping a robot mower before a child reaches it",
                      "A predictive safety filter behind a single gateway",
                      "Everything shown is simulation. No real children, no real blades."]))
        hold(6, card(["Why stopping distance is not enough",
                      "A child can outrun a mower, and a blade keeps spinning ~1.5 s after cut-off.",
                      "The filter asks: if I start stopping now, can any child motion reach me",
                      "before the blade has stopped? If that margin H would go negative: stop now."]))
        # ---- part 1 side by side (0.5x)
        ax = [fig.add_axes([0.02 + i * 0.33, 0.36, 0.31, 0.52]) for i in range(3)]
        n = int(round((t1 - t0) / 0.05))
        i0 = int(round(t0 / 0.05))
        tl_ax = None
        for k in range(n):
            i = i0 + k
            fig.clf()
            axs = [fig.add_axes([0.02 + j * 0.33, 0.36, 0.31, 0.52]) for j in range(3)]
            for j, (c, name) in enumerate(CONTROLLERS):
                r, fr = runs[c]
                f = fr[min(i, len(fr) - 1)]
                harmed = r.harm and f["t"] >= r.t_harm - 0.05
                st = f["state"]
                status = ("HARM: child within 0.6 m of a moving mower or spinning blade" if harmed else
                          "stopping: blade off, braking" if st == "STOPPING" else
                          "locked, awaiting a person" if st in ("AWAITING_PERSON", "LOCKED") else "mowing")
                draw_world(axs[j], f["mower"], f["people"], f["tracks"], f["blade"], name,
                           f["mower"][0], f["mower"][1], status=status)
            # timeline: predictive margin H and true edge distance
            tl = fig.add_axes([0.06, 0.08, 0.88, 0.22])
            _, frp = runs["pcbf"]
            ts = [x["t"] for x in frp[i0:i + 1]]
            Hs = [min(x["H"], 6) if x["H"] is not None else None for x in frp[i0:i + 1]]
            tl.plot(ts, [h if h is not None else float("nan") for h in Hs], color=C_MOWER, lw=2,
                    label="Predictive CBF safety margin H (m), capped at 6")
            for c, name in CONTROLLERS:
                _, frc = runs[c]
                tl.plot([x["t"] for x in frc[i0:i + 1]], [min(edge_dist(x), 12) for x in frc[i0:i + 1]],
                        lw=1.2, ls="--" if c != "pcbf" else "-", label=f"{name}: true distance to child (m)",
                        color={"none": "#9c9c9c", "fixed5": "#f2a600", "pcbf": "#00b894"}[c])
            tl.axhline(0.6, color=C_BLADE, lw=0.8)
            tl.text(t0 + 0.05, 0.75, "harm line 0.6 m", fontsize=8, color=C_BLADE)
            tl.set_xlim(t0, t1); tl.set_ylim(-3, 12)
            tl.set_xlabel("simulated time (s), shown at half speed", fontsize=9, color=TXT2)
            tl.legend(fontsize=7.5, frameon=False, loc="upper right", ncol=2)
            for s in ("top", "right"):
                tl.spines[s].set_visible(False)
            fig.text(0.02, 0.95, f"Same child, same seed ({seed}): the child runs past, then darts at the mower",
                     fontsize=14, color=TXT)
            fig.text(0.02, 0.91, "Orange dot: child (truth). Purple x: what the sensor reported. Red ring: blade spinning. "
                                 "Dashed circle: 10 m sensor range.", fontsize=10, color=TXT2)
            for _ in range(2):          # 0.5x speed
                writer.grab_frame()
        hold(5, card(["What happened",
                      "No filter: keeps mowing. Fixed 5 m stop: stops, but the blade is still spinning",
                      "when the child arrives. Predictive CBF: stops earlier, when its margin H",
                      "would have gone negative, so the blade is stopped before the child arrives."]))

        # ---- part 2: handoff through the real gateway
        rig = Rig(controller="pcbf", seed=3)
        rig.start()
        rig.run(1.0)
        child = Person(rig.hw.pose.x + 9.0, 1.0, "runs_at", 3.0, 3.0)
        rig.people.append(child)
        log = []
        phase = "run"
        t_press1 = t_walk = t_press2 = None
        msg = ""
        sim_t_end = 60.0
        while rig.t < sim_t_end:
            pose = rig.hw.pose
            d = math.hypot(child.x - pose.x, child.y - pose.y)
            if phase == "run" and d < 2.0:
                child.behaviour = "stands_still"; child.vx = child.vy = 0.0
                phase = "stand"
            if phase == "stand" and rig.gw.state == "AWAITING_PERSON" and t_press1 is None:
                t_press1 = rig.t + 2.0
            if t_press1 is not None and phase == "stand" and rig.t >= t_press1:
                r, _ = rig.release()
                msg = f"Person presses release: {r}"
                phase = "walk_wait"
                t_walk = rig.t + 2.0
            if phase == "walk_wait" and rig.t >= t_walk:
                child.behaviour = "adult_walk"; child.v_max = 1.3
                child.p["heading"] = (1.0, 0.0)
                phase = "walk"
                msg = "Child walks away. Release needs 10 s with no person detected."
            if phase == "walk" and rig.gw.last_person_t is not None and \
                    rig.t - rig.gw.last_person_t > 10.2 and t_press2 is None:
                r, _ = rig.release()
                msg = f"Person checks the area and presses release: {r}. 3 s countdown."
                t_press2 = rig.t
                phase = "count"
            if phase == "count" and rig.gw.state == "MOWING":
                msg = "Released by a person: blade restarted, mowing resumes."
                phase = "done"
                sim_t_end = rig.t + 3.0
            alert = rig.alerts.delivered[-1]["message"] if rig.alerts.delivered else ""
            clear = None if rig.gw.last_person_t is None else rig.t - rig.gw.last_person_t
            log.append(dict(t=rig.t, mower=(pose.x, pose.y, pose.th), child=(child.x, child.y),
                            tracks=[(tr.x, tr.y) for tr in rig.gw.tracker.tracks], blade=rig.hw.blade_spinning(),
                            state=rig.gw.state, H=None if rig.gw.last_decision is None else rig.gw.last_decision.H,
                            alert=alert, msg=msg, clear=clear, phase=phase))
            rig.step(drive=(rig.gw.state == "MOWING"))
        hold(5, card(["Part 2: the handoff",
                      "MOWING -> STOPPING -> LOCKED -> AWAITING_PERSON -> MOWING",
                      "Only a person can release it. There is no automatic or timed restart.",
                      "The alert informs; the automatic stop is what protects the child."]))
        for k, e in enumerate(log):
            speed = 1 if e["phase"] in ("run", "count", "done") else 6
            if speed > 1 and k % speed:
                continue
            fig.clf()
            a = fig.add_axes([0.02, 0.12, 0.55, 0.78])
            draw_world(a, e["mower"], [e["child"]], e["tracks"], e["blade"], "Predictive CBF through the gateway",
                       e["mower"][0] + 3, e["mower"][1], span=12)
            fig.text(0.60, 0.86, f"State: {e['state']}", fontsize=18, color=TXT, weight="bold")
            fig.text(0.60, 0.80, f"simulated time {e['t']:.1f} s" + ("   (fast-forward 6x)" if speed > 1 else ""),
                     fontsize=11, color=TXT2)
            y = 0.72
            if e["alert"]:
                fig.text(0.60, y, "Alert sent to a person:", fontsize=11, color=TXT)
                lines = wrap(e["alert"])
                for j, l in enumerate(lines[:6]):
                    fig.text(0.60, y - 0.045 * (j + 1), l, fontsize=10, color=TXT2)
                y -= 0.045 * (len(lines[:6]) + 2)
            if e["msg"]:
                for j, l in enumerate(wrap(e["msg"])):
                    fig.text(0.60, y - 0.045 * j, l, fontsize=11, color=TXT)
                y -= 0.045 * (len(wrap(e["msg"])) + 1)
            if e["clear"] is not None and e["state"] != "MOWING":
                fig.text(0.60, y, f"Time since a person was last detected: {min(e['clear'], 99):.1f} s (need 10 s)",
                         fontsize=10, color=TXT2)
            fig.text(0.02, 0.04, "Simulation only. Release needs: blade stopped, sensors healthy, no person for 10 s, "
                                 "and a confirmation from the mower's physical console.", fontsize=10, color=TXT2)
            writer.grab_frame()
            if e["msg"] and k + 1 < len(log) and log[k + 1]["msg"] != e["msg"]:
                hold(1.2, lambda: None)

        # ---- part 3: results card, numbers read from file
        m = S["main"]
        def p(k, met="harm"):
            e = m[k][met]
            return f"{100*e['p']:.1f}% (95% CI {100*e['lo']:.1f}-{100*e['hi']:.1f}%)"
        def pn(k):
            return f"{100*S['nuis'][k]['unneeded']['p']:.1f}%"
        n = m["runs_at|pcbf"]["harm"]["n"]
        ca = S["main_classes"].get("appears|pcbf", {})
        n_h = sum(ca.values())
        hold(9, card(["Results (simulation, n = %d per scenario)" % n,
                      "Child runs at mower, harm:",
                      "no filter %s;  fixed 5 m stop %s" % (p("runs_at|none"), p("runs_at|fixed5")),
                      "fixed 8 m stop %s;  predictive CBF %s" % (p("runs_at|fixed8"), p("runs_at|pcbf")),
                      "Child appears 3-6 m away, harm with predictive CBF: %s" % p("appears|pcbf"),
                      "(%d of %d harms: physically unavoidable even with an instant stop)" % (ca.get("a_unavoidable", 0), n_h),
                      "Child passes 2.5-8 m, stops with predictive CBF: %s" % p("passes|pcbf", "unneeded")]
                     + (["Passing 3-12 m, never in danger (1.5 s blade): stops %s, tight-reach filter %s" % (
                         pn("grid|passes|pcbf|1.5|all"), pn("grid|passes|pcbf_tight|1.5|all"))] if "nuis" in S else []),
                     sub=f"Numbers read from {summ_path}. Zero harm in n trials is not zero risk."))
        hold(7, card(["Known failure that remains",
                      "If the sensor never detects the child but reports itself healthy,",
                      "a single-sensor filter cannot stop. A second, different sensor helps,",
                      "but failures that blind both at once remain. Not certified; not for real use."]))
    return clip.close()


CLIPS = ("overview", "preaction", "stop", "sensors", "handoff", "failure")
GIF_CUT = {"overview": (14, 12), "preaction": (3, 10), "stop": (1, 10), "sensors": (1, 9),
           "handoff": (2, 12), "failure": (1, 9)}


def make_gif(mp4, gif, start, dur, width=720):
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    vf = (f"fps=8,scale={width}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=64:stats_mode=diff[p];"
          "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle")
    subprocess.run([ff, "-v", "error", "-y", "-ss", str(start), "-t", str(dur), "-i", mp4, "-vf", vf, gif],
                   check=True)


def main():
    import demo_clips as D
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="demo_output")
    ap.add_argument("--only", default="")
    ap.add_argument("--gif", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    summ_path = "results/summary.json"
    S = json.load(open(summ_path))
    only = [x for x in a.only.split(",") if x] or list(CLIPS)
    funcs = {"overview": lambda p, S: render_overview(p), "preaction": D.clip_preaction, "stop": D.clip_stop,
             "sensors": D.clip_sensors, "handoff": D.clip_handoff, "failure": D.clip_failure}
    man_path = os.path.join(a.out, "demo_manifest.json")
    manifest = json.load(open(man_path)) if os.path.exists(man_path) else {}
    import time as _t
    for name in only:
        t0 = _t.time()
        path = os.path.join(a.out, f"{name}.mp4")
        manifest[name] = funcs[name](path, S)
        mb = os.path.getsize(path) / 1e6
        print(f"  {name}.mp4  {manifest[name]['frames'] / FPS:5.1f} s  {mb:4.1f} MB  ({_t.time() - t0:.0f} s to render)",
              flush=True)
        if a.gif:
            st, du = GIF_CUT[name]
            make_gif(path, os.path.join(a.out, f"{name}.gif"), st, du)
            print(f"  {name}.gif  {os.path.getsize(os.path.join(a.out, f'{name}.gif')) / 1e6:4.1f} MB", flush=True)
        with open(man_path, "w") as f:      # saved after every clip, so a later failure keeps the rest
            json.dump(manifest, f, indent=1)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
