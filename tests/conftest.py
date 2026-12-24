"""Shared pytest settings. Tests listed in SLOW are skipped by `mowersafe
check` (pytest -m "not slow") and run by `mowersafe test`."""
import pytest

SLOW = ("test_hindsight_counterfactual_reproduces_the_stop", "test_backup_never_harms_when_H_nonnegative",
        "test_combined_backup_never_harms_when_H_nonnegative", "test_blade_pause.py",
        "test_regression_exit_rule_keeps_a_track_that_is_still_being_seen",
        "test_filter_modifies_rather_than_stops_when_possible")


def pytest_collection_modifyitems(config, items):
    for it in items:
        if any(s in it.nodeid for s in SLOW):
            it.add_marker(pytest.mark.slow)
