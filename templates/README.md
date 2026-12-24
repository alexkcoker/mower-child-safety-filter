# Mower child-safety filter: stop a robot mower before a child can be hurt (simulation)

**A safety filter that sits between a robot mower's planner and its motors, checks every command before it runs, stops the mower when a child could reach it before the blade and wheels stop, and then hands control to a person.** Everything here is a simulation; nothing has been tested on a real mower, and nothing here is certified or ready for real use.

[![CI](https://github.com/alexkcoker/mower-child-safety-filter/actions/workflows/ci.yml/badge.svg)](https://github.com/alexkcoker/mower-child-safety-filter/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/alexkcoker/mower-child-safety-filter)

[![Overview: no filter, a fixed 8 m stop and the predictive filter side by side (simulation)](docs/media/overview.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/overview.mp4)

**[Watch the demos](https://alexkcoker.github.io/mower-child-safety-filter/)** · **[Run it in 1 command](#run-it-yourself)** · **[Results](docs/RESULTS.md)** · [Technical details](docs/TECHNICAL.md) · [Limitations](docs/LIMITATIONS.md)

## Project overview

**The problem.** A robot mower's blade keeps spinning for about a second after cut-off, and a running child is several times faster than the mower, so "stop when a child is close" is often too late. Sensors also fail silently: in 2024 the UK recalled Honda Miimo robot mowers because "the sensor may not detect objects in its path" ([recall 2407-0132](https://www.gov.uk/product-safety-alerts-reports-recalls/product-recall-honda-miimo-robotic-lawn-mower-2407-0132)).

**The safeguard.** Every command to the mower goes through one gateway. Before each movement, a *control barrier function* (CBF: a number H that must stay non-negative for the system to be safe) computes the closest any child could get, moving within assumed limits (at most {{ S["params"]["child_v_max"] }} m/s and {{ S["params"]["child_a_max"] }} m/s²), while the mower brakes and its blade spins down. If no command keeps H ≥ 0, the mower cuts the blade, brakes and locks. Missing, stale or frozen sensor data also stops it. Only a person at the mower can release it.

**Headline result (simulation, held-out seeds).** When a child runs at the mower, the predictive filter's harm was {{ Z("main","runs_at|pcbf") }}, against {{ P("main","runs_at|none") }} with no filter, {{ P("main","runs_at|fixed5") }} with a fixed 5 m stop and {{ P("main","runs_at|fixed8") }} with a fixed 8 m stop. **A fixed stop at 10 m or more matches it.** Fixed 10 and 12 m stops also had no harm in these tests, and they stop for passing children as often: {{ P("extra","grid|fixed10","locked") }} and {{ P("extra","grid|fixed12","locked") }} of children passing 3-12 m away, against {{ P("extra","grid|pcbf","locked") }} for the filter. Across {{ S["extra"]["ofat_vs_fixed"]["fixed10"]["settings"] }} one-factor stress settings (500 runs each), the fixed 10 m stop had lower harm than the filter in {{ len(S["extra"]["ofat_vs_fixed"]["fixed10"]["fixed_lower_harm"]) }} (children faster than the assumed 4.5 m/s, blades slower than the assumed 1.5 s) and higher harm in {{ len(S["extra"]["ofat_vs_fixed"]["fixed10"]["filter_lower_harm"]) }}. A fixed distance has to be found by testing for each mower: 5 m and 8 m were not enough, and 9 m had higher harm than the filter in {{ len(S["extra"]["ofat_vs_fixed"]["fixed9"]["filter_lower_harm"]) }} stress settings and lower in {{ len(S["extra"]["ofat_vs_fixed"]["fixed9"]["fixed_lower_harm"]) }}. The filter works out its stopping distance from the mower's stopping model instead, and that is where its measured advantage is: it stops less when the mower can stop faster (next paragraph). Zero harm in a finite number of trials is not zero risk; the bracket is the 95% upper bound.

**Stopping only when a child is in danger (variant; needs a faster blade than the main tests assume).** With a blade that stops in 1.0 s instead of 1.5 s, the tight-reach version of the filter (`pcbf_tight`) cut unneeded stops for children passing 6-9 m away from {{ BAND("pcbf","1.0") }} to {{ BAND("pcbf_tight","1.0") }}, in simulation ({{ N("nuis","grid|passes|pcbf_tight|1.0|6","unneeded") }} passing children per distance). It still caused no harm: {{ Z("nuis","harm|runs_at|pcbf_tight|1.0") }} when a child runs at the mower, {{ Z("nuis","harm|dart|pcbf_tight|1.0") }} for a sudden turn and {{ Z("nuis","harm|pass_turn|pcbf_tight|1.0") }} when a child passes and then turns. With the 1.5 s blade it helps only from 8 m out ({{ BAND("pcbf_tight","1.5",(8, 9)) }} at 8-9 m, against {{ BAND("pcbf","1.5",(8, 9)) }}). A fixed 10 m stop's rule does not depend on the blade at all; at 1.5 s it stopped for {{ P("extra","grid|fixed10|6","locked") }} of children passing 6 m away and {{ P("extra","grid|fixed10|9","locked") }} at 9 m. The cost: when assumptions are broken on purpose it has less margin, harming {{ S["tight"]["combined_paired"]["newly_harmed"] }} randomized trials that the main filter did not (and {{ S["tight"]["combined_paired"]["newly_safe"] }} the other way), every one outside the filter's assumptions ([RESULTS 9.4-9.6](docs/RESULTS.md#94-children-passing-at-3-12-m-four-speeds-three-blade-times)). It is reported as a variant, not the headline.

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

{{ TABLE("readme_main") }}

What this shows: the predictive filter prevents harm when a child runs at the mower or darts at it, and so does a fixed stop at 10 m or more; a fixed 8 m stop comes close. All of them stop for every child passing within the test distances. A child who steps out 3-6 m away is mostly harmed by every controller; {{ C("main_classes","appears|pcbf","a_unavoidable") }} of the {{ CT("main_classes","appears|pcbf") }} harms in that row were physically unavoidable even with an instant stop. Reducing the unneeded stops is work in progress: see [RESULTS sections 9 and 10](docs/RESULTS.md).

**Bypass attempts and failures** (full table with every case: [RESULTS section 11](docs/RESULTS.md#11-bypass-attempts-and-failures-in-one-table)):

{{ TABLE("bypass_short") }}

**Demos** (each GIF links to the full video; all clips are on the [demo page](https://alexkcoker.github.io/mower-child-safety-filter/)):

| Pre-action checks | Reliable stop | Failed sensors |
|---|---|---|
| [![Pre-action checks](docs/media/preaction.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/preaction.mp4) | [![Reliable stop](docs/media/stop.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/stop.mp4) | [![Failed sensors](docs/media/sensors.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/sensors.mp4) |
| **Handoff to a person** | **A failure it cannot prevent** | |
| [![Handoff](docs/media/handoff.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/handoff.mp4) | [![Failure](docs/media/failure.gif)](https://alexkcoker.github.io/mower-child-safety-filter/media/failure.mp4) | |

## Limitations

* **Simulation only.** No real mower, sensor or child; every child, braking and sensor parameter is an assumption ([list](docs/LIMITATIONS.md#parameters-that-are-assumptions)).
* **A sensor that sees nothing but reports healthy defeats a single-sensor filter** ({{ P("day4","Child never detected, sensor reports healthy|pcbf","hit") }} harm). A second, different sensor lowers this to {{ P("sensor2","A stuck, reports healthy|pcbf2") }}; failures that blind both remain.
* **Outside its assumptions it fails:** a child at 5 m/s ({{ P("ofat","child_speed|5.0|pcbf") }} harm), a blade that takes 3 s to stop ({{ P("ofat","blade_stop_s|3.0|pcbf") }}), a wet 20° slope ({{ P("ofat","slope_deg_wet|20|pcbf") }}).
* **It stops too often** for children walking past (table above). The tight-reach variant fixes this for children 6-9 m away only with a faster 1.0 s blade (headline above); with the 1.5 s blade it still stops for most children passing 5-7 m away. Variants are not the headline.
* The alert only informs a person; the automatic stop is the protection. Details: [LIMITATIONS.md](docs/LIMITATIONS.md).

## Run it yourself

Every command is pure Python and works on Windows, macOS and Linux.

| Option | Commands | Expected |
|---|---|---|
| **Python 3.11-3.14** | `git clone https://github.com/alexkcoker/mower-child-safety-filter`<br/>`cd mower-child-safety-filter`<br/>`python -m venv .venv` then activate it<br/>`pip install --require-hashes -r requirements.lock`<br/>`pip install --no-deps -e .`<br/>`mowersafe demo` | {{ S["demo_runtime"]["text"] }} |
| **Docker only** | `docker build -t mowersafe .`<br/>`docker run --rm -v "$PWD/demo_output:/app/demo_output" mowersafe demo` | the same videos in `./demo_output/` |
| **Browser only** | Click the Codespaces badge above, wait for setup, then run `mowersafe demo` in the terminal | the same videos in `demo_output/` |

Other commands: `mowersafe check` (quick tests plus {{ S["check_runtime"]["n"] }} held-out trials re-run and compared row by row, {{ S["check_runtime"]["text"] }}), `mowersafe test` (all {{ TESTS("passed") }} tests), `mowersafe reproduce --sample` ({{ S["sample_runtime"]["n"] }} held-out trials, {{ S["sample_runtime"]["text"] }}), `mowersafe reproduce` (every result, a few hours; compares with the committed summary), `mowersafe replay <log>`. Details: [REPRODUCE.md](docs/REPRODUCE.md).

## Implemented, tested, theoretical

| Component | Status |
|---|---|
| Gateway: validate -> authorize -> CBF -> log -> execute; stops first | Implemented; tested in simulation (unit, fuzz, bypass tests) |
| Predictive CBF safety filter, no-go zones | Implemented; tested in simulation ({{ "{:,}".format(S["trials"]["main"] + S["trials"]["ofat"] + S["trials"]["combined"]) }} main, one-factor and combined runs) |
| Missing / stale / frozen sensor detection; second sensor | Implemented; tested in simulation |
| Handoff state machine, release rules, power-cycle lock | Implemented; tested in simulation |
| Watchdog relay, physical stop button | Simulated relay implemented and tested; a real relay and button are described, not built |
| Replay of recorded logs | Implemented; tested on the 5 example logs (synthetic) |
| Tight-reach filter (fewer unneeded stops) | Implemented; tested in simulation; a variant, not the headline |
| Blade pause mode (pause the blade instead of locking) | Implemented; tested in simulation; **open defect**: <!--IF soft-->{{ S["soft"]["c_investigation"]["persist_classes"].get("c_filter", 0) }} filter errors inside its assumptions in the randomized test ([RESULTS 10.4](docs/RESULTS.md))<!--ELSE-->held-out results pending<!--END--> |
| Real mower integration (Husqvarna, OpenMower) | Theoretical: interface notes only, from third-party docs not verified against the vendor ([TECHNICAL section 8](docs/TECHNICAL.md#8-real-world-fit)) |
| Physical tests | Not done. Any physical test would use a dummy or rolling target, the blade removed, and a person at an emergency stop |

## How this meets the judging criteria

| Criterion | Evidence |
|---|---|
| Safety effectiveness (35%) | Harm {{ Z("main","runs_at|pcbf") }} when a child runs at the mower and {{ Z("main","dart|pcbf") }} when one darts at it, in simulation, vs {{ P("main","runs_at|none") }} for running children without a filter. A fixed stop at 10 m or more matches this; the filter's advantage is fewer stops with a faster blade ([table](#supporting-evidence), [RESULTS 12](docs/RESULTS.md#12-fixed-distance-stops-at-8-9-10-and-12-m-and-the-frozen-sensor), [RESULTS 2](docs/RESULTS.md)) |
| Testing and robustness (25%) | {{ TESTS("passed") }} tests; {{ TESTS("fuzz_commands") }} fuzzed commands; one-factor sweeps, {{ "{:,}".format(S["combined"]["pcbf"]["harm"]["n"]) }} randomized combined trials, adversarial search; failures reported ([RESULTS 11](docs/RESULTS.md#11-bypass-attempts-and-failures-in-one-table)) |
| Real-world relevance (20%) | Recall-motivated silent sensor failure; blade spin-down; no-go zones; handoff to a person; notes on OpenMower and Husqvarna interfaces ([TECHNICAL 8](docs/TECHNICAL.md#8-real-world-fit)) |
| Reproducibility and reuse (15%) | One command on Python, Docker or Codespaces; lock file; CI on three operating systems; fixed seeds; row-by-row reproduction; replay of your own logs ([REPRODUCE](docs/REPRODUCE.md)) |
| Clarity of communication (5%) | This page, [demo page](https://alexkcoker.github.io/mower-child-safety-filter/), [RESULTS](docs/RESULTS.md), [LIMITATIONS](docs/LIMITATIONS.md), [SAFETY_CASE](docs/SAFETY_CASE.md) |

## Reuse

* **Another robot:** implement the small hardware interface (`command_drive`, `command_blade`, `command_stop`, `pose`, blade state) and feed sensor readings to `MowerGateway.on_readings`; the filter only needs the robot's stopping model (`FilterParams`). See [TECHNICAL section 4](docs/TECHNICAL.md) and [`rig.py`](mowersafe/rig.py) for a complete wiring example.
* **Your own logs:** write JSON Lines in the [log format](docs/LOG_FORMAT.md) and run `mowersafe replay your_log.jsonl` to see, decision by decision, what this gateway would have done.

## License and author

MIT License ([LICENSE](LICENSE)). Author: Alex Coker. Submission to the Drawerrr AI mobility safety challenge. Synthetic simulation data only; no real children, video or personal data.
