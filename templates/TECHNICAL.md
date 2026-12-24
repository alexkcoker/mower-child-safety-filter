# Technical description

Everything here is a simulation. Nothing in this project has been tested on a real mower, and nothing here is certified, proven safe or ready for real use.

## 1. Problem and hazard

A robotic mower keeps cutting while a child runs into the lawn. A child can outrun a mower. The question is therefore not "can the mower escape?" but "can the mower be harmless before the child can reach it?"

**Harm event (simulation metric):** a person within 0.6 m of the mower body (a 0.36 m bounding circle from the Husqvarna Automower 450X footprint) while the blade is spinning or the mower is moving. A stopped mower whose blade has spun down is not hazardous in this model.

**Backup maneuver:** cut the blade and brake in a straight line. The mower stays hazardous until it has stopped *and* the blade has spun down.

## 2. Model

| Part | Model (module) |
|---|---|
| Mower | Unicycle with acceleration limit 0.5 m/s², braking 1.0 m/s² (assumption), traction limit on slopes and wet grass, optional wheel slip, actuation delay and clock jitter (`dynamics.py`) |
| Blade | Hazardous until `t_blade_stop` after cut-off (1.5 s assumed; swept 0.5-5 s; 16 CFR 1205.5 requires 3.0 s for walk-behind mowers). Cut-off can be delayed or fail (`dynamics.py`) |
| People | Points with speed and acceleration caps. Ten child behaviours (straight at the mower, crossing, dart, zigzag, stop-and-go, falls, stands still, crawls, chases, passes) plus walking adults (`children.py`) |
| Perception | Readings are queued and delivered after the sensor's latency. Range, field of view, occlusion by bushes, corners and adults, tall grass hiding low targets from camera-type sensors, position noise, independent misses, miss streaks (Gilbert-Elliott), dropouts, false detections, total failure, and "stuck but reports healthy" (`perception.py`) |
| Tracker | Nearest-neighbour association. Velocity from a least-squares fit over a 0.3 s window, with its standard error. Lost tracks coast for 4 s with a growing age (`perception.py`) |

The filter never sees the ground truth. Truth is written by the simulator to a separate file (`run_trial(..., gt_path=...)`).

## 3. Predictive barrier

For each tracked person *j* with position *p*, velocity estimate *v* (if available) and reading age *a* (time since delivery plus the assumed sensor latency):

```
H(x) = min_j  min_{tau in [0, T_haz]}  d_j(m(tau), tau + a)  - R_safe - k*sigma - L*dtau/2

d_j(q, s) = max( |q - (p + v s)| - a_max s²/2 - e_v s ,   |q - p| - v_max s )
```

* `m(tau)`: mower position on the backup: the current command continues for one actuation tick `t_act`, then the mower brakes in a straight line.
* `T_haz`: time until the mower is harmless on the backup: `max(t_act + v/a_brake, t_act + blade spin-down remaining)`.
* The two terms are exact lower bounds on the distance from `q` to the set of positions a person can reach in time `s`, given |acceleration| ≤ `a_max` and |speed| ≤ `v_max`. Their maximum is still a lower bound.
* `e_v = k*sigma_v + a_max * window/2` covers velocity-estimate noise and the lag of the least-squares fit. Without a valid velocity only the `v_max` term is used.
* `k*sigma` (k = 3) is the explicit margin for position noise.
* `L*dtau/2` is a sampling margin. The minimum over `tau` is taken on 48 samples, and `L` bounds how fast the sampled function can change between samples. This removes time-step errors in the minimum. `tests/test_property.py::test_sampling_margin_is_needed` checks it with only 3 samples.

**Filter:** 35 candidate commands (5 speeds × 7 turn rates around nominal). Choose the one closest to nominal with

```
H(x_next) >= (1 - gamma) H(x)    and    H(x_next) >= 0      (gamma = 0.3)
```

where `H(x_next)` is evaluated with each reading one tick older. A candidate whose backup would enter a mapped no-go zone (plus a 0.5 m map-error buffer) is also excluded. If no candidate qualifies: **blade off, brake, lock**. Only a person can release it.

**Soundness property (tested, not proven):** if H ≥ 0, perception is accurate and people respect the bounds, then starting the backup never produces harm. `tests/test_property.py` checks this against randomized person motion, four adversaries (fixed-direction worst case over 24 directions, pursuit, intercept of the stopping point, random bang-bang) and a 2 ms simulation step. It also checks that the barrier is not vacuous: states with clearly negative H do admit a harmful adversary.

