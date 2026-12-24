# Reproduce

Simulation only. No hardware, network access, accounts or credentials are needed (installing the pinned packages needs internet once).

## Install (Python 3.11, 3.12, 3.13 or 3.14; Windows, macOS or Linux)

```bash
git clone https://github.com/alexkcoker/mower-child-safety-filter
cd mower-child-safety-filter
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install --require-hashes -r requirements.lock
pip install --no-deps -e .
```

`requirements.lock` pins every package with hashes for Linux, macOS and Windows (numpy 2.4.6, matplotlib 3.10.8, imageio-ffmpeg 0.8.2 for video encoding without a system ffmpeg, pytest 9.0.3). Python 3.11, 3.12, 3.13 and 3.14 are all supported and tested in CI; 3.12 is the main CI version, and 3.13 and 3.14 also reproduce the sampled held-out trials exactly. Most committed results were produced with Python 3.13 on Linux, the blade-pause and extra fixed-stop suites with Python 3.12. {{ S["sample_runtime"]["n"] }} sampled held-out trials reproduce bit for bit on Python 3.12 (`mowersafe reproduce --sample`).

Without Python: `docker build -t mowersafe .` then `docker run --rm -v "$PWD/demo_output:/app/demo_output" mowersafe demo`. In a browser: open the repository in GitHub Codespaces (badge in the README) and run the same commands in its terminal.

## Commands

| Command | What it does | Measured runtime |
|---|---|---|
| `mowersafe demo` | Renders all six demo videos into `demo_output/` and prints where they are (`--gif` also writes the README GIFs) | {{ S["demo_runtime"]["text"] }} |
| `mowersafe check` | Quick tests, plus {{ S["check_runtime"]["n"] }} held-out trials re-run and compared row by row with their committed fingerprints | {{ S["check_runtime"]["text"] }} |
| `mowersafe test` | All {{ TESTS("passed") }} tests (unit, property, fuzz, bypass, handoff, replay) | {{ S["test_runtime"]["text"] }} |
| `mowersafe reproduce --sample` | Re-runs {{ S["sample_runtime"]["n"] }} sampled held-out trials from every suite and compares each with its fingerprint | {{ S["sample_runtime"]["text"] }} |
| `mowersafe reproduce` | Regenerates every result into `results_repro/` and compares the new `summary.json` with the committed one, number by number (wall-clock timings ignored) | several hours (table below) |
| `mowersafe replay <log>` | Replays a recorded log through the gateway and filter ([LOG_FORMAT.md](LOG_FORMAT.md)) | under a second per example log |

Runtimes were measured on {{ S["demo_runtime"]["machine"] }}. The demo videos are the same on every machine apart from encoding differences: `demo_output/demo_manifest.json` holds a SHA-256 of each clip's simulation trace and small grey-level samples of its frames. `python scripts/reproduce.py --demo demo_output` compares them with the committed `docs/media/demo_manifest.json`.

## Full regeneration, suite by suite

`mowersafe reproduce` runs these steps:

```bash
python scripts/run_all.py --out results_repro   # every suite -> results_repro/raw/*.jsonl.gz, run_meta.json, pytest.xml
python scripts/report.py --dir results_repro    # -> summary.json, tables/*.md, figures/*.png
```

To rebuild the documents from committed results: `python scripts/build_docs.py` (README.md and docs/*.md from `templates/`). A template that refers to a number that does not exist stops the build: no number in the documents is typed by hand.

Measured runtimes of the committed run (`results/run_meta.json`; one worker process per CPU core, minus one, 16 cores):

| Suite | Trials | Seconds |
|---|---|---|
| Main scenarios | {{ f"{S['trials']['main']:,}" }} | {{ META("main_seconds") }} |
| Sensor range | {{ f"{S['trials']['range']:,}" }} | {{ META("range_seconds") }} |
| Gateway cases | {{ f"{S['trials']['day4']:,}" }} | {{ META("day4_seconds") }} |
| Second sensor | {{ f"{S['trials']['sensor2']:,}" }} | {{ META("sensor2_seconds") }} |
| One factor at a time | {{ f"{S['trials']['ofat']:,}" }} | {{ META("ofat_seconds") }} |
| Randomized combined | {{ f"{S['trials']['combined']:,}" }} | {{ META("combined_seconds") }} |
| Adversarial search | see `results/raw/adversarial.json` | {{ META("adversarial_seconds") }} |
| Exit-rule suite | {{ f"{S['trials']['improve']:,}" }} | {{ META("improve_seconds") }} |
| Unneeded stops: passing grid, harm tests, what-ifs (with counterfactual re-runs) | {{ f"{S['trials']['nuisance']:,}" }} | {{ META("nuisance_seconds") }} |
| Tight-reach filter on the main, gateway and combined suites | {{ f"{S['trials']['tight']:,}" }} | {{ META("tight_seconds") }} |
<!--IF soft-->| Blade pause variants | {{ f"{S['trials']['soft']:,}" }} | {{ META("soft_seconds") }} |
<!--END--><!--IF extra-->| Fixed 8-12 m stops and frozen sensor | {{ f"{S['trials']['extra']:,}" }} | {{ META("extra_seconds") }} |
<!--END-->| One factor at a time, fixed 9, 10 and 12 m stops (same seeds) | {{ f"{S['trials']['ofat_fixed']:,}" }} | {{ META("ofat_fixed_seconds") }} |


## Determinism

* Each trial is a pure function of `(TrialConfig, seed)`. Independent random streams (world, sensor A, sensor B, hardware, faults) are spawned from the seed with `numpy.random.SeedSequence`, so every controller sees the same world on the same seed.
* Development and tuning used seeds below 1,000,000; every reported result uses held-out seeds from 10,000,000 upward.
* `tests/test_gateway.py::test_replay_from_seed_gives_identical_log` checks that two runs of a seed write byte-identical logs.
* `results/row_sample.json.gz` holds the job, seed and a SHA-256 fingerprint of {{ S["sample_runtime"]["n"] }} held-out trials (120 per suite). The raw per-trial files (about 70 MB) are not committed; `mowersafe reproduce` regenerates them.
* Random signing keys are never written to logs.

## One run with full records

```python
from mowersafe.sim import TrialConfig, run_trial
r = run_trial(TrialConfig(scenario="dart", controller="pcbf"), seed=10000123,
              input_log="run.jsonl")          # replayable log (LOG_FORMAT.md)
print(r.harm, r.stopped, r.stop_reason)
```

Then `mowersafe replay run.jsonl --verbose`.

## Reusing the gateway on another robot

`MowerGateway` needs:

* a hardware object that offers `pose`, `command_drive(cap, v, w)`, `command_blade(cap, on)`, `command_stop(cap)`, `blade_commanded_on`, `blade_spinning()`, `blade_time_since_cut()`, `moving()` and `relay_tripped`;
* a controller with `decide(mower_view, v_nom, w_nom, tracks, zones)` (the predictive CBF in `filter.py`, configured by `FilterParams`: your robot's braking, blade stop time and the person limits you assume);
* an `Authorizer` and a `RecordLog`.

`mowersafe/rig.py` shows the full wiring in about 60 lines; `mowersafe/replay.py` (`ReplayHardware`) is a minimal hardware object.
