# Submission text

## What the Submit page asks for (read on 2026-12-19)

The Submit page at https://www.drawerrr.com/challenge/ai-safety-and-control/autonomous-mobility-physical-ai-safety/submit has these fields only:

* **Name*** (you fill this in)
* **Email*** (you fill this in)
* **School or uni affiliation** (optional)
* **Link*** (one link to the project: a repository, project page or document)
* A "Partner opportunities consent" checkbox (optional)

It has no title, pitch or summary fields. It says the README or project post should give reviewers enough to evaluate the project, under four headings: **Project overview, Challenge approach, Supporting evidence, Limitations**. The root `README.md` uses exactly those headings. The texts below are for the README, the project post, or any place the link lands. **Check the page again before submitting**, because forms change.

## Title

Stop before the child arrives: a predictive safety gateway for robot mowers (simulation)

## One-sentence pitch

Every command to a robot mower passes through one gateway, which cuts the blade and brakes whenever any motion a child is capable of could reach the mower before it is fully stopped, and lets only a person restart it. In simulation this gave {{ P("main","runs_at|pcbf") }} harm (95% upper bound {{ UB("main","runs_at|pcbf","harm",2) }}) where a fixed 5 m stop gave {{ P("main","runs_at|fixed5") }}.

## 100-word summary

A child can outrun a robot mower, and its blade keeps spinning after cut-off. We built a simulated MowerGateway: the only path to the mower. It validates and authorizes every command, then runs a predictive control barrier function. The filter asks whether stopping now would still leave the mower stopped, blade at rest, before any possible child motion arrives. If not, it brakes, cuts the blade and locks until a person releases it. In {{ N("main","runs_at|pcbf") }} simulated runs of a child running at the mower, harm fell from {{ P("main","runs_at|none") }} to {{ P("main","runs_at|pcbf") }}. Children who appear within a few metres, and silently failed sensors, remain unsolved.

## 300-word summary

Robot mowers are sold to families, and their sensors can fail: in 2024 the UK recalled Honda Miimo mowers whose obstacle sensor could stick. A child can outrun a mower, and the blade keeps spinning after it is cut, so stopping "when the child is close" is often too late.

We built, in simulation only, a MowerGateway that is the only path to the mower. Every command is checked in a fixed order:

* **validated:** expiry, replay, range, never silently corrected;
* **authorized:** signed sources only; restarting needs a confirmation from the mower's physical console that software cannot forge;
* **checked by a predictive control barrier function**, then logged and executed.

Stop commands skip all of that and execute first. A separate watchdog cuts the blade if the gateway goes silent.

The filter evaluates, every 50 ms, a safety margin H: the closest any child motion within assumed limits (4.5 m/s, 3 m/s²) could get to the mower while it brakes and its blade spins down. It allows the command closest to the planner's that keeps H non-negative. Otherwise it cuts the blade, brakes and locks. Release needs the blade stopped, 10 s with nobody detected, and a person's confirmation.

**Results (simulation, 95% Wilson intervals, same seeds for all controllers):**

* **Child runs at the mower:** harm {{ P("main","runs_at|pcbf") }} (upper bound {{ UB("main","runs_at|pcbf","harm",2) }}), against {{ P("main","runs_at|fixed5") }} for a fixed 5 m stop and {{ P("main","runs_at|cbf_plain") }} for an ordinary CBF.
* **Child 0.5 m/s faster than the 8 m stop is tuned for:** that stop fails, while the predictive filter adapts.
* **Gateway attacks:** 20,000 malformed or forged commands moved nothing.

**What remains, and is reported:**

* A child first seen 3-6 m away is mostly unavoidable with a 1.5 s blade spin-down.
* A sensor that never sees the child but reports healthy defeats one sensor. A second, different sensor reduces this to {{ P("day4","Child never detected, sensor reports healthy|pcbf2","hit") }}.
* Passing children cause many unneeded stops.

The largest remaining lever is a faster blade brake.
