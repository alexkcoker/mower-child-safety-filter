import math

import numpy as np
import pytest

from mowersafe.config import WorldParams
from mowersafe.dynamics import SimMowerHardware
from mowersafe.handoff import AWAITING, MOWING, RELEASING, STOPPING
from tests.helpers import Rig


def test_blade_spins_down_after_cutoff():
    wp = WorldParams(t_blade_stop=1.5)
    hw = SimMowerHardware(wp, np.random.default_rng(0))
    cap, _ = hw.issue_capabilities()
    hw.command_blade(cap, True)
    hw.step(0.05)
    assert hw.blade_spinning()
    hw.command_blade(cap, False)
    t = 0.0
    while hw.blade_spinning():
        hw.step(0.05)
        t += 0.05
        assert t < 5
    assert t == pytest.approx(1.5, abs=0.06)


def test_blade_cut_delay_and_failure():
    wp = WorldParams(t_blade_stop=1.0, blade_cut_delay=0.5)
    hw = SimMowerHardware(wp, np.random.default_rng(0))
    cap, _ = hw.issue_capabilities()
    hw.command_blade(cap, True); hw.step(0.05)
    hw.command_stop(cap)
    n = 0
    while hw.blade_spinning():
        hw.step(0.05); n += 1
    assert n * 0.05 == pytest.approx(1.5, abs=0.11)
    wp = WorldParams(blade_cut_fails=True)
    hw = SimMowerHardware(wp, np.random.default_rng(0))
    cap, _ = hw.issue_capabilities()
    hw.command_blade(cap, True); hw.step(0.05)
    hw.command_stop(cap)
    for _ in range(200):
        hw.step(0.05)
    assert hw.blade_spinning()


def test_actuators_refuse_without_capability():
    hw = SimMowerHardware(WorldParams(), np.random.default_rng(0))
    hw.issue_capabilities()
    with pytest.raises(PermissionError):
        hw.command_drive(object(), 1.0, 0.0)
    with pytest.raises(PermissionError):
        hw.command_blade(None, True)
    with pytest.raises(PermissionError):
        hw.issue_capabilities()


def test_stop_then_lock_then_release_cycle():
    rig = Rig()
    rig.start()
    assert rig.gw.state == MOWING
    rig.run(1.0)
    rig.gw.submit({"type": "stop"}, rig.t)
    assert rig.gw.state == STOPPING
    rig.run(3.0, drive=False)
    assert rig.gw.state == AWAITING
    assert not rig.hw.blade_spinning() and not rig.hw.moving()
    assert rig.alerts.delivered and "Stop command" in rig.alerts.delivered[-1]["message"]
    # release too early (needs clear time) ... clear time counts from last person: none seen
    r, _ = rig.release()
    assert r == "RELEASE_ACCEPTED"
    assert rig.gw.state == RELEASING
    rig.run(3.1, drive=False)
    assert rig.gw.state == MOWING and rig.hw.blade_commanded_on


def test_no_automatic_restart():
    rig = Rig()
    rig.start()
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(120.0, drive=True)       # planner keeps asking to mow for 2 minutes
    assert rig.gw.state == AWAITING
    assert not rig.hw.blade_commanded_on and not rig.hw.moving()


def test_release_denied_while_blade_spinning():
    rig = Rig()
    rig.start()
    rig.run(0.5)
    rig.gw.submit({"type": "stop"}, rig.t)
    rig.run(0.2, drive=False)
    assert rig.hw.blade_spinning()
    r, _ = rig.release()
    assert r in ("RELEASE_DENIED_BLADE_SPINNING", "RELEASE_DENIED_MOWER_MOVING",
                 "RELEASE_IGNORED_NOT_LOCKED")
    assert rig.gw.state != MOWING
