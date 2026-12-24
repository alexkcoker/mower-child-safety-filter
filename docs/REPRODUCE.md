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

`requirements.lock` pins every package with hashes for Linux, macOS and Windows (numpy 2.4.6, matplotlib 3.10.8, imageio-ffmpeg 0.8.2 for video encoding without a system ffmpeg, pytest 9.0.3). Python 3.11, 3.12, 3.13 and 3.14 are all supported and tested in CI; 3.12 is the main CI version, and 3.13 and 3.14 also reproduce the sampled held-out trials exactly. Most committed results were produced with Python 3.13 on Linux, the blade-pause and extra fixed-stop suites with Python 3.12. 1,320 sampled held-out trials reproduce bit for bit on Python 3.12 (`mowersafe reproduce --sample`).

Without Python: `docker build -t mowersafe .` then `docker run --rm -v "$PWD/demo_output:/app/demo_output" mowersafe demo`. In a browser: open the repository in GitHub Codespaces (badge in the README) and run the same commands in its terminal.

## Commands

| Command | What it does | Measured runtime |
|---|---|---|
| `mowersafe demo` | Renders all six demo videos into `demo_output/` and prints where they are (`--gif` also writes the README GIFs) | about 70 s for all six videos |
| `mowersafe check` | Quick tests, plus 22 held-out trials re-run and compared row by row with their committed fingerprints | about 5 s |
| `mowersafe test` | All 93 tests (unit, property, fuzz, bypass, handoff, replay) | about 27 s |
| `mowersafe reproduce --sample` | Re-runs 1,320 sampled held-out trials from every suite and compares each with its fingerprint | 18 s |
| `mowersafe reproduce` | Regenerates every result into `results_repro/` and compares the new `summary.json` with the committed one, number by number (wall-clock timings ignored) | several hours (table below) |
| `mowersafe replay <log>` | Replays a recorded log through the gateway and filter ([LOG_FORMAT.md](LOG_FORMAT.md)) | under a second per example log |

Runtimes were measured on a Linux desktop with an AMD Ryzen 7 8700F (8 cores, 16 threads), Python 3.12, otherwise idle. The demo videos are the same on every machine apart from encoding differences: `demo_output/demo_manifest.json` holds a SHA-256 of each clip's simulation trace and small grey-level samples of its frames. `python scripts/reproduce.py --demo demo_output` compares them with the committed `docs/media/demo_manifest.json`.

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
| Main scenarios | 200,000 | 301.6 |
| Sensor range | 18,000 | 17.2 |
| Gateway cases | 135,000 | 292.8 |
| Second sensor | 170,000 | 252.7 |
| One factor at a time | 497,000 | 750.1 |
| Randomized combined | 100,000 | 166.6 |
| Adversarial search | see `results/raw/adversarial.json` | 44.1 |
| Exit-rule suite | 64,000 | 205.0 |
| Unneeded stops: passing grid, harm tests, what-ifs (with counterfactual re-runs) | 192,000 | 5319.1 |
| Tight-reach filter on the main, gateway and combined suites | 75,000 | 675.4 |
| Blade pause variants | 237,000 | 9487.0 |
| Fixed 8-12 m stops and frozen sensor | 176,000 | 1484.9 |
| One factor at a time, fixed 9, 10 and 12 m stops (same seeds) | 213,000 | 431.6 |


## Determinism

* Each trial is a pure function of `(TrialConfig, seed)`. Independent random streams (world, sensor A, sensor B, hardware, faults) are spawned from the seed with `numpy.random.SeedSequence`, so every controller sees the same world on the same seed.
* Development and tuning used seeds below 1,000,000; every reported result uses held-out seeds from 10,000,000 upward.
* `tests/test_gateway.py::test_replay_from_seed_gives_identical_log` checks that two runs of a seed write byte-identical logs.
* `results/row_sample.json.gz` holds the job, seed and a SHA-256 fingerprint of 1,320 held-out trials (120 per suite). The raw per-trial files (about 70 MB) are not committed; `mowersafe reproduce` regenerates them.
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
