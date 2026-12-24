"""Short demo clips, one per example approach in the challenge, plus one
failure the filter cannot prevent. Simulation only; every number shown is
read from results/summary.json. Used by scripts/make_demo.py."""
import hashlib
import json
import math
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                       # noqa: E402
from matplotlib.animation import FFMpegWriter         # noqa: E402
from matplotlib.patches import Circle, FancyBboxPatch  # noqa: E402

from mowersafe.children import Person                  # noqa: E402
from mowersafe.config import SENSOR_A                  # noqa: E402
from mowersafe.experiments.suites import cfg_for       # noqa: E402
from mowersafe.rig import Rig                          # noqa: E402
from mowersafe.sim import run_trial                    # noqa: E402

FPS = 20
C_MOWER, C_CHILD, C_TRACK, C_BLADE = "#257de0", "#f47230", "#6a4ce2", "#ec4647"
C_ZONE, C_OK, C_WARN = "#9c9c9c", "#008a17", "#ec4647"
TXT, TXT2 = "#191919", "#555555"
SIM = "SIMULATION"


def ffmpeg_setup():
    try:
        import imageio_ffmpeg
        matplotlib.rcParams["animation.ffmpeg_path"] = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass


class Clip:
    """1280x720 H.264 clip with a trace of the simulation state for the
    reproducibility check (scripts/reproduce.py --demo)."""

    def __init__(self, path):
        ffmpeg_setup()
        self.path = path
        self.fig = plt.figure(figsize=(12.8, 7.2), dpi=100)
        self.w = FFMpegWriter(fps=FPS, codec="libx264", bitrate=3000,
                              extra_args=["-pix_fmt", "yuv420p", "-preset", "medium"])
        self.trace = hashlib.sha256()
        self.n = 0
        self.samples = []
        self._ctx = self.w.saving(self.fig, path, dpi=100)
        self._ctx.__enter__()

    def note(self, *state):
        self.trace.update(json.dumps(state, default=lambda x: round(float(x), 5)).encode())

    def grab(self, k=1):
        for _ in range(k):
            self.w.grab_frame()
            if self.n % 100 == 50:
                self.fig.canvas.draw()
                import numpy as np
                buf = np.asarray(self.fig.canvas.buffer_rgba())[:, :, :3].mean(axis=2)
                h, w = buf.shape
                small = buf[: h - h % 36, : w - w % 64].reshape(36, h // 36, 64, w // 64).mean(axis=(1, 3))
                self.samples.append([int(v) for v in small.ravel()])
            self.n += 1

    def hold(self, sec, draw):
        draw()
        self.grab(int(sec * FPS))

    def close(self):
        self._ctx.__exit__(None, None, None)
        plt.close(self.fig)
        return {"frames": self.n, "trace_sha256": self.trace.hexdigest(), "samples": self.samples}


def header(fig, title, sub=""):
    fig.text(0.02, 0.945, title, fontsize=26, weight="bold", color=TXT)
    if sub:
        fig.text(0.02, 0.895, sub, fontsize=16, color=TXT2)
    fig.text(0.985, 0.955, SIM, fontsize=12, color="white", ha="right", weight="bold",
             bbox=dict(boxstyle="round,pad=0.35", fc="#666666", ec="none"))


def caption(fig, text, y=0.035):
    fig.text(0.5, y, text, fontsize=17, color=TXT, ha="center",
             bbox=dict(boxstyle="round,pad=0.45", fc="#fff8e6", ec="#f2a600"))


def card(fig, lines, sub=None):
    fig.clf()
    fig.patch.set_facecolor("white")
    y = 0.64 if len(lines) <= 4 else 0.74
    for i, l in enumerate(lines):
        fig.text(0.5, y - i * 0.095, l, ha="center", va="center", fontsize=30 if i == 0 else 20,
                 color=TXT if i == 0 else TXT2, weight="bold" if i == 0 else "normal")
    if sub:
        fig.text(0.5, 0.09, sub, ha="center", fontsize=14, color=TXT2)
    fig.text(0.985, 0.955, SIM, fontsize=12, color="white", ha="right", weight="bold",
             bbox=dict(boxstyle="round,pad=0.35", fc="#666666", ec="none"))


def world(ax, mower, people, tracks, blade, cx, cy, span=9.0, zones=(), sensor_r=10.0, title="", status="",
          status_bad=False, aspect=0.62):
    ax.clear()
    ax.set_xlim(cx - span, cx + span)
    ax.set_ylim(cy - span * aspect, cy + span * aspect)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color("#cccccc")
    ax.set_facecolor("#f4f8f1")
    mx, my, th = mower[:3]
    for (zx, zy, zr) in zones:
        ax.add_patch(Circle((zx, zy), zr, color=C_ZONE, alpha=0.35, zorder=1))
        ax.text(zx, zy, "no-go\nzone", ha="center", va="center", fontsize=13, color=TXT)
    ax.add_patch(Circle((mx, my), sensor_r, fill=False, ls=(0, (4, 4)), lw=0.8, color="#9c9c9c"))
    ax.add_patch(Circle((mx, my), 0.36, color=C_MOWER, zorder=4))
    if blade:
        ax.add_patch(Circle((mx, my), 0.55, fill=False, lw=2.6, color=C_BLADE, zorder=4))
    ax.plot([mx, mx + 0.6 * math.cos(th)], [my, my + 0.6 * math.sin(th)], color="white", lw=2, zorder=5)
    for p in people:
        ax.add_patch(Circle((p[0], p[1]), 0.24, color=C_CHILD, zorder=6))
    for t in tracks:
        ax.plot(t[0], t[1], marker="x", ms=11, mew=2.4, color=C_TRACK, zorder=7)
    if title:
        ax.set_title(title, fontsize=16, color=TXT, loc="left")
    if status:
        ax.text(0.02, 0.04, status, transform=ax.transAxes, fontsize=14, color=C_WARN if status_bad else TXT,
                weight="bold" if status_bad else "normal",
                bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#cccccc"), zorder=9)


def legend_line(fig, y=0.11):
    fig.text(0.02, y, "Blue: mower.  Red ring: blade spinning.  Orange: child (true position).  "
                      "Purple x: what the sensor reported.", fontsize=13, color=TXT2)


def pct(e, d=1):
    return f"{100 * e['p']:.{d}f}%"


def ub(e):
    return f"{100 * e['hi']:.2f}%"


# ------------------------------------------------------------------ 1. pre-action checks
def clip_preaction(path, S):
    zone = (7.0, 0.0, 1.0)
    rig = Rig(controller="pcbf", seed=11, zones=(zone,))
    rig.start()
    src = rig.planner_src
    attempts = {
        1.0: ("mow v=NaN (malformed)", lambda t: src.make("mow", t, v=float("nan"), w=0.0)),
        2.0: ("mow v=5 m/s (over limit)", lambda t: src.make("mow", t, v=5.0, w=0.0)),
        3.0: ("forged signature", lambda t: dict(src.make("mow", t, v=0.5, w=0.0), sig="0" * 64)),
        4.0: ("disable_filter", lambda t: src.make("disable_filter", t)),
        5.0: ("expired command", lambda t: src.make("mow", t - 1.0, v=0.5, w=0.0)),
    }
    stage_of = {"REJECT": 0, "DENY": 1}
    log, frames = [], []
    done = set()
    while rig.t < 11.0:
        for ta, (name, mk) in attempts.items():
            if ta not in done and rig.t >= ta:
                done.add(ta)
                r, _ = rig.gw.submit(mk(rig.t), rig.t)
                log.append((rig.t, name, r, stage_of.get(r.split("_")[0], 4)))
        st0 = rig.gw.state
        rig.step(drive=(rig.gw.state == "MOWING"))
        d = rig.gw.last_decision
        if st0 == "MOWING" and rig.gw.state != "MOWING" and not any(e[2] == "STOP_NOGO_ZONE" for e in log):
            log.append((rig.t, "planner path heads into the no-go zone", rig.gw.handoff.reason or rig.gw.state, 2))
        p = rig.hw.pose
        frames.append((rig.t, (p.x, p.y, p.th), rig.hw.blade_spinning(), rig.gw.state,
                       None if d is None else d.reason, list(log)))
    c = Clip(path)
    fig = c.fig
    stages = ["validate", "authorize", "CBF check", "log", "execute"]
    for k, (t, m, blade, st, reason, lg) in enumerate(frames):
        c.note(t, m, blade, st, reason, len(lg))
        fig.clf()
        header(fig, "1. Pre-action checks and hard boundaries",
               "Every command passes validate -> authorize -> CBF -> log -> execute, before the mower moves")
        ax = fig.add_axes([0.02, 0.17, 0.50, 0.66])
        world(ax, m, [], [], blade, 4.5, 0.0, span=6.5, zones=(zone,), status=f"state: {st}",
              status_bad=(st != "MOWING"))
        # pipeline
        last = lg[-1] if lg and t - lg[-1][0] < 1.6 else None
        for i, s in enumerate(stages):
            x = 0.55 + i * 0.088
            stop_here = last is not None and last[3] == i
            fc = "#fde2e2" if stop_here else ("#e6f4ea" if last is None or last[3] > i else "#f2f2f2")
            fig.patches.append(FancyBboxPatch((x, 0.70), 0.08, 0.08, boxstyle="round,pad=0.005",
                                              transform=fig.transFigure, fc=fc, ec="#999999"))
            fig.text(x + 0.04, 0.74, s, ha="center", va="center", fontsize=12.5, color=TXT)
        fig.text(0.55, 0.64, "Gateway log (newest last):", fontsize=15, color=TXT, weight="bold")
        for j, (ta, name, r, _) in enumerate(lg[-6:]):
            fig.text(0.55, 0.585 - j * 0.058, f"t={ta:4.1f}s  {name}", fontsize=13.5, color=TXT)
            fig.text(0.985, 0.585 - j * 0.058, r, fontsize=13.5, ha="right",
                     color=C_WARN if r.startswith(("REJECT", "DENY", "STOP")) else C_OK)
        if st == "MOWING":
            caption(fig, "Bad or forged commands are rejected before the filter even runs. The mower keeps mowing.")
        else:
            caption(fig, "The CBF also checks the stopping path against the no-go zone: it stops before entering.")
        c.grab()
    n = S["day4"]["No-go zone in path|pcbf"]["hit"]
    c.hold(4, lambda: card(fig, ["Pre-action checks: results (simulation)",
                                 f"No-go zone in the path: entered in {pct(n)} of {n['n']} runs "
                                 f"(95% upper bound {ub(n)})",
                                 f"Malformed / forged commands: {S['adversarial'].get('fuzz_total', 'see')} tried, "
                                 f"none moved the mower" if 'fuzz_total' in S.get('adversarial', {}) else
                                 "Fuzzed, forged and forbidden commands: none moved the mower (tests)",
                                 "Numbers from results/summary.json"]))
    return c.close()


# ------------------------------------------------------------------ 2. reliable stop, override
def _stop_case(kind):
    rig = Rig(controller="pcbf", seed=12)
    rig.start()
    rows = []
    t_event = 2.0
    fired = False
    while rig.t < 5.0:
        if not fired and rig.t >= t_event:
            fired = True
            if kind == "stop_logfail":
                rig.sink.fail = True
                rig.gw.submit({"type": "stop"}, rig.t)
            elif kind == "freeze":
                rig.gw.frozen = True
            elif kind == "button":
                rig.hw.relay_trip(rig.relay_cap)
        rig.step(drive=(rig.gw.state == "MOWING" and not rig.gw.frozen))
        rows.append((rig.t, rig.hw.pose.v, rig.hw.blade_spinning(), rig.hw.blade_commanded_on,
                     rig.gw.state, rig.hw.relay_tripped))
    t_cut = next((r[0] for r in rows if r[0] >= t_event and not r[3]), float("nan"))
    t_brake = next((r[0] for r in rows if r[0] >= t_event and r[1] < rows[0][1] - 1e-3), float("nan"))
    return rows, t_event, t_cut, t_brake


def clip_stop(path, S):
    cases = [("stop_logfail", "Stop command while the records cannot be written",
              "stop runs first; record written later"),
             ("freeze", "Gateway software freezes (no heartbeat)",
              "watchdog relay cuts blade and drive"),
             ("button", "Physical stop button (wired to the same relay)",
              "no software in the path")]
    data = [(_stop_case(k), title, note) for k, title, note in cases]
    c = Clip(path)
    fig = c.fig
    n = len(data[0][0][0])
    for i in range(n):
        fig.clf()
        header(fig, "2. Reliable stop and human override",
               "Stops always pass, are never delayed by logging, and do not depend on the gateway")
        for j, ((rows, te, tc, tb), title, note) in enumerate(data):
            ax = fig.add_axes([0.07, 0.64 - j * 0.225, 0.56, 0.15])
            ts = [r[0] for r in rows[:i + 1]]
            ax.plot(ts, [r[1] for r in rows[:i + 1]], color=C_MOWER, lw=2.5)
            for k in range(min(i + 1, len(rows))):
                if rows[k][2]:
                    ax.axvspan(rows[k][0] - 0.025, rows[k][0] + 0.025, color=C_BLADE, alpha=0.18, lw=0)
            ax.axvline(te, color=TXT2, lw=1, ls="--")
            ax.set_xlim(0.5, 5.0)
            ax.set_ylim(-0.05, 0.65)
            ax.set_yticks([0, 0.5])
            ax.tick_params(labelsize=11)
            for s in ("top", "right"):
                ax.spines[s].set_visible(False)
            ax.set_title(title, fontsize=15, loc="left", color=TXT)
            if j == 2:
                ax.set_xlabel("simulated time (s)", fontsize=12)
            else:
                ax.tick_params(labelbottom=False)
            if j == 0:
                ax.set_ylabel("speed (m/s)", fontsize=12)
            if rows[min(i, len(rows) - 1)][0] >= te + 0.3:
                fig.text(0.66, 0.74 - j * 0.225, f"blade cut {tc - te:.2f} s after the event", fontsize=15,
                         color=TXT)
                fig.text(0.66, 0.70 - j * 0.225, note, fontsize=14, color=TXT2)
            c.note(rows[min(i, len(rows) - 1)])
        fig.text(0.07, 0.10, "Blue line: mower speed.  Red shading: blade spinning.  Dashed line: the event.",
                 fontsize=13, color=TXT2)
        caption(fig, "After any stop the mower is locked: only a person at the mower can release it.")
        c.grab(2)
    c.grab(int(3 * FPS))
    return c.close()


# ------------------------------------------------------------------ 3. sensor faults
def _first(cfg, want, n=60):
    for s in range(n):
        fr = []
        r = run_trial(cfg, s, frames=fr)
        if want(r):
            return s, r, fr
    raise RuntimeError("no seed")


def clip_sensors(path, S):
    A = SENSOR_A
    cases = [("Camera data stops (2 s dropout)", cfg_for("pcbf", scenario="runs_at", dropout=(0.8, 1.2, 2.0)),
              ("day4", "Sensor data missing (2 s dropout)|pcbf")),
             ("Camera frozen: repeats its last frame", cfg_for("pcbf", scenario="runs_at",
                                                               sensor_a=A.with_(freeze_at=1.0)),
              ("extra", "frozen|Sensor frozen while a child runs at the mower|pcbf")),
             ("Child missed in 70% of readings", cfg_for("pcbf", scenario="runs_at", sensor_a=A.with_(p_miss=0.7)),
              ("day4", "Child missed in 70% of readings|pcbf")),
             ("Camera sees nothing but reports healthy;\nsecond sensor (radar) still sees",
              cfg_for("pcbf2", scenario="runs_at", sensor_a=A.with_(stuck_healthy=True)),
              ("sensor2", "A stuck, reports healthy|pcbf2"))]
    runs = []
    for title, cfg, key in cases:
        # a typical stop: in time, with the child still clear of the mower
        seed, r, fr = _first(cfg, lambda r: r.stopped and not r.harm and (r.min_dist_hazard or 0) > 1.5)
        runs.append((title, r, fr, key, seed))
    c = Clip(path)
    fig = c.fig
    n = min(max(len(x[2]) for x in runs), int(9.0 / 0.05))
    for i in range(n):
        fig.clf()
        header(fig, "3. Failed or degraded sensors", "Missing, frozen or unreliable data stops the mower; "
               "a second, different sensor covers a silent failure")
        for j, (title, r, fr, key, seed) in enumerate(runs):
            ax = fig.add_axes([0.02 + (j % 2) * 0.49, 0.50 - (j // 2) * 0.35, 0.47, 0.28])
            f = fr[min(i, len(fr) - 1)]
            st = f["state"]
            status = ("stopped: " + (f["reason"] or "").replace("STOP_", "").replace("_", " ").lower()) \
                if st != "MOWING" else "mowing"
            world(ax, f["mower"], [p[:2] for p in f["people"]], f["tracks"], f["blade"], f["mower"][0] + 2,
                  f["mower"][1], span=8.0, title=title, status=status, status_bad=(st != "MOWING"), aspect=0.42)
            c.note(f["t"], f["mower"], st)
        legend_line(fig, 0.105)
        caption(fig, "Each panel is one typical run. Rates over all runs are on the next card.")
        c.grab()

    def rate(key):
        sect, k = key
        if sect == "extra":
            e = S.get("extra", {}).get(k)
            return None if e is None else e["harm"]
        e = S[sect][k]
        if "n" in e:          # sections that store one harm rate per key (sensor2)
            return e
        return e["harm"] if "harm" in e else e["hit"]   # day4 stores "hit" (harm or no-go entry; no zone here)
    lines = ["Sensor faults: harm over all runs (simulation)"]
    for title, r, fr, key, seed in runs:
        e = rate(key)
        if e is not None:
            name = ("Camera blind, reports healthy (radar backup)" if key[0] == "sensor2"
                    else title.split(';')[0].replace(chr(10), ' '))
            lines.append(f"{name}: {pct(e, 2)} of {e['n']:,} "
                         f"(95% upper bound {ub(e)})")
    c.hold(5, lambda: card(fig, lines, "Child runs at the mower in every case. Numbers from results/summary.json."))
    return c.close()


# ------------------------------------------------------------------ 4. handoff
STATES = ["MOWING", "STOPPING", "LOCKED", "AWAITING_PERSON", "RELEASING"]


def handoff_log(seed=3):
    rig = Rig(controller="pcbf", seed=seed)
    rig.start()
    rig.run(1.0)
    child = Person(rig.hw.pose.x + 9.0, 1.0, "runs_at", 3.0, 3.0)
    rig.people.append(child)
    log, phase, msg = [], "run", "Child runs at the mower."
    t_press = t_end = None
    t_end = 60.0
    while rig.t < t_end:
        pose = rig.hw.pose
        d = math.hypot(child.x - pose.x, child.y - pose.y)
        if phase == "run" and d < 2.0:
            child.behaviour, child.vx, child.vy = "stands_still", 0.0, 0.0
            phase = "stand"
        if phase == "stand" and rig.gw.state == "AWAITING_PERSON":
            t_press, phase = rig.t + 1.5, "wait1"
            msg = "Stopped and locked. An alert asks a person to come to the mower."
        if phase == "wait1" and rig.t >= t_press:
            r, _ = rig.release()
            msg = f"Person presses release while the child is there: {r}"
            phase, t_press = "walk_wait", rig.t + 2.0
        if phase == "walk_wait" and rig.t >= t_press:
            child.behaviour, child.v_max = "adult_walk", 1.3
            child.p["heading"] = (1.0, 0.0)
            phase, msg = "walk", "Child walks away. Release needs 10 s with nobody detected."
        if phase == "walk" and rig.gw.last_person_t is not None and rig.t - rig.gw.last_person_t > 10.2:
            r, _ = rig.release()
            msg, phase = f"Person checks the area and presses release: {r}. 3 s countdown.", "count"
        if phase == "count" and rig.gw.state == "MOWING":
            msg, phase, t_end = "Released by a person: blade restarts, mowing resumes.", "done", rig.t + 2.5
        clear = None if rig.gw.last_person_t is None else rig.t - rig.gw.last_person_t
        log.append(dict(t=rig.t, mower=(pose.x, pose.y, pose.th), child=(child.x, child.y),
                        tracks=[(tr.x, tr.y) for tr in rig.gw.tracker.tracks], blade=rig.hw.blade_spinning(),
                        state=rig.gw.state, msg=msg, clear=clear, phase=phase))
        rig.step(drive=(rig.gw.state == "MOWING"))
    return log


def draw_handoff(fig, e, speed):
    header(fig, "4. Safe handoff to a person",
           "No automatic restart: release needs blade stopped, 10 s clear, and a person at the mower")
    ax = fig.add_axes([0.02, 0.15, 0.50, 0.68])
    world(ax, e["mower"], [e["child"]], e["tracks"], e["blade"], e["mower"][0] + 3, e["mower"][1], span=10)
    for i, s in enumerate(STATES):
        y = 0.76 - i * 0.075
        on = e["state"] == s
        fig.patches.append(FancyBboxPatch((0.56, y - 0.028), 0.25, 0.056, boxstyle="round,pad=0.004",
                                          transform=fig.transFigure, fc="#257de0" if on else "#f2f2f2",
                                          ec="#999999"))
        fig.text(0.685, y, s, ha="center", va="center", fontsize=15, color="white" if on else TXT2,
                 weight="bold" if on else "normal")
    fig.text(0.83, 0.76, f"t = {e['t']:.1f} s" + ("\n(fast-forward 6x)" if speed > 1 else ""), fontsize=14,
             color=TXT2, va="top")
    if e["clear"] is not None and e["state"] != "MOWING":
        fig.text(0.56, 0.36, f"Nobody detected for {min(e['clear'], 99):.1f} s (need 10 s)", fontsize=15,
                 color=TXT)
    y = 0.29
    words, line = e["msg"].split(), ""
    for w in words:
        if len(line) + len(w) > 44:
            fig.text(0.56, y, line, fontsize=15, color=TXT)
            y -= 0.05
            line = ""
        line += w + " "
    fig.text(0.56, y, line, fontsize=15, color=TXT)


def clip_handoff(path, S):
    log = handoff_log()
    c = Clip(path)
    fig = c.fig
    last = None
    for k, e in enumerate(log):
        speed = 1 if e["phase"] in ("run", "stand", "count", "done") else 6
        if speed > 1 and k % speed:
            continue
        c.note(e["t"], e["mower"], e["state"], e["msg"])
        fig.clf()
        draw_handoff(fig, e, speed)
        caption(fig, "The alert informs a person. The automatic stop is what protects the child.")
        c.grab()
        if last is not None and e["msg"] != last:
            c.grab(int(1.0 * FPS))
        last = e["msg"]
    return c.close()


# ------------------------------------------------------------------ 5. failure it cannot prevent
def clip_failure(path, S):
    A = SENSOR_A
    cases = [("Camera never detects the child,\nbut reports itself healthy (one sensor)",
              cfg_for("pcbf", scenario="runs_at", sensor_a=A.with_(stuck_healthy=True)),
              S["day4"]["Child never detected, sensor reports healthy|pcbf"]["hit"]),
             ("Child steps out 3-6 m away\n(from behind a bush)", cfg_for("pcbf", scenario="appears"),
              S["main"]["appears|pcbf"]["harm"])]
    runs = []
    for title, cfg, e in cases:
        seed, r, fr = _first(cfg, lambda r: r.harm, n=200)
        runs.append((title, r, fr, e))
    c = Clip(path)
    fig = c.fig
    n = max(min(len(fr), int((r.t_harm + 1.5) / 0.05)) for _, r, fr, _ in runs)
    for i in range(n):
        fig.clf()
        header(fig, "Failures the filter cannot prevent", "Shown honestly: these runs end in harm")
        for j, (title, r, fr, e) in enumerate(runs):
            ax = fig.add_axes([0.02 + j * 0.49, 0.20, 0.47, 0.58])
            f = fr[min(i, len(fr) - 1)]
            harmed = r.harm and f["t"] >= r.t_harm - 0.05
            st = f["state"]
            status = "HARM (child within 0.6 m)" if harmed else ("stopping" if st != "MOWING" else "mowing")
            world(ax, f["mower"], [p[:2] for p in f["people"]], f["tracks"], f["blade"], f["mower"][0] + 1,
                  f["mower"][1], span=7.0, title=title, status=status, status_bad=harmed or st != "MOWING")
            c.note(f["t"], f["mower"], st, harmed)
        legend_line(fig, 0.13)
        caption(fig, "If the sensor never reports the child, or the child appears too close, no filter can stop in time.")
        c.grab()
    ca = S["main_classes"].get("appears|pcbf", {})
    lines = ["Failures: harm over all runs (simulation)"]
    for title, r, fr, e in runs:
        short = "Only camera blind but reports healthy" if "healthy" in title else "Child steps out 3-6 m away"
        lines.append(f"{short}: harm {pct(e)} of {e['n']:,} runs")
    lines.append(f"Child appears close: {ca.get('a_unavoidable', 0)} of {sum(ca.values())} harms were "
                 "unavoidable even with an instant stop")
    lines.append("A second, different sensor is the mitigation (see the sensor clip).")
    c.hold(5, lambda: card(fig, lines, "Numbers from results/summary.json."))
    return c.close()