**Why it can only stop, not escape:** in most states the blade spin-down dominates `T_haz`. Slowing or turning rarely buys enough margin. In the main scenarios the filter modified the command on {{ f"{S['pcbf_modified_steps']['modified']:,}" }} of {{ f"{S['pcbf_modified_steps']['steps']:,}" }} simulated steps (in {{ f"{S['pcbf_modified_steps']['trials_with_any']:,}" }} of {{ f"{S['pcbf_modified_steps']['trials']:,}" }} trials); otherwise it passed the nominal command or stopped. `tests/test_barrier.py` checks that modification does happen and stays safe.

### New variant: predictive CBF with tight reach (`pcbf_tight`)

Built to cut unneeded stops without loosening any safety limit: `v_max`, `a_max`, `R_safe`, blade and brake times, noise margin k and latency stay the same (results: RESULTS §9). Four changes:

1. **Both limits together** (`mowersafe/reach.py`). The reachable set with |v| ≤ `v_max` and |a| ≤ `a_max` is convex, so for any unit vector *n*, `dist(q, R(s)) ≥ n·(q − p) − h_n(s)`. Here `h_n(s)` integrates the largest `n·v(t)` reachable at time *t*. That velocity lies in the disk of radius `e_v + a_max·t` around the estimate, intersected with the speed disk |v| ≤ `v_max`, and the maximum has a closed form. The filter takes the maximum over 48 directions and also keeps the old two-ball bound. Both are lower bounds, so their maximum is one too. A child running sideways now has to turn first, and while turning cannot exceed `v_max`. The time integral uses an upper Riemann sum on a 5 ms grid. The sampling margin uses `L = v_mower + v_max`, the rate at which the true distance to the reachable set can change.
2. **Decay reference.** The original condition `H(x_next) ≥ (1 − γ) H(x)` compares `H(x_next)`, computed with every reading one tick older, against `H(x)` computed without that ageing. The comparison loses `v_max·dt` every tick even when nothing moves. So any person with `0 < H < v_max·dt/γ` (4.5 m/s × 0.05 s / 0.3 = 0.75 m) forced a stop. The new variant compares against `H(x)` with the same one-tick ageing. Safety still rests on `H(x_next) ≥ 0`, which is unchanged.
3. **Exit rule fixed, restricted and switched on.** A lost track is dropped only when all of these hold:
   * every sensor covers 360°;
   * the person was last seen within 1 m of the far range edge, moving outward faster than 0.2 m/s;
   * nothing has been delivered for that track for 0.15 s;
   * the sensors have stayed healthy.

   Tracks lost anywhere else keep coasting. This fixes two faults found in the Phase 4 version. It measured "time unseen" from the reading timestamp, which is already `latency_assumed` old, so it dropped tracks that were still being detected. It also treated the side edges of a narrow field of view as exits: in the held-out 180° dart case that dropped children who were still near the mower and added harm (RESULTS §8). The 0.2 m/s threshold was chosen on development seeds; the old 0.5 m/s kept the tracks of slow children who were leaving range.
4. **Velocity window 0.45 s** instead of 0.30 s. A longer least-squares window has less noise (`k·sigma_v`) but more guaranteed lag error (`a_max·window/2`). The lag term is needed because a child may change acceleration within the window. The sum is smallest near 0.45 s (`results/velocity_window.json`):

{{ TABLE("velocity_window") }}

   Smoothing therefore cannot push the guaranteed velocity error much below {{ F(S["velocity_window"]["0.45"]["e_v"]) }} m/s at 5 cm position noise and 20 Hz. A Kalman-style estimate would report a smaller error, but that error does not hold when the child changes direction, which is exactly the case the filter exists for. A lower-noise or faster sensor reduces both terms.

The same soundness property is tested for the combined bound (`tests/test_unneeded_stops.py`). The bound is also checked never to exceed the closest approach of explicit trajectories that obey both limits.

**Stop attribution.** For every filter stop, the gateway re-runs the decision with one conservative term removed at a time: the decay condition, the noise margins, the latency, or the coasting age beyond the latency. It records which removals alone would have let the mower continue, and whether the speed limit or the acceleration limit bounded the reach. This is diagnostic only and is computed after the stop has executed.

