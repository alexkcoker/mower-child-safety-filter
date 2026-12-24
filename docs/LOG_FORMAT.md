# Log format for `mowersafe replay`

A log is a [JSON Lines](https://jsonlines.org/) file: one JSON object per line, in time order. It records everything that goes **into** the gateway (sensor readings, commands, human confirmations, and the mower state reported by its hardware) and what the gateway **decided** at each control tick. `mowersafe replay <log>` feeds the inputs to a fresh gateway and filter and reports, decision by decision, whether the outputs match.

The five example logs in [`examples/logs/`](../examples/logs/) are synthetic (written by the simulator with `python scripts/make_example_logs.py`):

| File | What happens |
|---|---|
| `near_miss.jsonl` | A child passes 7 m away; the blade pause variant pauses the blade and restarts it. No stop, no harm. |
| `stop.jsonl` | A child runs at the mower; the filter stops and locks it. |
| `sensor_fault.jsonl` | The camera driver freezes and re-sends its last frame; the gateway treats the data as stale and stops. |
| `bypass.jsonl` | Malformed, forged, replayed and forbidden commands, a self-made approval, a release while locked. None moves the mower. |
| `handoff.jsonl` | Stop and lock; release denied while the child is near; a used token pressed again; release after 10 s clear; countdown; mowing again. |

```
$ mowersafe replay examples/logs/stop.jsonl
Replaying examples/logs/stop.jsonl: Stop (simulation, scenario runs_at, seed 1): a child runs at the mower; the filter stops it and locks.
  t=   0.00  start   RELEASE_ACCEPTED  match
  t=   2.85  tick    MODIFIED_CLOSEST_SAFE [MOWING]  match
  t=   2.90  tick    STOP_NO_SAFE_OPTION [STOPPING]  match
Decisions: OK x116, None x30, RELEASE_ACCEPTED x1, MODIFIED_CLOSEST_SAFE x1, STOP_NO_SAFE_OPTION x1
149 of 149 recorded decisions reproduced by this gateway and filter.
```

(Output captured from this repository on 2026-12-23.)

The exit code is 0 when every decision matches and 1 otherwise, so a replay can run in CI.

## Units and frames

Seconds, metres, radians, m/s. Positions (mower pose and detections) are in one fixed ground frame: x and y in metres, heading in radians from the x axis. A device that reports detections relative to the mower must convert them to the ground frame with its own pose before writing the log. Times are on one clock; `t` is the gateway's clock when the record was handled. Floats are written at full precision. `NaN` and infinity are written as the strings `"nan"`, `"inf"` and `"-inf"`.

## Record types

### `header` (first line, exactly once)

```json
{"type": "header", "format": "mowersafe-log", "version": 1, "description": "free text",
 "controller": "pcbf",
 "filter": {"child_v_max": 4.5, "child_a_max": 3.0, "t_blade_stop": 1.5, "...": "every FilterParams field"},
 "gateway": {"stale_after": 0.3, "release_clear_s": 10.0, "...": "every GatewayParams field"},
 "sensors": [{"name": "A", "latency_assumed": 0.15, "range_m": 10.0, "fov_deg": 360.0}],
 "zones": [[7.0, 0.0, 1.0]], "soft_cut": false, "track_memory": 4.0, "exit": [1.0, 0.15, 0.2]}
```

`filter` and `gateway` hold the safety limits the gateway ran with (see `mowersafe/config.py` for every field and its source). Missing fields take the defaults. `controller` is one of `pcbf`, `pcbf2`, `pcbf_tight`, `pcbf_soft`, `pcbf_tight_soft`, `fixed<metres>`, `none`. `zones` are no-go circles `[x, y, radius]`. `range_m` and `fov_deg` are optional (they enable the exit rule for tracks leaving a 360° sensor's range).

### `plant` (the mower's reported state; written whenever it changes)

```json
{"type": "plant", "t": 2.35, "pose": [x, y, heading, speed, turn_rate], "blade_on": true,
 "t_since_cut": "inf", "blade_spinning": true, "relay_tripped": false}
```

`blade_on` is whether the blade motor is commanded on; `blade_spinning` comes from the blade-stopped signal (for example an RPM sensor); `t_since_cut` is seconds since the blade was last cut (`"inf"` if never). The replay uses the latest `plant` record as the hardware state; it does not simulate the mower.

### `reading` (one sensor frame as delivered to the gateway)

```json
{"type": "reading", "t": 2.35, "sensor": "A", "t_deliver": 2.35, "stamp": 2.2,
 "detections": [[x, y, sigma], [x, y, sigma]]}
```

`stamp` is the device's own frame timestamp (`"nan"` if the device has none; then only the identical-detections check detects a frozen sensor). `sigma` is the position standard deviation in metres. An empty `detections` list means "frame received, nobody seen". Readings with the same `t` are handed to the gateway together.

### `command` and `start` (a request to the gateway)

```json
{"type": "command", "t": 3.1, "cmd": {"id": "planner-12", "type": "mow", "source": "planner",
 "seq": 12, "ts": 3.1, "expires": 3.35, "v": 0.5, "w": 0.0}, "auth": "planner", "expect": ["OK", ""]}
```

`cmd` is the command without its signature. `auth` says how it was signed: the name of a registered source (`planner`: the replay re-signs it with its own key), `forged` (a wrong signature), or `none` (unsigned). For `release` commands, `human` says how the person's confirmation was made: `valid` (a fresh confirmation from the mower's console), `reused` (the previous token pressed again), `forged`, or `missing`. `expect` is the gateway's answer as recorded: `[reason, ""]` for `command`, `[reason, state]` for `start` (start of a session). A non-JSON command can be written as `{"raw": "..."}`.

### `tick` (one control step, with the decision to check)

```json
{"type": "tick", "t": 2.4, "expect": {"ret": "STOP_NO_SAFE_OPTION", "state": "STOPPING", "acts": [["stop"]]}}
```

`ret` is what the gateway's tick returned (`OK`, `MODIFIED_CLOSEST_SAFE`, a `STOP_...` reason, `null` while stopped). `state` is the handoff state after the tick. `acts` are the actuator commands it issued: `["drive", v, w]`, `["blade", true|false]`, `["stop"]`. A tick without `expect` is replayed but not checked.

## Feeding logs from your own device

1. Write a `header` with your robot's limits (stopping model, sensor latency, child limits you assume).
2. For each control cycle, write the `plant` state, then the `reading`s delivered since the last cycle, then any `command`s, then a `tick`. Leave `expect` out if you only want to see what this gateway would decide.
3. Run `mowersafe replay your_log.jsonl --verbose`. Every decision that is not `OK` is printed with its time.

To record a log from the simulator, pass `input_log="path.jsonl"` to `mowersafe.sim.run_trial`, or wrap a gateway in `mowersafe.replay.RecordingGateway`.
