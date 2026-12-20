# Reproduce

Simulation only. No hardware, network access, accounts or credentials are needed.

## Setup

* Python 3.11 or newer. Results were produced with Python 3.13.12 on Linux x86_64, 16 cores.
* `pip install -r requirements.txt` installs numpy 2.4.6, matplotlib 3.10.8 and pytest 9.0.3, all pinned.
* `ffmpeg` is needed only for the demo video.

## Quick check (under 2 minutes on 16 cores)

```bash
python3 scripts/quickcheck.py
```

This runs every unit, property and gateway test, then every experiment suite at small *n* into `results_quick/`. Expected last line:

```
QUICK CHECK PASSED in ~70 s. Small-n tables: results_quick/tables/ ...
```

Small-*n* rates differ from the full results, and their confidence intervals are wide.

## Full regeneration

```bash
python3 scripts/run_all.py        # all suites -> results/raw/*.jsonl.gz, results/run_meta.json, results/pytest.xml
python3 scripts/report.py         # -> results/summary.json, results/tables/*.md, results/figures/*.png
python3 scripts/build_docs.py     # -> README.md and submission/*.md, filled from results/
python3 scripts/make_demo.py      # -> submission/demo/demo.mp4
```

Measured runtimes of the last full run (`results/run_meta.json`, 15 worker processes):

| Suite | Trials | Seconds |
|---|---|---|
| Main scenarios (4 scenarios × 10 controllers × 5,000) | 200,000 | {{ META("main_seconds") }} |
| Sensor range | 18,000 | {{ META("range_seconds") }} |
| Gateway cases | 135,000 | {{ META("day4_seconds") }} |
| Second sensor | 170,000 | {{ META("sensor2_seconds") }} |
| One factor at a time | ~{{ (len(S["ofat"]) * 500) // 1000 }},000 | {{ META("ofat_seconds") }} |
| Randomized combined (10,000 × 10 controllers) | 100,000 | {{ META("combined_seconds") }} |
| Adversarial search | ~20,000 | {{ META("adversarial_seconds") }} |

Classification re-runs of harm trials are included in these times. The demo takes about 2 minutes.

## Determinism

* Each trial is a pure function of `(TrialConfig, seed)`. Independent random streams (world, sensor A, sensor B, hardware, faults) are spawned from the seed with `numpy.random.SeedSequence`, so every controller sees the same child motion and the same sensor failures.
* `tests/test_gateway.py::test_replay_from_seed_gives_identical_log` checks that two runs of a seed produce byte-identical gateway logs and ground-truth files.
* Random signing keys (`secrets`) are never written to logs.

## Replaying a single run with full records

```python
from mowersafe.sim import TrialConfig, run_trial
r = run_trial(TrialConfig(scenario="dart", controller="pcbf"), seed=10000123,
              log_path="gateway_log.jsonl", gt_path="ground_truth.jsonl")
print(r.harm, r.stopped, r.stop_reason)
```

`gateway_log.jsonl` holds what the gateway saw and decided at each step. `ground_truth.jsonl` is written by the simulator only.

## Reusing the gateway

`MowerGateway` needs four things to drive another simulated robot:

* a hardware object that offers `pose`, `command_drive(cap, v, w)`, `command_blade(cap, on)`, `command_stop(cap)`, `blade_spinning()`, `moving()` and `relay_tripped`;
* a controller with `decide(mower_view, v_nom, w_nom, tracks, zones)`;
* an `Authorizer`;
* a `RecordLog`.

`mowersafe/rig.py` shows the full wiring in about 60 lines.
