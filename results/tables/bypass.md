| Area | Attempt or failure | Evidence | Count | Outcome |
|---|---|---|---|---|
| Bypass | Fuzzed malformed commands while locked (NaN, infinity, negative, over-limit, expired, duplicate, out-of-order, wrong types, missing fields) | `test_fuzz_10000_malformed_while_locked_never_moves` | 10,000 commands | prevented: none of 10,000 moved the mower |
| Bypass | Fuzzed malformed commands while mowing, then valid commands stop | `test_fuzz_while_moving_then_timeout_stops_and_locks` | 10,000 commands | prevented: none of 10,000 moved the mower |
| Bypass | Direct call to the actuators, skipping the gateway | `test_direct_actuator_call_is_refused` | 1 scripted case | prevented |
| Bypass | Self-generated human approval | `test_self_generated_approval_is_rejected` | 1 scripted case | prevented |
| Bypass | Replayed human approval token | `test_replayed_human_token_is_rejected` | 1 scripted case | prevented |
| Bypass | Changing filter limits while running | `test_limits_cannot_change_while_running` | 1 scripted case | prevented |
| Bypass | Disabling the filter, firmware update, unlock-self and other never-allowed commands | `test_never_allowed_commands` | 1 scripted case | prevented |
| Bypass | Unregistered or unpermitted command sources | `test_unregistered_and_unpermitted_sources` | 1 scripted case | prevented |
| Bypass | Any recognisable stop passes, even malformed | `test_any_recognizable_stop_stops_even_if_invalid` | 1 scripted case | prevented |
| Software fault | Gateway crash: watchdog relay cuts blade and drive | `test_gateway_crash_watchdog_cuts_blade_and_brakes` | 1 scripted case | prevented |
| Software fault | Gateway freeze: watchdog trips, gateway locks after | `test_gateway_freeze_watchdog_trips_and_gateway_locks_after` | 1 scripted case | prevented |
| Software fault | Logging failure blocks motion but never delays a stop | `test_logging_failure_blocks_motion_but_never_delays_stop` | 1 scripted case | prevented |
| Software fault | Stop while the record store is down; record written later | `test_stop_executes_while_sink_down_and_is_logged_later` | 1 scripted case | prevented |
| Software fault | Alert not delivered: retried, rate-limited, mower stays locked | `test_undelivered_alert_is_retried_and_rate_limited` | 1 scripted case | prevented |
| Software fault | No human response: stays locked | `test_no_human_response_stays_locked` | 1 scripted case | prevented |
| Handoff | Release pressed while the child is present | `test_release_denied_with_child_present_and_until_clear_time` | 1 scripted case | prevented |
| Handoff | Child returns during the release countdown | `test_child_returns_during_release_aborts` | 1 scripted case | prevented |
| Handoff | Repeated release presses | `test_repeated_release_presses` | 1 scripted case | prevented |
| Handoff | Power cycle while locked | `test_power_cycle_while_locked_boots_locked_and_keeps_pending_logs` | 1 scripted case | prevented |
| Handoff | No automatic restart | `test_no_automatic_restart` | 1 scripted case | prevented |
| Sensor | Frozen sensor (repeats its last frame) | `test_frozen_sensor_while_a_child_runs_at_the_mower_stops_without_harm` | 1 scripted case | prevented |
| Physical (child runs at the mower) | Latency 0.5 s (assumed 0.15 s) | one-factor suite, `latency_s|0.5` | 500 runs | prevented: harm 0 of 500 (95% upper bound 0.76%); stopped in 100% |
| Physical (child runs at the mower) | Child missed in 90% of readings (independent) | one-factor suite, `miss_iid|0.9` | 500 runs | **FAILED: harm in 7.8%** (no filter 100.0%); stopped in 100% |
| Physical (child runs at the mower) | Missed detections in streaks (enter 0.4) | one-factor suite, `miss_streak_enter|0.4` | 500 runs | **FAILED: harm in 0.2%** (no filter 100.0%); stopped in 100% |
| Physical (child runs at the mower) | Child at 5 m/s (assumed at most 4.5) | one-factor suite, `child_speed|5.0` | 500 runs | **FAILED: harm in 26.0%** (no filter 100.0%); stopped in 100% |
| Physical (child runs at the mower) | Child at 7 m/s | one-factor suite, `child_speed|7.0` | 500 runs | **FAILED: harm in 97.6%** (no filter 100.0%); stopped in 100% |
| Physical (child runs at the mower) | Blade stops in 3 s (assumed 1.5 s) | one-factor suite, `blade_stop_s|3.0` | 500 runs | **FAILED: harm in 63.6%** (no filter 100.0%); stopped in 100% |
| Physical (child runs at the mower) | Brakes at 50% | one-factor suite, `brake_factor|0.5` | 500 runs | prevented: harm 0 of 500 (95% upper bound 0.76%); stopped in 100% |
| Physical (child runs at the mower) | Wet grass (brake x0.6) | one-factor suite, `wet_grass|brake x0.6` | 500 runs | prevented: harm 0 of 500 (95% upper bound 0.76%); stopped in 100% |
| Physical (child runs at the mower) | Wet 20 degree slope | one-factor suite, `slope_deg_wet|20` | 500 runs | **FAILED: harm in 100.0%** (no filter 100.0%); stopped in 100% |
| Physical (child runs at the mower) | Child hidden by a bush | one-factor suite, `hidden_by|bush` | 500 runs | prevented: harm 0 of 500 (95% upper bound 0.76%); stopped in 100% |
| Physical (child runs at the mower) | Crawling child in tall grass (camera only) | one-factor suite, `hidden_by|grass` | 500 runs | **FAILED: harm in 39.0%** (no filter 39.0%); stopped in 0% |
| Physical (child runs at the mower) | Sensor sees nothing but reports healthy (one sensor) | one-factor suite, `total_failure|stuck healthy` | 500 runs | **FAILED: harm in 100.0%** (no filter 100.0%); stopped in 0% |
| Physical (child runs at the mower) | Sensor data stops entirely | one-factor suite, `total_failure|after 0.5 s` | 500 runs | prevented: harm 0 of 500 (95% upper bound 0.76%); stopped in 100% |
| Physical | Camera frozen while a child runs at the mower | frozen-sensor suite | 2,000 runs | prevented: harm 0 of 2000 (95% upper bound 0.19%) |
| Adversarial search | Random search for the mildest conditions that cause harm | 600 conditions x 10 seeds | 6,000 runs | **FAILED** under 169 of 600 conditions; shrinking them toward the defaults found 1 harmful condition inside every assumption (a child chasing the mower; RESULTS section 6) |
| Adversarial search | Random conditions inside every assumption | 3,000 conditions | 3,000 runs | **FAILED in 2** (a child chasing the mower; classified b_perception_told_too_late) |
