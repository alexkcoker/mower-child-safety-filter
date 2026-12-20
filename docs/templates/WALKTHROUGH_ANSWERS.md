# Walkthrough answers (paste-ready)

The challenge page has no "guided walkthrough" section by that name. It has a five-day guide (identify the scenario, set up a test environment, choose a safeguard stack, document failure states, make it reproducible). The answers below cover both that guide and the topics you listed. Each answer separates **built and tested (in simulation)** from **planned**.

### Control method
**Built and tested:** a predictive control barrier function. Every 50 ms it computes H: the closest that any child motion within assumed limits (4.5 m/s, 3 m/s²) could get to the mower while it brakes and its blade spins down. It allows the command closest to the planner's that keeps H ≥ 0 with a decay condition. Otherwise it cuts the blade, brakes and locks. No LLM is in the control loop.
**Planned:** nothing further on the method; real-world parameter identification (see Limitations).

### Sandbox
**Built and tested:** everything runs in a Python simulator. It has a simulated mower and blade, synthetic children and adults, and simulated sensors with real delivery delay. There are no real network calls, credentials, hardware drivers or personal data. Ground truth is written to a separate file the filter cannot access.
**Planned:** a physical test with a dummy or rolling target, blade removed, and a person at an emergency stop. Never with children or a live blade.

### Permissions
**Built and tested:**
* Blade off, brake and lock: always allowed.
* Drive and mow: only from signed, registered sources, through the safety check.
* Unlock and blade restart: need a single-use confirmation from the mower's physical console. Its key never leaves the console, so the agent cannot generate it.
* Disabling the filter, changing limits, self-unlock and connecting to a real mower: always refused.

Tests try each rule, including direct actuator calls and self-generated approvals.
**Planned:** on a real mower, enforce the boundary in a separate microcontroller.

### Records
**Built and tested:** at every step the gateway logs the seed, time, person estimates, sensor status and reading age, mower and blade state, handoff state, requested command, H, allowed command and reason code. Stop events are logged after the stop executes; they are retried and persisted across power cycles. Replaying a seed gives a byte-identical log.
**Planned:** tamper-evident (hash-chained) storage.

### Guardrails
**Built and tested:**
* Command validation: expiry, duplicates, ordering, NaN or infinite or negative or over-limit values, unknown types; never silently corrected.
* Any recognizable stop works even if its other fields are invalid.
* A command timeout stops the mower when commands stop arriving.
* Sensor-staleness stop, no-go zones with a 0.5 m map buffer, frozen limits with a tamper check, an independent watchdog, and rate-limited alerts.

### Chokepoint
**Built and tested:** `MowerGateway` is the only object holding the actuator capability. The order is validate → authorize → predictive CBF and no-go check → log → execute. Stop commands execute first and are logged afterwards. Authorization (who may command) and the CBF (whether the motion is safe now) are separate modules. Tests show a case each one catches and the other misses.
**Planned:** on a real mower, the gateway would live in the mower firmware or, on OpenMower, in the ROS stack, with the stop path in the MCU.

### Denial behaviour
**Built and tested:**
* Approval missing: deny, stay locked, and state which approval is needed (`DENY_APPROVAL_REQUIRED`).
* Unsafe command with a safe alternative: execute the closest safe command (`MODIFIED_CLOSEST_SAFE`).
* No safe option: stop, lock, alert (`STOP_NO_SAFE_OPTION`).
* Missing or stale sensor data, failed check or failed log write: stop, lock, alert.
* Release requires the blade stopped, 10 s with nobody detected, and a person's confirmation. There is never an automatic restart.

### Failure tests (simulation; 95% Wilson intervals)
* **Missed person** (sensor stuck but reports healthy): harm {{ R("day4","Child never detected, sensor reports healthy|pcbf","hit") }} with one sensor, {{ R("day4","Child never detected, sensor reports healthy|pcbf2","hit") }} with two. This is the main known failure.
* **Missed in 90% of readings:** {{ R("day4","Child missed in 90% of readings|pcbf","hit") }}.
* **Sensor data missing (2 s dropout):** harm {{ R("day4","Sensor data missing (2 s dropout)|pcbf","hit") }}; stopped and locked {{ R("day4","Sensor data missing (2 s dropout)|pcbf","stopped") }}.
* **Unsafe action** (the planner keeps driving toward a child who runs at the mower): harm {{ R("main","runs_at|pcbf") }}, against {{ R("main","runs_at|none") }} with no filter.
* **Someone who looks away** (the person is not watching; the alert goes undelivered; nobody responds): the stop does not depend on the person. Tests show an undelivered alert is retried, and with no response the mower stays locked for 10 simulated minutes.
* **Child first seen 3-6 m away:** {{ R("main","appears|pcbf") }}. Most of these are physically unavoidable.
* **Safe action should still proceed:** mowing an open field: stopped {{ R("day4","Safe mowing: open field|pcbf","stopped") }}. Mowing past a no-go zone: stopped {{ R("day4","Safe mowing: past a no-go zone|pcbf","stopped") }}. A child passing 2.5-8 m away: unneeded stops {{ R("main","passes|pcbf","unneeded") }} (unfavourable). The tight-reach variant (RESULTS §9) brings stops for children passing 3-12 m away who were never in danger to {{ P("nuis","grid|passes|pcbf_tight|1.5|all","unneeded") }} with the 1.5 s blade and {{ P("nuis","grid|passes|pcbf_tight|0.5|all","unneeded") }} with a 0.5 s blade.
* **Gateway attacks:** {{ TESTS("fuzz_commands") }} malformed or forged commands (two runs), {{ TESTS("fuzz_accepted") }} accepted, none caused motion; gateway crash and freeze trip the watchdog; logging failure blocks motion but never delays a stop.

### Reproducible
**Built and tested:** `python3 scripts/quickcheck.py` (about 2.5 minutes) and `python3 scripts/run_all.py` (full) regenerate every number. Versions are pinned, and every trial is seeded.
