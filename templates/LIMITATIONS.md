# Limitations

This project is a simulation study. It is not certified, not proven safe and not ready for use on a real mower.

## What is built (code that runs)

* The simulator: mower dynamics, blade spin-down, child and adult motion, sensors with delayed delivery and failure injection, and a tracker.
* The predictive CBF filter, its tight-reach and blade pause variants, and the baselines: no filter, fixed stops at 3, 5 and 8 m<!--IF extra--> (and 9, 10 and 12 m)<!--END-->, and a plain distance CBF.
* `MowerGateway`, which does validation, authorization, the safety check, logging and execution, plus the stop path, handoff state machine, watchdog, alerts and records.
* Sensor health checks (missing, stale, frozen), a log recorder and `mowersafe replay`.
* A test suite and an experiment harness that regenerates every number.

## What is tested only in simulation

Every result. The tests cover the gateway attacks and faults, the soundness property of the barrier, and {{ N("combined", "pcbf") }} randomized combined trials per controller. No physical mower, sensor, blade or person was involved. The simulated sensors are idealized:

* detection probability does not depend on distance, posture, light or weather, except for the injected failures;
* positions are 2-D points;
* the ground is flat apart from a slope factor that only changes braking;
* localization of the mower itself is perfect.

## What is theoretical

* **Soundness of the barrier.** If H ≥ 0, perception is accurate and people stay within the assumed limits, the backup maneuver never harms. This is argued in TECHNICAL.md and checked numerically against adversaries in `tests/test_property.py`. It is **not** a formal proof. It depends on the exactness of the mower model inside the filter. Any model mismatch (braking, blade time, actuation delay, slope) breaks it, as the sweeps show.
* **Real-world fit.** The Husqvarna and OpenMower integration points are based on documentation, not on running code against either system. The Husqvarna API details come from integration documentation, because the official portal could not be read by our tools. Verify them before relying on them.

## Parameters that are assumptions

Most physical parameters have no published source we could read: child speed and acceleration limits, braking deceleration, robotic-mower blade spin-down time, sensor latency, noise and failure rates. They are marked "assumption" in `mowersafe/config.py` and in [SOURCES.md](SOURCES.md). Each was swept well past its assumed value.

## Known failures (kept on purpose)

* **Sensor reports healthy but never detects the child** (the failure mode of the 2024 Honda Miimo recall): harm with one sensor {{ R("day4", "Child never detected, sensor reports healthy|pcbf", "hit") }}. A second, different sensor reduces this to {{ R("day4", "Child never detected, sensor reports healthy|pcbf2", "hit") }}. It cannot fix failures that blind both sensors at once.
* **A child who first becomes visible 3-6 m away** cannot be protected by any controller in this model, because the blade spins for 1.5 s after cut-off. Predictive CBF harm: {{ R("main", "appears|pcbf") }}. Of these harm trials, {{ C("main_classes", "appears|pcbf", "a_unavoidable") }} of {{ CT("main_classes", "appears|pcbf") }} were physically unavoidable even with an instant stop at first visibility.
* **Unneeded stops when a child passes nearby:** the original filter stopped for {{ R("main", "passes|pcbf", "unneeded") }} of children passing 2.5-8 m from the mower's path. The earlier explanation (track coasting) was wrong. Stop attribution (RESULTS §9) traced it to a flaw in the decay condition, plus a bug in the Phase 4 exit rule. The tighter variant fixes both. With the default 1.5 s blade it still stops for {{ P("nuis","grid|passes|pcbf_tight|1.5|5","unneeded") }} of children passing 5 m away, {{ P("nuis","grid|passes|pcbf_tight|1.5|6","unneeded") }} at 6 m and {{ P("nuis","grid|passes|pcbf_tight|1.5|7","unneeded") }} at 7 m, none of whom were ever in danger. That gap is set by the 0.15 s latency and the velocity error the filter has to guarantee. Only a faster blade brake or a better sensor closes it (RESULTS §9.7). An owner faced with many stops may switch the system off, which is itself a safety risk.
* **The new filter has not been through every suite:** the one-factor sweeps, the second-sensor suite and the adversarial search were run only with the original filter. Its stop labels use a hindsight re-run and a ground-truth danger test that exist only in simulation.
* **Fewer unneeded stops cost margin against wrong assumptions:** the new filter stops closer to the moment a child comes into danger (RESULTS §9.5). No harm occurred in the run-at, dart or pass-then-turn tests. But in the randomized test, where assumptions are broken on purpose, it harmed in {{ S["tight"]["combined_paired"]["newly_harmed"] }} trials where the original filter did not, and the reverse happened in {{ S["tight"]["combined_paired"]["newly_safe"] }} (combined harm {{ P("tight","combined|pcbf_tight") }} against {{ P("tight","combined|pcbf") }}). Every one of those trials broke at least one assumption (RESULTS §9.6). Whether to accept that trade is a design decision; it depends on how well the assumed values can be measured.
* **Blade pause mode adds an automatic blade restart.** It is a variant, not the headline. <!--IF soft-->**It has an open defect:** in the randomized test, {{ S["soft"]["c_investigation"]["persist_classes"].get("c_filter", 0) }} harms remain filter errors with every assumption restored, where stop and lock has none (RESULTS 10.4). Do not use it as it stands.<!--ELSE-->Its held-out results are not in this package; only unit tests cover it.<!--END--> It relies on a blade-stopped signal (for example an RPM sensor) and a person-distance estimate for its {{ S["params"]["lock_dist"] }} m lock. Both would be single points of failure on a real mower unless built redundantly.
* **Frozen-sensor detection needs a frame stamp or noisy detections.** A device that repeats empty frames with a fresh timestamp looks healthy; that case is the "reports healthy but sees nothing" failure above.
* **Replay checks decisions, not physics.** `mowersafe replay` uses the mower state recorded in the log. It tells you what this gateway would have decided on your inputs, not what your mower would then have done.
* **Violated assumptions break the guarantee:** a child faster than 4.5 m/s, a blade slower than assumed, a failed blade cut-off, a wet slope where the mower slides, clock jitter beyond one tick, an unmapped no-go zone. See the one-factor sweeps in RESULTS.md.

## What was not covered

* More than one mower; children interacting with each other; pets; deliberate adversarial humans.
* 3-D effects: uneven ground, a child falling onto the mower, the mower tipping, the blade reached from below or the side.
* Detection of children specifically (vs any person); size, posture or clothing effects on a real detector.
* Real sensor hardware, real latency distributions, rain, darkness, sun glare, dirt on lenses.
* Communication with a real app or cloud: real network delays, outages, authentication failures.
* Hardware faults other than those injected: motor driver failure, battery brown-out, stuck relay.
* Cybersecurity beyond command validation, signatures and the permission table: no firmware, supply-chain or physical tampering analysis.
* Human factors of the handoff: whether people read the alert, or press release without checking.
* Long-term behaviour: wear, calibration drift, software updates.
* Any certification process (IEC/UL 60335-2-107, ISO 13849, IEC 61508). We did not read these standards' requirement texts.

A zero harm count in *n* trials is not zero risk. Every rate in this package has a 95% Wilson confidence interval. For example, 0 harms in {{ N("main", "runs_at|pcbf") }} trials still allows a true rate of up to {{ UB("main", "runs_at|pcbf", "harm", 2) }} in that simulated scenario.
