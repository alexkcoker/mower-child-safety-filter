"""Single source of truth for every parameter.

Each entry is a Param(value, unit, source). ``source`` is either a citation
that was read while building this project (see docs/SOURCES.md for the exact
quotes) or the literal word "assumption" followed by the reason. Nothing here
is a certified value. All results built on these numbers are simulation only.

Two kinds of numbers live here:

* FILTER_* : what the safety filter *assumes* about the world. These are
  locked when the gateway starts and cannot be changed while running.
* WORLD_*  : what the simulated world actually does. Test sweeps change
  these (for example a child faster than the filter assumes) to probe what
  happens when the filter's assumptions are wrong.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields, replace
from types import MappingProxyType


@dataclass(frozen=True)
class Param:
    value: float
    unit: str
    source: str


A = "assumption"

PARAMETERS = MappingProxyType({
    # --- simulation -------------------------------------------------------
    "dt": Param(0.05, "s", A + ": 20 Hz control/perception tick"),
    "episode_s": Param(20.0, "s", A + ": long enough for every scripted approach to finish"),

    # --- mower geometry and motion ---------------------------------------
    "mower_radius": Param(0.36, "m",
        "Husqvarna Automower 450X product page: length 72 cm, width 56 cm -> half-length 0.36 m bounding circle"),
    "cut_width": Param(0.24, "m", "Husqvarna Automower 450X product page: cutting width 24 cm"),
    "v_nominal": Param(0.5, "m/s", A + ": typical robotic-mower travel speed; no manufacturer figure found"),
    "v_limit": Param(1.0, "m/s", A + ": hard command limit enforced by the gateway (top of sweep range)"),
    "w_limit": Param(1.5, "rad/s", A + ": hard turn-rate command limit"),
    "a_accel": Param(0.5, "m/s^2", A),
    "a_brake": Param(1.0, "m/s^2", A + ": braking deceleration on dry grass; no published figure found"),
    "slope_max_deg": Param(24.2, "deg",
        "Husqvarna Automower 450X: max slope inside installation 45 % = atan(0.45) = 24.2 deg"),

    # --- blade ------------------------------------------------------------
    "t_blade_stop": Param(1.5, "s",
        A + ": robotic-mower spin-down time. Reference point only: 16 CFR 1205.5(a)(1)(iii) "
            "requires walk-behind mower blades to stop within 3.0 s of releasing the control"),
    "t_blade_stop_cfr": Param(3.0, "s", "16 CFR 1205.5(a)(1)(iii) (walk-behind rotary mowers)"),

    # --- harm definition ----------------------------------------------------
    "harm_clearance": Param(0.6, "m", "challenge task definition: person within 0.6 m of the mower body"),

    # --- child / person motion limits assumed by the filter ----------------
    "child_v_max": Param(4.5, "m/s", A + ": child sprint speed bound; no age-specific source found"),
    "child_a_max": Param(3.0, "m/s^2", A + ": child acceleration bound; no source found"),
    "child_v_sim_max": Param(4.0, "m/s", A + ": top speed of the simulated child in the main scenarios"),
    "adult_v": Param(1.4, "m/s", A + ": walking adult"),

    # --- perception -----------------------------------------------------------
    "sensorA_range": Param(10.0, "m", A + ": camera-type person detector"),
    "sensorA_fov_deg": Param(360.0, "deg", A + ": main scenarios use full coverage; FOV swept 90/180/360"),
    "sensorA_sigma": Param(0.05, "m", A + ": position noise (1x)"),
    "sensorB_range": Param(6.0, "m", A + ": second, different-type sensor (radar-like), shorter range"),
    "sensorB_fov_deg": Param(360.0, "deg", A),
    "sensorB_sigma": Param(0.15, "m", A + ": noisier position, independent failure modes"),
    "sensorB_latency": Param(0.10, "s", A + ": radar-type sensor delivery delay"),
    "latency_true": Param(0.15, "s", A + ": camera pipeline delay from exposure to delivery"),
    "latency_assumed": Param(0.15, "s", A + ": delay the filter adds to each reading's age"),
    "stale_after": Param(0.30, "s", A + ": sensor data older than this counts as missing"),
    "track_memory": Param(4.0, "s", A + ": keep a lost track this long (its reach keeps growing)"),
    "vel_window": Param(0.30, "s", A + ": least-squares window for velocity estimate"),

    # --- predictive CBF -----------------------------------------------------
    "gamma": Param(0.3, "1/step", A + ": discrete CBF decay rate, design choice"),
    "noise_k_sigma": Param(3.0, "-", A + ": position noise margin = k * sigma"),
    "tau_points": Param(48, "-", A + ": samples of the backup horizon"),
    "t_act_assumed": Param(0.05, "s", A + ": one control tick between decision and actuation"),

    "nogo_buffer": Param(0.5, "m", A + ": extra clearance around mapped no-go zones for map error"),

    # --- gateway / handoff / watchdog ---------------------------------------
    "cmd_max_ttl": Param(0.5, "s", A + ": longest allowed command lifetime"),
    "cmd_timeout": Param(0.3, "s", A + ": no valid command for this long -> stop and lock"),
    "watchdog_timeout": Param(0.2, "s",
        A + ": gateway heartbeat timeout. For comparison OpenMower firmware uses a 1 s high-level timeout "
            "with 0.5 s heartbeats (xtech/fw-openmower-v2 emergency_service.hpp)"),
    "release_clear_s": Param(10.0, "s", A + ": no person detected for this long before release is possible"),
    "alert_min_interval": Param(10.0, "s", A + ": repeat-alert rate limit per reason"),
    "human_token_ttl": Param(30.0, "s", A + ": lifetime of a human confirmation"),
    # --- blade pause mode (variants *_soft only; RESULTS section 10) ----------
    "lock_dist": Param(2.0, "m", "design choice (project owner, 2026-12-23): a person estimated within "
                       "this distance of the mower body stops and locks the mower"),
    "restart_hold_s": Param(1.0, "s", A + ": the blade restarts on its own only after the filter has "
                            "allowed blade-on commands continuously for this long (chosen on development seeds)"),
})


def P(name: str) -> float:
    return PARAMETERS[name].value


@dataclass(frozen=True)
class FilterParams:
    """What the predictive CBF assumes. Frozen: cannot change while running."""
    dt: float = P("dt")
    mower_radius: float = P("mower_radius")
    harm_clearance: float = P("harm_clearance")
    a_brake: float = P("a_brake")
    a_accel: float = P("a_accel")
    t_blade_stop: float = P("t_blade_stop")
    child_v_max: float = P("child_v_max")
    child_a_max: float = P("child_a_max")
    sigma_pos: float = P("sensorA_sigma")
    noise_k_sigma: float = P("noise_k_sigma")
    latency_assumed: float = P("latency_assumed")
    vel_window: float = P("vel_window")
    gamma: float = P("gamma")
    tau_points: int = int(P("tau_points"))
    t_act: float = P("t_act_assumed")
    v_limit: float = P("v_limit")
    w_limit: float = P("w_limit")
    nogo_buffer: float = P("nogo_buffer")
    # reach-set model: "balls" = max of the speed ball and the acceleration
    # ball (original); "combined" = exact support-function bound for both
    # limits together (see mowersafe/reach.py)
    reach_model: str = "balls"
    reach_dirs: int = 48
    reach_dt: float = 0.02
    # decay reference: "now" = H(x) as in the original spec; "aged" = H(x)
    # with the reach set grown by one tick, so the decay condition constrains
    # the mower's own action and not the passage of time (safety still needs
    # H(x_next) >= 0, unchanged)
    decay_ref: str = "now"
    # ablation switches (all True = full method)
    use_noise_margin: bool = True
    use_latency_comp: bool = True
    use_accel_bound: bool = True

    @property
    def r_safe(self) -> float:
        """Centre-to-person distance that counts as harm."""
        return self.mower_radius + self.harm_clearance

    def with_(self, **kw) -> "FilterParams":
        return replace(self, **kw)


@dataclass(frozen=True)
class GatewayParams:
    v_limit: float = P("v_limit")
    w_limit: float = P("w_limit")
    cmd_max_ttl: float = P("cmd_max_ttl")
    cmd_timeout: float = P("cmd_timeout")
    stale_after: float = P("stale_after")
    release_clear_s: float = P("release_clear_s")
    alert_min_interval: float = P("alert_min_interval")
    human_token_ttl: float = P("human_token_ttl")
    lock_dist: float = P("lock_dist")
    restart_hold_s: float = P("restart_hold_s")


@dataclass(frozen=True)
class WorldParams:
    """What the simulated world really does (sweeps override these)."""
    dt: float = P("dt")
    episode_s: float = P("episode_s")
    mower_radius: float = P("mower_radius")
    cut_width: float = P("cut_width")
    v_nominal: float = P("v_nominal")
    a_accel: float = P("a_accel")
    a_brake: float = P("a_brake")
    brake_factor: float = 1.0        # weakened brakes / wet grass multiply this
    slope_deg: float = 0.0           # downhill slope along travel direction
    wheel_slip: float = 0.0          # 0..1 random loss of braking per step
    t_blade_stop: float = P("t_blade_stop")
    blade_cut_delay: float = 0.0     # extra delay before cutoff takes effect
    blade_cut_fails: bool = False
    act_delay: float = 0.0           # command-to-actuator delay
    clock_jitter: float = 0.0        # random extra actuator delay, uniform [0, jitter]
    freeze_at: float = -1.0          # gateway freeze start time (s), <0 = none
    freeze_s: float = 0.0
    harm_clearance: float = P("harm_clearance")
    mu: float = 0.6                  # tyre-grass traction (assumption); wet grass ~0.35 (assumption)

    def with_(self, **kw) -> "WorldParams":
        return replace(self, **kw)


@dataclass(frozen=True)
class SensorParams:
    name: str = "A"
    kind: str = "camera"
    range_m: float = P("sensorA_range")
    fov_deg: float = P("sensorA_fov_deg")
    sigma: float = P("sensorA_sigma")
    latency: float = P("latency_true")
    p_miss: float = 0.0              # independent per-reading miss probability
    streak_p_enter: float = 0.0      # Gilbert-Elliott: P(good -> blind) per reading
    streak_p_exit: float = 0.3       # P(blind -> good) per reading
    dropout_at: float = -1.0         # start of a total data dropout (s)
    dropout_s: float = 0.0
    false_rate: float = 0.0          # false detections per second
    total_failure: bool = False      # no data at all
    stuck_healthy: bool = False      # reports healthy, never detects anyone
    sees_through_grass: bool = False # radar-type: crawling child in tall grass still visible
    freeze_at: float = -1.0          # from this time the sensor repeats its last frame (frozen driver)

    def with_(self, **kw) -> "SensorParams":
        return replace(self, **kw)


SENSOR_A = SensorParams()
SENSOR_B = SensorParams(name="B", kind="radar", range_m=P("sensorB_range"),
                        fov_deg=P("sensorB_fov_deg"), sigma=P("sensorB_sigma"),
                        latency=P("sensorB_latency"), sees_through_grass=True)


def parameter_table_markdown() -> str:
    rows = ["| Parameter | Value | Unit | Source |", "|---|---|---|---|"]
    for k, p in PARAMETERS.items():
        rows.append(f"| `{k}` | {p.value} | {p.unit} | {p.source} |")
    return "\n".join(rows)
