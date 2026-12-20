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

| Scenario | No filter | Fixed stop 5 m | Fixed stop 8 m | Predictive CBF |
|---|---|---|---|---|
| Child runs at mower: harm | {{ P("main","runs_at|none") }} | {{ P("main","runs_at|fixed5") }} | {{ P("main","runs_at|fixed8") }} | {{ R("main","runs_at|pcbf") }} |
| Child darts: harm | {{ P("main","dart|none") }} | {{ P("main","dart|fixed5") }} | {{ P("main","dart|fixed8") }} | {{ R("main","dart|pcbf") }} |
| Child appears 3-6 m away: harm | {{ P("main","appears|none") }} | {{ P("main","appears|fixed5") }} | {{ P("main","appears|fixed8") }} | {{ R("main","appears|pcbf") }} |
| Child passes safely: unneeded stops | - | {{ P("main","passes|fixed5","unneeded") }} | {{ P("main","passes|fixed8","unneeded") }} | {{ R("main","passes|pcbf","unneeded") }} |

* **Tests:** {{ TESTS('passed') }} of {{ TESTS('tests') }} unit, property and gateway tests pass. They include:
  * {{ TESTS("fuzz_commands") }} fuzzed commands in two runs, {{ TESTS("fuzz_accepted") }} accepted;
  * permission attacks: direct actuator calls, self-generated approvals, disabling the filter;
  * faults: gateway crash and freeze, logging failure, lost alerts, power cycles;
  * handoff edge cases;
  * byte-identical replay from a seed.
* **Experiments:** a one-factor sweep of every factor in the challenge matrix, {{ N("combined","pcbf") }} randomized combined trials per controller, an adversarial search for the mildest harmful conditions, and failure classification into unavoidable, perception and filter errors. See [RESULTS](submission/RESULTS.md).

## Limitations

* The worst remaining failure is a sensor that never sees the child but reports healthy: {{ P("day4","Child never detected, sensor reports healthy|pcbf","hit") }} harm with one sensor, {{ P("day4","Child never detected, sensor reports healthy|pcbf2","hit") }} with two.
* Most children who first appear within a few metres cannot be protected by any controller with a 1.5 s blade spin-down ({{ C("main_classes","appears|pcbf","a_unavoidable") }} of {{ CT("main_classes","appears|pcbf") }} harms in that scenario were physically unavoidable).
* A passing child stops the mower unnecessarily in {{ P("main","passes|pcbf","unneeded") }} of trials, even when passing 9 m away.
* All parameters for children, braking and sensors are assumptions. See [LIMITATIONS](submission/LIMITATIONS.md).

## Quick start

```bash
pip install -r requirements.txt          # numpy, matplotlib, pytest (pinned)
python3 scripts/quickcheck.py            # tests + every suite at small n, < 2 min on 16 cores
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

{{ "Not yet chosen (see submission/CHECKLIST.md)." }}
