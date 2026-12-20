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

A single gateway between every command and a robot mower cuts the blade and brakes whenever any motion a child could make might reach the mower before it is fully stopped, and in simulation it held a running child to {{ P("main","runs_at|pcbf") }} harm (95% upper bound {{ UB("main","runs_at|pcbf","harm",2) }}) and kept working when the child was faster than a fixed stop distance was tuned for.

## 100-word summary

A child can outrun a robot mower, and its blade keeps spinning after cut-off. We built a simulated MowerGateway, the only path to the mower. It validates and authorizes every command, then runs a predictive control barrier function: would stopping now leave the mower stopped, blade at rest, before any possible child motion arrives? If not, it brakes, cuts the blade and locks until a person releases it. In {{ N("main","runs_at|pcbf") }} simulated runs of a child running at the mower, harm fell from {{ P("main","runs_at|none") }} to {{ P("main","runs_at|pcbf") }}. Children appearing within a few metres, and silently failed sensors, remain unsolved.

## 300-word summary

Robot mowers are sold to families, and their sensors can fail: in 2024 the UK recalled Honda Miimo mowers whose obstacle sensor could stick. A child can outrun a mower, and the blade keeps spinning after cut-off, so stopping "when the child is close" is often too late.

We built, in simulation only, a MowerGateway that is the only path to the mower. Every command is validated (expiry, replay, range; never silently corrected), authorized (signed sources; restarting needs a physical-console confirmation software cannot forge), checked by a predictive control barrier function, then logged and executed. Stops skip all of that and execute first. A separate watchdog cuts the blade if the gateway goes silent.

Every 50 ms the filter computes a margin H: the closest any child motion within assumed limits (4.5 m/s, 3 m/s²) could get while the mower brakes and its blade spins down. It allows the command closest to the planner's that keeps H non-negative; otherwise it brakes, cuts the blade and locks. Release needs the blade stopped, 10 s with nobody detected, and a person's confirmation.

**Results (simulation, same seeds):**

* **Child runs at the mower:** harm {{ P("main","runs_at|pcbf") }} (95% upper bound {{ UB("main","runs_at|pcbf","harm",2) }}); fixed 5 m stop {{ P("main","runs_at|fixed5") }}, fixed 8 m stop {{ P("main","runs_at|fixed8") }}, ordinary CBF {{ P("main","runs_at|cbf_plain") }}.
* **Child at 4.5 m/s:** fixed 8 m stop {{ P("ofat","child_speed|4.5|fixed8") }}, predictive filter {{ P("ofat","child_speed|4.5|pcbf") }}; above its assumed limit it fails ({{ P("ofat","child_speed|5.0|pcbf") }} at 5 m/s).
* **Gateway attacks:** {{ TESTS("fuzz_commands") }} malformed or forged commands, none moved the mower.

**Unsolved, and reported:**

* A child first seen 3-6 m away is mostly unavoidable with a 1.5 s blade spin-down.
* A sensor that misses the child but reports healthy defeats one sensor; a second, different sensor leaves {{ P("day4","Child never detected, sensor reports healthy|pcbf2","hit") }} harm.
* A passing child causes an unneeded stop in {{ P("main","passes|pcbf","unneeded") }} of trials, even 9 m away.