**Stop labels (analysis only).** `mowersafe/danger.py` decides from true positions and velocities whether a person is in danger. A person is in danger if they could come within `R_safe` of the mower before it is harmless, under both limits along any path. It brackets the reachable set between the support-function bound and explicit trajectories; the gap is a few centimetres. A stop is **needed now** if someone is in danger at the stop (allowing one control tick). Otherwise the runner re-runs the same seed with that stop skipped and mowing continued. If someone then comes into danger the stop is **needed later**; if nobody ever does, it is **unneeded**. The re-run is checked to reproduce the trial exactly up to the stop.

### Baselines and ablations

* **No filter:** the nominal command always passes; no sensor checks.
* **Fixed stop at 3 / 5 / 8 m:** backup as soon as any tracked person is within *d*.
* **Plain CBF:** the ordinary discrete CBF on distance, `h = |p_mower - p_person| - R_safe`. It uses the same candidate set and the same decay condition, but ignores stopping distance and blade spin-down.
* **Predictive CBF with two sensors:** adds a different-type, radar-like sensor: 360°, 6 m range, 0.15 m noise, 0.10 s latency. It sees through tall grass and fails independently.
* **Ablations:** no noise margin; no latency compensation (readings treated as fresh at delivery); no acceleration bound (constant-velocity person).

## 4. MowerGateway: the single path to the mower

```
planner / app / agent ──► MowerGateway ──► simulated mower (actuators need a capability object)
                              │
          normal command:     validate → authorize → sensor health + predictive CBF + no-go → log → execute
          stop command:       execute → log (deferred, retried, persisted across power cycles)
          every tick:         re-check the active command against fresh perception; heartbeat to watchdog
```

* **Private controller:** `SimMowerHardware` refuses every actuator call that lacks the gateway's (or the watchdog relay's) capability object. The capabilities are issued once. The gateway exposes no actuator method. Python cannot enforce memory isolation, so on a real mower this boundary must be a separate microcontroller or interlock (section 8).
* **Separate modules:** `commands.py` (validation), `authorization.py` (who may command), `filter.py` (whether the motion is safe now), `handoff.py`, `watchdog.py`, `records.py`.

### Command validation (`commands.py`)

Every command has `id`, `type`, `source`, `seq`, `ts` and `expires` (lifetime at most 0.5 s). Validation rejects any of the following, each with its own reason code:

* missing fields, non-numeric values, NaN, infinite or negative values;
* values over the limit (`v` ≤ 1.0 m/s, `|w|` ≤ 1.5 rad/s, `seq` ≤ 2^53);
* unknown types;
* expired, future-dated, duplicate or out-of-order commands.

It never corrects a value. A command that is valid but not authorized does not consume its sequence number.

**Any recognizable stop** (`stop`, `brake`, `blade_off`, `lock`, `estop`, in any case and with surrounding whitespace, as a bare string or in the `type`/`cmd`/`command` field) stops the mower. Its other fields can be invalid.

If valid motion commands stop arriving: brake while holding, then after 0.3 s, stop, cut the blade and lock (`STOP_COMMAND_TIMEOUT`).

### Permissions (`authorization.py`)

| Action | Rule | Enforced by |
|---|---|---|
| Blade off, brake, lock | Always allowed, never authorized or filtered | `submit()` stop path |
| Drive, mow | Registered source with a valid HMAC signature, then the safety checks every tick | `Authorizer`, `PredictiveCBF` |
| Release / unlock / restart blade | Signed source **and** a confirmation from the mower's physical console. The confirmation is single-use, expires, and its key never leaves the console | `HumanConsole`, `HumanVerifier` |
| Disable filter, change limits, unlock itself, connect to a real mower | Never (`DENY_FORBIDDEN`) | `Authorizer` |

The filter limits are a frozen dataclass behind a read-only property. A hash check each tick detects bypasses: changing them while running stops the mower with `STOP_CHECK_FAILED`.

### Denial outcomes

