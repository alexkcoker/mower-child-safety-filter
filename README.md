# mowersafe: a predictive child-safety gateway for a robot mower (simulation)

A robot mower must be harmless before a child running onto the lawn can reach it, and only a person may restart it. This repository contains:

* a simulator of a mower, its blade, children and adults, and failing sensors;
* a **predictive control barrier function (CBF)** filter;
* a **MowerGateway** that is the only path to the simulated mower;
* tests that try to break it;
* an experiment harness that regenerates every number in `submission/`.

**Simulation only.** No real mower, blade, sensor, network or person is involved. Nothing here is certified, proven safe or ready for real use.

Submission for the Drawerrr *AI mobility safety challenge*. Documents are in [`submission/`](submission/): [OVERVIEW](submission/OVERVIEW.md), [TECHNICAL](submission/TECHNICAL.md), [RESULTS](submission/RESULTS.md), [SAFETY_CASE](submission/SAFETY_CASE.md), [LIMITATIONS](submission/LIMITATIONS.md), [REPRODUCE](submission/REPRODUCE.md), and a [demo video](submission/demo/demo.mp4).

## Project overview

Children can outrun robot mowers, and blades spin on after cut-off. A stop that waits until a child is "close" is often too late. We put every command through one gateway that checks, every 50 ms, whether starting to stop *now* would still leave the mower stopped, with its blade at rest, before any motion the child is capable of could reach it. If not, it cuts the blade, brakes and locks until a person releases it at the mower.

## Challenge approach: where the safeguard acts

```
planner / app / agent ──► MowerGateway ──► (simulated) mower actuators
                          validate → authorize → predictive CBF + no-go → log → execute
                          stop: execute first, log after (never delayed)
                          watchdog: separate path, cuts blade if the gateway goes silent
                          handoff: MOWING → STOPPING → LOCKED → AWAITING_PERSON → MOWING (person only)
```

The safeguard acts **before** each movement is committed. It re-checks the active command every tick against fresh perception, and it stops the mower before the child can arrive, not after contact.

## Supporting evidence (simulation, 95% Wilson intervals)

| Scenario | No filter | Fixed stop 5 m | Fixed stop 8 m | Predictive CBF | Predictive CBF, tight reach (new) |
|---|---|---|---|---|---|
| Child runs at mower: harm | 100.0% | 83.4% | 0.3% | 0.0% (95% CI 0.0-0.1%, n = 5000) | 0.0% (95% CI 0.0-0.1%, n = 5000) |
| Child darts: harm | 100.0% | 82.5% | 0.0% | 0.0% (95% CI 0.0-0.1%, n = 5000) | 0.0% (95% CI 0.0-0.1%, n = 5000) |
| Child appears 3-6 m away: harm | 100.0% | 92.6% | 87.9% | 87.9% (95% CI 86.9-88.7%, n = 5000) | 87.9% (95% CI 86.9-88.7%, n = 5000) |
| Child passes safely: unneeded stops | - | 45.9% | 100.0% | 100.0% (95% CI 99.9-100.0%, n = 5000) | 84.2% (95% CI 83.2-85.2%, n = 5000) |
| Passing 3-12 m, never in danger: stops (1.5 s blade) | - | - | - | 49.6% | 28.0% |
| Same, with a 0.5 s blade | - | - | - | 60.8% | 0.6% |

* **Tests:** 73 of 73 unit, property and gateway tests pass. They include:
  * 20,000 fuzzed commands in two runs, 0 accepted;
  * permission attacks: direct actuator calls, self-generated approvals, disabling the filter;
  * faults: gateway crash and freeze, logging failure, lost alerts, power cycles;
  * handoff edge cases;
  * byte-identical replay from a seed.
* **Experiments:** a one-factor sweep of every factor in the challenge matrix, 10,000 randomized combined trials per controller, an adversarial search for the mildest harmful conditions, and failure classification into unavoidable, perception and filter errors. See [RESULTS](submission/RESULTS.md).

## Limitations

* The worst remaining failure is a sensor that never sees the child but reports healthy: 100.0% harm with one sensor, 50.8% with two.
* Most children who first appear within a few metres cannot be protected by any controller with a 1.5 s blade spin-down (4104 of 4393 harms in that scenario were physically unavoidable).
* The original filter stopped for 100.0% of passing children, even at 9 m. The new tight-reach variant fixes the causes, a decay-condition flaw and an exit-rule bug (RESULTS §9). With the default 1.5 s blade it still stops for most children passing 5-7 m away who were never in danger; only a faster blade brake or a better sensor fixes that.
* All parameters for children, braking and sensors are assumptions. See [LIMITATIONS](submission/LIMITATIONS.md).

## Quick start

```bash
pip install -r requirements.txt          # numpy, matplotlib, pytest (pinned)
python3 scripts/quickcheck.py            # tests + every suite at small n, about 2.5 min on 16 cores
python3 scripts/run_all.py && python3 scripts/report.py && python3 scripts/build_docs.py   # full regeneration
```

See [REPRODUCE](submission/REPRODUCE.md) for runtimes and expected output.

## Layout

| Path | Contents |
|---|---|
| `mowersafe/config.py` | Every parameter, with unit and source or "assumption" |
| `mowersafe/dynamics.py`, `children.py`, `perception.py` | Mower and blade, people, sensors and tracker |
| `mowersafe/filter.py`, `baselines.py` | Predictive CBF; no filter, fixed stops, plain CBF |
| `mowersafe/gateway.py`, `commands.py`, `authorization.py` | Gateway, validation, permissions |
| `mowersafe/handoff.py`, `watchdog.py`, `records.py` | Human handoff, watchdog, records and alerts |
| `mowersafe/sim.py`, `rig.py`, `experiments/` | Trial runner, test rig, experiment suites |
| `tests/` | Unit, property and gateway tests |
| `scripts/` | quickcheck, run_all, report, build_docs, make_demo |
| `docs/SOURCES.md` | Every external source with quotes |

## License

Not yet chosen (see submission/CHECKLIST.md).
