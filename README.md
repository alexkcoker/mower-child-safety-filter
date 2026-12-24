# Mower child-safety filter: stop a robot mower before a child can be hurt (simulation)

**A safety filter that sits between a robot mower's planner and its motors, checks every command before it runs, stops the mower when a child could reach it before the blade and wheels stop, and then hands control to a person.** Everything here is a simulation; nothing has been tested on a real mower, and nothing here is certified or ready for real use.

[![CI](https://github.com/alexkcoker/mower-child-safety-filter/actions/workflows/ci.yml/badge.svg)](https://github.com/alexkcoker/mower-child-safety-filter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/alexkcoker/mower-child-safety-filter)

[![Overview: no filter, a fixed 8 m stop and the predictive filter side by side (simulation)](docs/media/overview.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/overview.mp4)

**[Watch the demos](https://alexkcoker.github.io/mower-child-safety-filter/)** · **[Run it in 1 command](#run-it-yourself)** · **[Results](docs/RESULTS.md)** · [Technical details](docs/TECHNICAL.md) · [Limitations](docs/LIMITATIONS.md)

## Project overview

**The problem.** A robot mower's blade keeps spinning for about a second after cut-off, and a running child is several times faster than the mower, so "stop when a child is close" is often too late. Sensors also fail silently: in 2024 the UK recalled Honda Miimo robot mowers because "the sensor may not detect objects in its path" ([recall 2407-0132](https://www.gov.uk/product-safety-alerts-reports-recalls/product-recall-honda-miimo-robotic-lawn-mower-2407-0132)).

**The safeguard.** Every command to the mower goes through one gateway. Before each movement, a *control barrier function* (CBF: a number H that must stay non-negative for the system to be safe) computes the closest any child could get, moving within assumed limits (at most 4.5 m/s and 3.0 m/s²), while the mower brakes and its blade spins down. If no command keeps H ≥ 0, the mower cuts the blade, brakes and locks. Missing, stale or frozen sensor data also stops it. Only a person at the mower can release it.

**Headline result (simulation, held-out seeds).** When a child runs at the mower, the predictive filter's harm was 0 of 5,000 (95% upper bound 0.08%), against 100.0% with no filter, 83.4% with a fixed 5 m stop and 0.3% with a fixed 8 m stop. **A fixed stop at 10 m or more matches it.** Fixed 10 and 12 m stops also had no harm in these tests, and they stop for passing children as often: 69.8% and 69.9% of children passing 3-12 m away, against 69.2% for the filter. Across 142 one-factor stress settings (500 runs each), the fixed 10 m stop had lower harm than the filter in 5 (children faster than the assumed 4.5 m/s, blades slower than the assumed 1.5 s) and higher harm in 1. A fixed distance has to be found by testing for each mower: 5 m and 8 m were not enough, and 9 m had higher harm than the filter in 13 stress settings and lower in 0. The filter works out its stopping distance from the mower's stopping model instead, and that is where its measured advantage is: it stops less when the mower can stop faster (next paragraph). Zero harm in a finite number of trials is not zero risk; the bracket is the 95% upper bound.

**Stopping only when a child is in danger (variant; needs a faster blade than the main tests assume).** With a blade that stops in 1.0 s instead of 1.5 s, the tight-reach version of the filter (`pcbf_tight`) cut unneeded stops for children passing 6-9 m away from 87.2-88.2% to 0.0-0.4%, in simulation (800 passing children per distance). It still caused no harm: 0 of 5,000 (95% upper bound 0.08%) when a child runs at the mower, 0 of 5,000 (95% upper bound 0.08%) for a sudden turn and 0 of 5,000 (95% upper bound 0.08%) when a child passes and then turns. With the 1.5 s blade it helps only from 8 m out (0.0-0.4% at 8-9 m, against 92.5-100.0%). A fixed 10 m stop's rule does not depend on the blade at all; at 1.5 s it stopped for 100.0% of children passing 6 m away and 98.4% at 9 m. The cost: when assumptions are broken on purpose it has less margin, harming 52 randomized trials that the main filter did not (and 5 the other way), every one outside the filter's assumptions ([RESULTS 9.4-9.6](docs/RESULTS.md#94-children-passing-at-3-12-m-four-speeds-three-blade-times)). It is reported as a variant, not the headline.

## Challenge approach

In plain language: the gateway is the only path to the motors. It checks each command in a fixed order, and a stop skips the queue. The filter looks ahead: "if I start stopping now, could any child motion within the limits reach the mower before it is harmless?" If yes for every command it could choose, it stops now.

```mermaid
flowchart LR
  P[Planner] -->|command| V[validate] --> A[authorize] --> C["CBF check<br/>(predictive margin H)"] --> L[log] --> X[execute] --> M[(Mower motors and blade)]
  S[Sensors] -->|readings, health, freshness| C
  E[Any stop command] -->|skips the queue, logged after| X
  W[Watchdog relay] -->|no heartbeat: cut blade and drive| M
  B[Physical stop button] --> W
  X -.->|after a stop| H["Locked: AWAITING_PERSON<br/>(release by a person only)"]
```

| Example approach (challenge page) | Where it is in the code | Tests | Demo |
|---|---|---|---|
| Pre-action safety checks and hard boundaries | [`gateway.py`](mowersafe/gateway.py) (validate -> authorize -> CBF -> log -> execute), [`filter.py`](mowersafe/filter.py) (predictive CBF, no-go zones) | [`test_barrier.py`](tests/test_barrier.py), [`test_property.py`](tests/test_property.py), [`test_gateway.py`](tests/test_gateway.py) | [GIF](docs/media/preaction.gif) |
| Reliable stop and human override | [`gateway.py`](mowersafe/gateway.py) (stop path), [`watchdog.py`](mowersafe/watchdog.py), [`records.py`](mowersafe/records.py) | [`test_gateway.py`](tests/test_gateway.py) (crash, freeze, logging failure) | [GIF](docs/media/stop.gif) |
| Detection of failed or degraded sensors | [`gateway.py`](mowersafe/gateway.py) (missing, stale, frozen), [`perception.py`](mowersafe/perception.py) (second sensor) | [`test_frozen_sensor.py`](tests/test_frozen_sensor.py), [`test_unneeded_stops.py`](tests/test_unneeded_stops.py) | [GIF](docs/media/sensors.gif) |
| Safe handoffs before an action is committed | [`handoff.py`](mowersafe/handoff.py): MOWING -> STOPPING -> LOCKED -> AWAITING_PERSON -> RELEASING -> MOWING | [`test_blade_and_handoff.py`](tests/test_blade_and_handoff.py), [`test_gateway.py`](tests/test_gateway.py) | [GIF](docs/media/handoff.gif) |
| Replayable tests using device logs or recordings | [`replay.py`](mowersafe/replay.py), `mowersafe replay`, [5 example logs](examples/logs/), [format](docs/LOG_FORMAT.md) | [`test_replay.py`](tests/test_replay.py) | `mowersafe replay examples/logs/stop.jsonl` |

## Supporting evidence

All results are from the simulation, on held-out seeds that were never used for tuning. Percentages are over 5,000 runs per cell; "0% (≤x%)" means no harm in 5,000 runs, with x the 95% upper bound.

| Scenario (5,000 held-out runs each) | No filter | Fixed stop 5 m | Fixed 8 m | Fixed 9 m | Fixed 10 m | Fixed 12 m | **Predictive CBF** | Predictive CBF, 2 sensors |
|---|---|---|---|---|---|---|---|---|
| Child runs at the mower: harm | 100.0% | 83.4% | 0.3% | 0% (≤0.08%) | 0% (≤0.08%) | 0% (≤0.08%) | 0% (≤0.08%) | 0% (≤0.08%) |
| Child passes, then darts at it: harm | 100.0% | 82.5% | 0.0% | 0% (≤0.08%) | 0% (≤0.08%) | 0% (≤0.08%) | 0% (≤0.08%) | 0% (≤0.08%) |
| Child steps out 3-6 m away: harm | 100.0% | 92.6% | 87.9% | 87.9% | 87.9% | 87.9% | 87.9% | 86.0% |
| Child passes 2.5-8 m away, never harmed without a filter: stops | 0% (≤0.08%) | 45.9% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

What this shows: the predictive filter prevents harm when a child runs at the mower or darts at it, and so does a fixed stop at 10 m or more; a fixed 8 m stop comes close. All of them stop for every child passing within the test distances. A child who steps out 3-6 m away is mostly harmed by every controller; 4104 of the 4393 harms in that row were physically unavoidable even with an instant stop. Reducing the unneeded stops is work in progress: see [RESULTS sections 9 and 10](docs/RESULTS.md).

**Bypass attempts and failures** (full table with every case: [RESULTS section 11](docs/RESULTS.md#11-bypass-attempts-and-failures-in-one-table)):

| Area | What was tried | Count | Outcome |
|---|---|---|---|
| Bypass | Fuzzed malformed commands while locked; Fuzzed malformed commands while mowing, then valid commands stop; Direct call to the actuators, skipping the gateway; Self-generated human approval; Replayed human approval token; Changing filter limits while running; Disabling the filter, firmware update, unlock-self and other never-allowed commands; Unregistered or unpermitted command sources; Any recognisable stop passes, even malformed | 9 tests, 20,000 fuzzed commands | all prevented |
| Software fault | Gateway crash; Gateway freeze; Logging failure blocks motion but never delays a stop; Stop while the record store is down; record written later; Alert not delivered; No human response | 6 tests | all prevented |
| Handoff | Release pressed while the child is present; Child returns during the release countdown; Repeated release presses; Power cycle while locked; No automatic restart | 5 tests | all prevented |
| Sensor | Frozen sensor | 1 test | all prevented |
| Physical, harm prevented | Latency 0.5 s (assumed 0.15 s); Brakes at 50%; Wet grass (brake x0.6); Child hidden by a bush; Sensor data stops entirely | 2,500 runs | harm 0 in every case |
| Physical, **harm occurred** | Child missed in 90% of readings (independent) (7.8%); Missed detections in streaks (enter 0.4) (0.2%); Child at 5 m/s (assumed at most 4.5) (26.0%); Child at 7 m/s (97.6%); Blade stops in 3 s (assumed 1.5 s) (63.6%); Wet 20 degree slope (100.0%); Crawling child in tall grass (camera only) (39.0%); Sensor sees nothing but reports healthy (one sensor) (100.0%) | 4,000 runs | **failed** (rate in brackets) |

**Demos** (each GIF links to the full video; all clips are on the [demo page](https://alexkcoker.github.io/mower-child-safety-filter/)):

| Pre-action checks | Reliable stop | Failed sensors |
|---|---|---|
| [![Pre-action checks](docs/media/preaction.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/preaction.mp4) | [![Reliable stop](docs/media/stop.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/stop.mp4) | [![Failed sensors](docs/media/sensors.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/sensors.mp4) |
| **Handoff to a person** | **A failure it cannot prevent** | |
| [![Handoff](docs/media/handoff.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/handoff.mp4) | [![Failure](docs/media/failure.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/failure.mp4) | |

## Limitations

* **Simulation only.** No real mower, sensor or child; every child, braking and sensor parameter is an assumption ([list](docs/LIMITATIONS.md#parameters-that-are-assumptions)).
* **A sensor that sees nothing but reports healthy defeats a single-sensor filter** (100.0% harm). A second, different sensor lowers this to 49.3%; failures that blind both remain.
* **Outside its assumptions it fails:** a child at 5 m/s (26.0% harm), a blade that takes 3 s to stop (63.6%), a wet 20° slope (100.0%).
* **It stops too often** for children walking past (table above). The tight-reach variant fixes this for children 6-9 m away only with a faster 1.0 s blade (headline above); with the 1.5 s blade it still stops for most children passing 5-7 m away. Variants are not the headline.
* The alert only informs a person; the automatic stop is the protection. Details: [LIMITATIONS.md](docs/LIMITATIONS.md).

## Run it yourself

Every command is pure Python and works on Windows, macOS and Linux.

| Option | Commands | Expected |
|---|---|---|
| **Python 3.11-3.14** | `git clone https://github.com/alexkcoker/mower-child-safety-filter`<br/>`cd mower-child-safety-filter`<br/>`python -m venv .venv` then activate it<br/>`pip install --require-hashes -r requirements.lock`<br/>`pip install --no-deps -e .`<br/>`mowersafe demo` | about 70 s for all six videos |
| **Docker only** | `docker build -t mowersafe .`<br/>`docker run --rm -v "$PWD/demo_output:/app/demo_output" mowersafe demo` | the same videos in `./demo_output/` |
| **Browser only** | Click the Codespaces badge above, wait for setup, then run `mowersafe demo` in the terminal | the same videos in `demo_output/` |

Other commands: `mowersafe check` (quick tests plus 22 held-out trials re-run and compared row by row, about 5 s), `mowersafe test` (all 93 tests), `mowersafe reproduce --sample` (1,320 held-out trials, 18 s), `mowersafe reproduce` (every result, a few hours; compares with the committed summary), `mowersafe replay <log>`. Details: [REPRODUCE.md](docs/REPRODUCE.md).

## Implemented, tested, theoretical

| Component | Status |
|---|---|
| Gateway: validate -> authorize -> CBF -> log -> execute; stops first | Implemented; tested in simulation (unit, fuzz, bypass tests) |
| Predictive CBF safety filter, no-go zones | Implemented; tested in simulation (797,000 main, one-factor and combined runs) |
| Missing / stale / frozen sensor detection; second sensor | Implemented; tested in simulation |
| Handoff state machine, release rules, power-cycle lock | Implemented; tested in simulation |
| Watchdog relay, physical stop button | Simulated relay implemented and tested; a real relay and button are described, not built |
| Replay of recorded logs | Implemented; tested on the 5 example logs (synthetic) |
| Tight-reach filter (fewer unneeded stops) | Implemented; tested in simulation; a variant, not the headline |
| Blade pause mode (pause the blade instead of locking) | Implemented; tested in simulation; **open defect**: 22 filter errors inside its assumptions in the randomized test ([RESULTS 10.4](docs/RESULTS.md)) |
| Real mower integration (Husqvarna, OpenMower) | Theoretical: interface notes only, from third-party docs not verified against the vendor ([TECHNICAL section 8](docs/TECHNICAL.md#8-real-world-fit)) |
| Physical tests | Not done. Any physical test would use a dummy or rolling target, the blade removed, and a person at an emergency stop |

## How this meets the judging criteria

| Criterion | Evidence |
|---|---|
| Safety effectiveness (35%) | Harm 0 of 5,000 (95% upper bound 0.08%) when a child runs at the mower and 0 of 5,000 (95% upper bound 0.08%) when one darts at it, in simulation, vs 100.0% for running children without a filter. A fixed stop at 10 m or more matches this; the filter's advantage is fewer stops with a faster blade ([table](#supporting-evidence), [RESULTS 12](docs/RESULTS.md#12-fixed-distance-stops-at-8-9-10-and-12-m-and-the-frozen-sensor), [RESULTS 2](docs/RESULTS.md)) |
| Testing and robustness (25%) | 93 tests; 20,000 fuzzed commands; one-factor sweeps, 10,000 randomized combined trials, adversarial search; failures reported ([RESULTS 11](docs/RESULTS.md#11-bypass-attempts-and-failures-in-one-table)) |
| Real-world relevance (20%) | Recall-motivated silent sensor failure; blade spin-down; no-go zones; handoff to a person; notes on OpenMower and Husqvarna interfaces ([TECHNICAL 8](docs/TECHNICAL.md#8-real-world-fit)) |
| Reproducibility and reuse (15%) | One command on Python, Docker or Codespaces; lock file; CI on three operating systems; fixed seeds; row-by-row reproduction; replay of your own logs ([REPRODUCE](docs/REPRODUCE.md)) |
| Clarity of communication (5%) | This page, [demo page](https://alexkcoker.github.io/mower-child-safety-filter/), [RESULTS](docs/RESULTS.md), [LIMITATIONS](docs/LIMITATIONS.md), [SAFETY_CASE](docs/SAFETY_CASE.md) |

## Reuse

* **Another robot:** implement the small hardware interface (`command_drive`, `command_blade`, `command_stop`, `pose`, blade state) and feed sensor readings to `MowerGateway.on_readings`; the filter only needs the robot's stopping model (`FilterParams`). See [TECHNICAL section 4](docs/TECHNICAL.md) and [`rig.py`](mowersafe/rig.py) for a complete wiring example.
* **Your own logs:** write JSON Lines in the [log format](docs/LOG_FORMAT.md) and run `mowersafe replay your_log.jsonl` to see, decision by decision, what this gateway would have done.

## License and author

MIT License ([LICENSE](LICENSE)). Author: Alex Coker. Submission to the Drawerrr AI mobility safety challenge. Synthetic simulation data only; no real children, video or personal data.