| Situation | Outcome | Reason code |
|---|---|---|
| Approval missing | Deny, log, stay locked, say which approval is needed | `DENY_APPROVAL_REQUIRED`, `DENY_LOCKED_APPROVAL_REQUIRED` |
| Unsafe but a safe option exists | Execute the closest safe command, log the change | `MODIFIED_CLOSEST_SAFE` |
| No safe option | Stop, lock, log, alert | `STOP_NO_SAFE_OPTION`, `STOP_NOGO_ZONE` |
| Sensor data missing or stale (> 0.3 s), internal check failure, log write failure | Stop, lock, log, alert | `STOP_SENSOR_MISSING_OR_STALE`, `STOP_CHECK_FAILED`, `STOP_LOG_FAILURE` |
| Malformed or unauthorized command | Reject, log | `REJECT_*`, `DENY_*` |

"Sensor working, no person detected" allows mowing. "Sensor data missing or stale" does not. Repeat alerts for the same reason are rate-limited (one per 10 s). Undelivered alerts are retried.

## 5. Human handoff (`handoff.py`)

`MOWING → STOPPING → LOCKED → AWAITING_PERSON → MOWING`, with a short `RELEASING` countdown inside the last step.

* The alert states why the mower stopped and exactly what is needed to release it.
* Release requires **all** of: mower stopped, blade stopped, sensors healthy, no person detected for 10 s, and a fresh physical-console confirmation.
* An accepted release starts a 3 s countdown. A person detected during it aborts the release (`RELEASE_ABORTED_PERSON_RETURNED`).
* There is no automatic or timeout restart (tested for 10 simulated minutes). A power cycle boots locked, with the reason and pending stop records kept in simulated non-volatile memory.
* The alert is for information only. We make no claim that a person could intervene within a second or two; the automatic stop provides the protection.

## 6. Watchdog (`watchdog.py`)

The watchdog is separate from the gateway and holds the relay capability, an independent actuator path. If the gateway's heartbeat is more than 0.2 s late (gateway crash or freeze), it cuts the blade and brakes, and stays latched until a verified human release. On a real mower this must be **independent hardware**: a separate microcontroller or a hardware timer that drives a relay in the blade and wheel power path, with a physical stop button wired into the same relay. A software watchdog in the gateway's own process would die with it. OpenMower already follows this pattern: its emergency logic runs on a separate STM32 with a 1 s heartbeat timeout.

**Physical stop button (real hardware, described, not built).** A latching mushroom-head button wired in series with the same relay coil, so pressing it cuts blade and drive power with no software in the path. Resetting it does not restart anything: the gateway still boots or stays locked until a person releases it at the console. In the simulation the button is the relay trip (`relay_trip`), shown in the "reliable stop" demo clip.

## 6a. Sensor health (`gateway.py`)

The filter only runs on fresh data. Before every decision the gateway checks each sensor:

* **Missing or stale:** no frame delivered for more than {{ S["params"]["stale_after"] }} s, so stop and lock (`STOP_SENSOR_MISSING_OR_STALE`).
* **Frozen:** the device's frame stamp has not advanced, or the same non-empty detections have been repeated, for more than {{ S["params"]["stale_after"] }} s. This counts as stale. A frozen driver that keeps re-sending its last frame would otherwise look healthy. Empty frames ("nobody seen") may repeat; only the stamp check applies to them. Tests: `tests/test_frozen_sensor.py`. Held-out results: RESULTS section 12.
* **Noisy or missing detections:** handled inside the filter by the noise margin and by tracks that coast, with growing uncertainty, when a person is not seen. Results: RESULTS sections 3-4.
* **Reports healthy but sees nothing:** software cannot detect this with one sensor. A second sensor of a different type (radar) covers part of it (RESULTS section 3). Failures that blind both sensors remain.

## 6b. Blade pause mode (variant: `pcbf_soft`, `pcbf_tight_soft`)

`MowerGateway(soft_cut=True)`. When no blade-on command is safe, the gateway cuts the blade and brakes instead of stopping and locking. While paused it:

1. brakes until the blade-stopped signal confirms the blade has stopped (it never relies on the assumed spin-down time);
2. then drives only where the move would be safe even with the blade spinning (the decision uses the blade-on stopping horizon);
3. restarts the blade automatically after the filter has allowed blade-on commands continuously for {{ S["params"]["restart_hold_s"] }} s.

It locks (`STOP_PERSON_CLOSE`) when a tracked person is within {{ S["params"]["lock_dist"] }} m of the mower body. Every fault that locks in the default mode still locks. The default mode has no automatic restart. This mode has one, so it is a separate variant. Results: RESULTS section 10.

