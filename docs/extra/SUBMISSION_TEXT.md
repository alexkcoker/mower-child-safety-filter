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

A single gateway between every command and a robot mower cuts the blade and brakes whenever any motion a child could make might reach the mower before it is fully stopped, and in simulation it held a running child to 0.0% harm (95% upper bound 0.08%) and kept working when the child was faster than a fixed stop distance was tuned for.

## 100-word summary

A child can outrun a robot mower, and its blade keeps spinning after cut-off. We built a simulated MowerGateway, the only path to the mower. It validates and authorizes every command, then runs a predictive control barrier function: would stopping now leave the mower stopped, blade at rest, before any possible child motion arrives? If not, it brakes, cuts the blade and locks until a person releases it. In 5,000 simulated runs of a child running at the mower, harm fell from 100.0% to 0.0%. Children appearing within a few metres, and silently failed sensors, remain unsolved.

## 300-word summary

Robot mowers are sold to families and sensors fail: in 2024 the UK recalled Honda Miimo mowers whose obstacle sensor could stick. A child can outrun a mower and blades spin on after cut-off, so stopping "when the child is close" is often too late.

We built, in simulation only, a MowerGateway: the only path to the mower. Every command is validated (expiry, replay, range), authorized (signed sources; restart needs physical-console confirmation), checked by a predictive control barrier function, then logged and executed. Stops bypass this and run first. A watchdog cuts the blade if the gateway goes silent.

Every 50 ms the filter computes a margin H: the closest any child motion within assumed limits (4.5 m/s, 3 m/s²) could get before the mower and blade stop. It passes the command nearest the planner's that keeps H ≥ 0; otherwise it brakes, cuts the blade, locks. Release needs the blade stopped, 10 s with nobody detected, and a person's confirmation.

**Results (simulation, same seeds):**

* **Child runs at the mower:** harm 0.0% (95% upper bound 0.08%); fixed 5 m stop 83.4%, fixed 8 m stop 0.3%, ordinary CBF 100.0%.
* **Child at 4.5 m/s:** fixed 8 m stop 100.0%, predictive filter 0.0%; above its assumed limit it fails (26.0% at 5 m/s).
* **Gateway attacks:** 20,000 malformed or forged commands, none moved the mower.

**Unsolved, and reported:**

* A child first seen 3-6 m away is mostly unavoidable with a 1.5 s spin-down.
* A sensor that misses the child but reports healthy defeats one sensor; a second, different sensor leaves 50.8% harm.
* Passing children: a tighter variant cut stops for children never in danger from 49.6% to 28.0% (0.6% with a 0.5 s blade), with no added harm in run-at tests, but tolerates wrong assumptions less.
