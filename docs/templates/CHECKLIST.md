# Checklist

Status: ✅ done · ⚠️ done with a caveat · ❌ not done · 👤 left for you.

## Challenge page (re-read 2026-12-19)

| Requirement | Where | Status |
|---|---|---|
| Stop a buyable device before a movement is committed, and hand it to a person | Gateway checks each tick before commanding the actuators; handoff state machine (TECHNICAL §4-5) | ✅ simulation |
| README covering Project overview, Challenge approach, Supporting evidence, Limitations | `README.md` | ✅ |
| Overview, technical explanation, demonstration, tests and results, reproducibility, limitations (FAQ) | `submission/` | ✅ |
| Remove credentials, personal data, security-sensitive details | No credentials exist (keys are random per run); no personal data; repo identity is a placeholder | ✅ (re-check before publishing 👤) |
| Submit: name, email, optional affiliation, one link | `SUBMISSION_TEXT.md` | 👤 |
| Deadline Dec 25 2026 (time zone not stated) | | 👤 submit by Dec 24 |

## Task file

| Requirement | Where | Status |
|---|---|---|
| Read the prototypes and reproduce their tables | `mower_pcbf.py` and `day4_test1.py` were not on this machine | ❌ rebuilt from the spec; the earlier numbers are not reproduced and are not used anywhere in the submission |
| Reuse go2-cbf and explain | TECHNICAL §9 | ✅ |
| Modules: dynamics, child models, perception, filter, gateway, watchdog, handoff, baselines, experiments | `mowersafe/` | ✅ |
| One config with units and a source or "assumption" per parameter | `mowersafe/config.py`, `docs/SOURCES.md` | ✅ |
| Unit tests: barrier, blade timing, lock and release | `tests/test_barrier.py`, `tests/test_blade_and_handoff.py` | ✅ |
| Property test: H ≥ 0 means the backup never harms (randomized, adversarial, time step) | `tests/test_property.py` | ✅ tested, not proven |
| Real latency, miss streaks, false detections, FOV, child above limits, noise margin, more people, obstacles, map errors | `perception.py`, `sim.py`, sweeps | ✅ |
| Gateway: validation, expiry, human release, watchdog, limit locking | `gateway.py`, `commands.py`, `authorization.py`, `watchdog.py` | ✅ |
| Parameters from manuals or standards, cited, or labelled assumption | `docs/SOURCES.md` | ⚠️ only blade-stop reference (16 CFR 1205), mower size and slope found; the rest are assumptions |
| Fuzz ≥ 10,000 malformed commands, incl. a timeout while moving | `tests/test_gateway.py` (2 × 10,000) | ✅ |
| Break each permission rule, direct controller call, self-generated approval | `tests/test_gateway.py` | ✅ (Python cannot enforce memory isolation; documented) |
| Crash, freeze, logging failure, undelivered alert, no human response | `tests/test_gateway.py` | ✅ |
| Release with child present, child returns, repeated presses, power cycle | `tests/test_gateway.py` | ✅ |
| Authorization alone, CBF alone, both | `tests/test_gateway.py` | ✅ |
| Replay from seed gives identical log | `tests/test_gateway.py` | ✅ |
| One-factor sweep of every factor | RESULTS §4 | ✅ (n = 500 per value and controller) |
| Randomized combined test, ≥ 10,000 per controller | RESULTS §5 | ✅ {{ N("combined","pcbf") }} |
| Adversarial search for the mildest harmful conditions | RESULTS §6 | ✅ |
| ≥ 5,000 per main scenario | RESULTS §2 | ✅ {{ N("main","runs_at|pcbf") }} |
| Compare no filter, fixed 3/5/8 m, plain CBF, PCBF 1 and 2 sensors; ablations | RESULTS §2 | ✅ |
| Harm with Wilson CI, unneeded stops, min distance, detection to blade stopped, alert lead, area, compute time | RESULTS §2 | ✅ |
| Failure classes (a), (b), (c); investigate every (c) | RESULTS §2, §5, §7 | ✅ see §7 |
| Phase 4: noise margin; blind-spot blade-off; held-out seeds | Noise margin ✅ (ablation); held-out seeds ✅; exited-track removal ✅; blind-spot blade-off ❌ not done | ⚠️ |
| Phase 5: Husqvarna API and OpenMower, cited | TECHNICAL §8, `docs/SOURCES.md` | ⚠️ the official Husqvarna API docs could not be read; details come from integration docs, so verify them 👤 |
| OVERVIEW, TECHNICAL, RESULTS, REPRODUCE, LIMITATIONS, SAFETY_CASE | `submission/` | ✅ |
| Demo 60-90 s, captioned, side by side, live margin, handoff, voiceover script | `submission/demo/demo.mp4`, `VOICEOVER.md` | ✅ |
| SUBMISSION_TEXT, WALKTHROUGH_ANSWERS, CHECKLIST | `submission/` | ✅ |
| Root README, pinned dependencies, quick check (about 2.5 minutes), full regeneration | `README.md`, `requirements.txt`, `scripts/quickcheck.py`, `scripts/run_all.py` | ✅ |
| Commit after each phase | git log | ✅ |
| Never fabricate; report bad results; no "certified" or "proven safe" claims | All numbers templated from `results/` | ✅ |

## Unneeded-stop task (2026-12-20)

| Requirement | Where | Status |
|---|---|---|
| Define danger: reachable within the speed and acceleration limits together, any path, before blade and wheels stop | `mowersafe/danger.py`; RESULTS §9 | ✅ |
| Find why a child passing 9 m away triggers a stop; log the term behind each stop | Stop attribution in `filter.py`; RESULTS §9.1 | ✅ decay condition and an exit-rule bug, not coasting as first assumed |
| Compare with `mower_pcbf.py` (20.2%) | Not on this machine | ❌ could not be re-run; stated in RESULTS §9 |
| Reach uses both limits together | `mowersafe/reach.py`; soundness tests | ✅ |
| Smooth velocity; no growing threat after a child is seen leaving; missing or stale data still stops | 0.45 s window; exit rule fixed (360° sensors only); stale-data tests | ✅ smoothing helps little (TECHNICAL §3) |
| Steer away or slow before stopping | 35-candidate set, unchanged | ⚠️ already in the filter; with the blade on it rarely avoids a stop (RESULTS §9.7) |
| Blade stop 0.5 / 1.0 / 1.5 s and stopping distance | RESULTS §9.3-9.5 | ✅ |
| Passing at 3-12 m at several speeds, needed/unneeded labels, pass-then-turn children | RESULTS §9.4-9.5 | ✅ |
| Near-zero unneeded stops with no more harm in run-at and sudden-turn tests | RESULTS §9.4-9.6 | ⚠️ met only with a 0.5 s blade; no extra harm in run-at, dart or pass-then-turn tests, but slightly more in the randomized test with broken assumptions; trade-off in §9.6-9.7; no safety limit loosened |
| Tune on development seeds, report on held-out | seeds < 1,000,000 for tuning | ✅ |

## Left for you 👤

1. **Choose a license.** None is included. Open-sourcing is optional on the challenge page.
2. **Decide where the link points:** a repository or a project page. Before publishing, check for anything private. The git author is a placeholder (`Alex Coker`); change it if you want your name on the commits.
3. **Verify the Husqvarna API details** on the official developer portal (it needs a JavaScript browser).
4. **If you find the original prototypes,** put them in the folder; we can compare their numbers against the rebuilt model.
5. **Optional:** record the voiceover (`submission/demo/VOICEOVER.md`).
6. **Re-read the Submit page and submit** before Dec 25 (no time zone stated).