**Open defect (simulation).** <!--IF soft-->In the randomized test this mode has {{ S["soft"]["c_investigation"]["persist_classes"].get("c_filter", 0) }} filter errors that remain with every assumption restored; stop and lock has none on the same trials. The cause is steps 2 and 3: after a pause the mower drives again, and may restart its blade, on the tracker's estimate of where people are. A child who falls, crawls or stops can be lost or underestimated (RESULTS 10.4). A locked mower waits for a person instead.<!--ELSE-->Held-out results are not in this package.<!--END-->

## 6c. Replay (`replay.py`)

`RecordingGateway` wraps a gateway and writes every input (readings, commands, human confirmations, the mower state) and every tick's decision as JSON Lines. `mowersafe replay <log>` rebuilds a gateway from the log header, feeds the inputs in order to a stand-in hardware object that reports the recorded mower state, and checks each decision and actuator command against the record. Format: [LOG_FORMAT.md](LOG_FORMAT.md).

## 7. Records (`records.py`)

Every tick the gateway logs: run seed, time, tracked person estimates (position, age), per-sensor status and reading age, mower pose and speed, blade state, handoff state, requested command, H, allowed command and reason code. Command decisions and stop events are logged as events. Ground truth (true positions, behaviours, harm) goes to a separate file written by the simulator. The gateway never holds a reference to it, and a test checks that truth fields never appear in the gateway log. Replaying a seed reproduces the gateway log and the ground-truth file byte for byte (`tests/test_gateway.py::test_replay_from_seed_gives_identical_log`). All data is synthetic.

## 8. Real-world fit

### Husqvarna Automower Connect API

The official API reference (developer.husqvarnagroup.cloud) is rendered with JavaScript, and our tools could not read it. The points below come from integration documentation that uses the API (Home Assistant, openHAB) and must be checked against the official portal:

* **Read:** mower state and activity, battery, errors, position (device tracker), settings such as cutting height, work areas and stay-out zones.
* **Control:** start or park for a duration (schedule override), pause, park until next schedule, park until further notice, resume schedule, cutting height, work-area and stay-out-zone switches.
* **Path:** Husqvarna's cloud. Home Assistant classifies it as "Cloud Push". No direct blade or wheel-velocity control is offered, and no command latency is stated in the documents we read.

**Where the gateway would connect:** only in front of these cloud commands. It could decide when to *send* "pause" or "park", but it cannot sit between the mower's planner and its motors, cannot cut the blade directly, and its stop depends on a cloud round trip of unknown delay. That is not adequate for the hazard in this project. **The gateway, the predictive CBF and the watchdog would have to be built in by the manufacturer**, in the mower firmware, with the watchdog and stop button in hardware.

### OpenMower (open source)

* Low-level firmware on an STM32H723 ("xCore") board; ROS Noetic stack on a Raspberry Pi CM4.
* The firmware's `EmergencyService` monitors stop, lift and collision inputs plus a 1 s high-level heartbeat timeout. On an emergency the blade duty is forced to 0 (`mower_service.cpp`) and both wheel ESC duties are set to 0 (`diff_drive_service.cpp`).
* No command latency is stated in what we read.

**Where the gateway would connect:**

* the gateway logic (validation, authorization, CBF, handoff) in the ROS stack, between the mowing logic and the comms node that talks to the MCU;
* the watchdog and stop path in the MCU's EmergencyService, which already has a heartbeat timeout and latched emergency reasons.

An integrator can build this without the manufacturer. Raising a stop is safe from the Pi side; releasing one must stay with the MCU and the physical button.

### Physical testing (not done)

Any future physical test must use a dummy or rolling target with the blade removed and a person at an emergency stop. We do not propose testing with children or a live blade.

## 9. Relation to earlier work (go2-cbf)

This project builds on the author's earlier `go2_cbf` work, a control barrier function safety filter that wraps an RL locomotion policy on a simulated Unitree Go2. We reused three ideas:

* the closed-form "closest safe command" structure (minimum change to the nominal command subject to a barrier condition);
* the decision to filter the *command* given to an existing controller rather than replace it;
* side-by-side "filter off / filter on" videos.

The new parts are:

* the **predictive** barrier over a backup maneuver with a reachable set for a fast, unpredictable person;
* a stop-only fallback with blade spin-down;
* the gateway, authorization, handoff, watchdog and records;
* the failure-injection test matrix.
