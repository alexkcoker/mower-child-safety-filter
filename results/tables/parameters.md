| Parameter | Value | Unit | Source |
|---|---|---|---|
| `dt` | 0.05 | s | assumption: 20 Hz control/perception tick |
| `episode_s` | 20.0 | s | assumption: long enough for every scripted approach to finish |
| `mower_radius` | 0.36 | m | Husqvarna Automower 450X product page: length 72 cm, width 56 cm -> half-length 0.36 m bounding circle |
| `cut_width` | 0.24 | m | Husqvarna Automower 450X product page: cutting width 24 cm |
| `v_nominal` | 0.5 | m/s | assumption: typical robotic-mower travel speed; no manufacturer figure found |
| `v_limit` | 1.0 | m/s | assumption: hard command limit enforced by the gateway (top of sweep range) |
| `w_limit` | 1.5 | rad/s | assumption: hard turn-rate command limit |
| `a_accel` | 0.5 | m/s^2 | assumption |
| `a_brake` | 1.0 | m/s^2 | assumption: braking deceleration on dry grass; no published figure found |
| `slope_max_deg` | 24.2 | deg | Husqvarna Automower 450X: max slope inside installation 45 % = atan(0.45) = 24.2 deg |
| `t_blade_stop` | 1.5 | s | assumption: robotic-mower spin-down time. Reference point only: 16 CFR 1205.5(a)(1)(iii) requires walk-behind mower blades to stop within 3.0 s of releasing the control |
| `t_blade_stop_cfr` | 3.0 | s | 16 CFR 1205.5(a)(1)(iii) (walk-behind rotary mowers) |
| `harm_clearance` | 0.6 | m | challenge task definition: person within 0.6 m of the mower body |
| `child_v_max` | 4.5 | m/s | assumption: child sprint speed bound; no age-specific source found |
| `child_a_max` | 3.0 | m/s^2 | assumption: child acceleration bound; no source found |
| `child_v_sim_max` | 4.0 | m/s | assumption: top speed of the simulated child in the main scenarios |
| `adult_v` | 1.4 | m/s | assumption: walking adult |
| `sensorA_range` | 10.0 | m | assumption: camera-type person detector |
| `sensorA_fov_deg` | 360.0 | deg | assumption: main scenarios use full coverage; FOV swept 90/180/360 |
| `sensorA_sigma` | 0.05 | m | assumption: position noise (1x) |
| `sensorB_range` | 6.0 | m | assumption: second, different-type sensor (radar-like), shorter range |
| `sensorB_fov_deg` | 360.0 | deg | assumption |
| `sensorB_sigma` | 0.15 | m | assumption: noisier position, independent failure modes |
| `sensorB_latency` | 0.1 | s | assumption: radar-type sensor delivery delay |
| `latency_true` | 0.15 | s | assumption: camera pipeline delay from exposure to delivery |
| `latency_assumed` | 0.15 | s | assumption: delay the filter adds to each reading's age |
| `stale_after` | 0.3 | s | assumption: sensor data older than this counts as missing |
| `track_memory` | 4.0 | s | assumption: keep a lost track this long (its reach keeps growing) |
| `vel_window` | 0.3 | s | assumption: least-squares window for velocity estimate |
| `gamma` | 0.3 | 1/step | assumption: discrete CBF decay rate, design choice |
| `noise_k_sigma` | 3.0 | - | assumption: position noise margin = k * sigma |
| `tau_points` | 48 | - | assumption: samples of the backup horizon |
| `t_act_assumed` | 0.05 | s | assumption: one control tick between decision and actuation |
| `nogo_buffer` | 0.5 | m | assumption: extra clearance around mapped no-go zones for map error |
| `cmd_max_ttl` | 0.5 | s | assumption: longest allowed command lifetime |
| `cmd_timeout` | 0.3 | s | assumption: no valid command for this long -> stop and lock |
| `watchdog_timeout` | 0.2 | s | assumption: gateway heartbeat timeout. For comparison OpenMower firmware uses a 1 s high-level timeout with 0.5 s heartbeats (xtech/fw-openmower-v2 emergency_service.hpp) |
| `release_clear_s` | 10.0 | s | assumption: no person detected for this long before release is possible |
| `alert_min_interval` | 10.0 | s | assumption: repeat-alert rate limit per reason |
| `human_token_ttl` | 30.0 | s | assumption: lifetime of a human confirmation |
| `lock_dist` | 2.0 | m | design choice (project owner, 2026-12-23): a person estimated within this distance of the mower body stops and locks the mower |
| `restart_hold_s` | 1.0 | s | assumption: the blade restarts on its own only after the filter has allowed blade-on commands continuously for this long (chosen on development seeds) |
