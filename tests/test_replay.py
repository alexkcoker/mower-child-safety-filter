"""Replay of recorded logs (docs/LOG_FORMAT.md). Synthetic logs only."""
import json
import os

import pytest

from mowersafe.experiments.suites import cfg_for
from mowersafe.replay import replay
from mowersafe.sim import run_trial

LOGS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "logs")


@pytest.mark.parametrize("name", sorted(f for f in os.listdir(LOGS) if f.endswith(".jsonl")))
def test_example_logs_replay_exactly(name):
    n, bad, _ = replay(os.path.join(LOGS, name))
    assert n > 0 and not bad, bad[:3]


def test_recorded_trial_replays_exactly(tmp_path):
    p = tmp_path / "t.jsonl"
    run_trial(cfg_for("pcbf2", scenario="dart"), 7, input_log=str(p))
    n, bad, _ = replay(str(p))
    assert n > 10 and not bad


def test_a_tampered_decision_is_reported(tmp_path):
    src = os.path.join(LOGS, "stop.jsonl")
    lines = open(src).read().splitlines()
    for i, l in enumerate(lines):
        rec = json.loads(l)
        if rec["type"] == "tick" and rec["expect"]["ret"] == "STOP_NO_SAFE_OPTION":
            rec["expect"]["ret"] = "OK"
            lines[i] = json.dumps(rec)
            break
    p = tmp_path / "tampered.jsonl"
    p.write_text("\n".join(lines) + "\n")
    n, bad, _ = replay(str(p))
    assert len(bad) >= 1


def test_wrong_format_is_refused(tmp_path):
    p = tmp_path / "x.jsonl"
    p.write_text('{"type": "tick"}\n')
    with pytest.raises(ValueError):
        replay(str(p))
