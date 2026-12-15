"""Virtual pedestrian generator.

A *session* is one pedestrian crossing the crosswalk.  The full trajectory is
generated up front (at 0.1 s resolution) so that every signal controller is
evaluated on exactly the same movement data.

Behaviour that makes the problem harder than distance / speed:
  * four pedestrian types with different speeds and stop habits
  * a per-person "stop-proneness" (so past stops predict future stops)
  * irregular target-speed changes, child speed bursts, fatigue for elderly
    and limited-mobility pedestrians
  * stop hazard rises right after a previous stop and while decelerating
  * pedestrians walk a bit slower after resuming from a stop
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import config as C


@dataclass
class Session:
    session_id: int
    ped_type: str
    desired_speed: float
    approach_v: np.ndarray            # true speeds during the approach (t < 0)
    t: np.ndarray                     # crossing time stamps, 0 = WALK starts
    x: np.ndarray                     # true position on the crosswalk (m)
    v: np.ndarray                     # true speed (m/s)
    stopped: np.ndarray               # True while the pedestrian is standing
    crossing_time: float              # actual time needed to finish crossing
    length: float = C.CROSSWALK_LENGTH_M
    tags: dict = field(default_factory=dict)

    @property
    def n_steps(self) -> int:
        return len(self.t)


def _truncated_normal(rng, mean, sd, lo, hi):
    for _ in range(100):
        val = rng.normal(mean, sd)
        if lo <= val <= hi:
            return val
    return float(np.clip(mean, lo, hi))


def generate_session(session_id: int, rng: np.random.Generator,
                     ped_type: str | None = None,
                     speed_override: float | None = None,
                     stop_multiplier: float = 1.0,
                     irregularity: float = 1.0,
                     forced_stops: int = 0,
                     history: bool = True,
                     length: float = C.CROSSWALK_LENGTH_M) -> Session:
    """Generate one crossing.

    The keyword arguments exist for the robustness experiments:
      speed_override  - force a desired speed (e.g. outside training range)
      stop_multiplier - scale every stop hazard
      irregularity    - scale speed volatility and target changes
      forced_stops    - inject this many unexpected stops at random positions
      history         - False removes every history-dependent part of the stop
                        model (personal proneness, higher hazard after a stop,
                        hazard rising while slowing): stops become memoryless.
                        Used to test whether the AI's advantage only comes from
                        a pattern we wrote into the generator.
    stop_multiplier may also be a dict {ped_type: factor}.
    """
    types = list(C.PEDESTRIAN_TYPES)
    if ped_type is None:
        shares = np.array([C.PEDESTRIAN_TYPES[k]["share"] for k in types])
        ped_type = types[rng.choice(len(types), p=shares / shares.sum())]
    p = C.PEDESTRIAN_TYPES[ped_type]

    v0 = speed_override if speed_override is not None else _truncated_normal(
        rng, p["v_mean"], p["v_sd"], p["v_min"], p["v_max"])
    if isinstance(stop_multiplier, dict):
        stop_multiplier = stop_multiplier.get(ped_type, 1.0)
    proneness = (min(float(rng.lognormal(0.0, C.PRONENESS_SIGMA)), 3.0) if history else 1.0) \
        * stop_multiplier
    runner = rng.random() < p.get("run_share", 0.0)     # children who run across
    dt = C.DT

    # ---- approach to the curb (no stops, mild noise) ----------------------
    n_app = int(round(C.APPROACH_TIME_S / dt))
    approach_v = np.clip(v0 + rng.normal(0, 0.04, n_app), 0.05, None)

    # ---- forced (unexpected) stops: positions along the crosswalk ---------
    forced_at = sorted(rng.uniform(0.15, 0.85, forced_stops) * length)

    t_list, x_list, v_list, s_list = [], [], [], []
    x, v = 0.0, float(approach_v[-1])
    target = v0
    mode = "walk"                 # walk | braking | stopped
    stop_left = 0.0
    last_stop_end = -1e9
    t = 0.0
    max_steps = int(C.MAX_SESSION_S / dt)

    for _ in range(max_steps):
        t_list.append(t); x_list.append(x); v_list.append(v)
        s_list.append(mode == "stopped")
        if x >= length:
            break

        if mode == "stopped":
            stop_left -= dt
            v = 0.0
            if stop_left <= 0:
                mode = "walk"
                last_stop_end = t
                target = v0 * rng.uniform(0.75, 0.98)   # slower after a stop
        else:
            # fatigue: slower pedestrians lose up to ~12 % speed by the far curb
            fatigue = 0.12 if ped_type in ("elderly", "limited_mobility") else 0.03
            base_target = v0 * (1 - fatigue * x / length)

            if mode == "walk":
                # irregular target-speed change
                if rng.random() < 0.08 * irregularity * dt:
                    target = base_target * rng.uniform(0.75, 1.15)
                # children: runners break into running, others dawdle
                if ped_type == "child":
                    if runner and rng.random() < 0.15 * irregularity * dt:
                        target = base_target * rng.uniform(1.4, 1.7)
                    elif not runner and rng.random() < 0.05 * irregularity * dt:
                        target = base_target * rng.uniform(0.5, 0.7)
                # drift target back toward base
                target += (base_target - target) * 0.3 * dt

                # stop hazard (per second), history dependent
                recent = (t - last_stop_end) < 5.0
                decel = max(0.0, (target - v) / max(v0, 0.1))
                if history:
                    hazard = p["p_stop"] * proneness * (1 + p["stickiness"] * recent) * (1 + 2 * decel)
                else:
                    hazard = p["p_stop"] * proneness
                trigger = rng.random() < hazard * dt
                if forced_at and x >= forced_at[0]:
                    forced_at.pop(0)
                    trigger = True
                if trigger and x < length - 0.5:
                    mode = "braking"
                    lo, hi = p["stop_dur"]
                    stop_left = rng.uniform(lo, hi)

            k = 6.0 if mode == "braking" else 1.5
            goal = 0.0 if mode == "braking" else target
            vol = p["vol"] * irregularity
            v = v + (goal - v) * k * dt + vol * np.sqrt(dt) * rng.normal()
            v = float(np.clip(v, 0.0, max(p["v_max"], v0) * 1.4))
            if mode == "braking" and v < 0.08:
                v, mode = 0.0, "stopped"
            elif mode == "walk" and v < 0.15:
                v = 0.15             # walkers don't drift to zero without a stop

        x += v * dt
        t = round(t + dt, 10)

    t_arr = np.array(t_list)
    x_arr = np.minimum(np.array(x_list), length)
    finish_idx = int(np.argmax(np.array(x_list) >= length)) if x_list[-1] >= length else len(x_list) - 1
    return Session(
        session_id=session_id, ped_type=ped_type, desired_speed=v0,
        approach_v=approach_v, t=t_arr, x=x_arr, v=np.array(v_list),
        stopped=np.array(s_list), crossing_time=float(t_arr[finish_idx]),
        length=length,
        tags=dict(proneness=proneness, forced_stops=forced_stops, runner=runner),
    )


def generate_sessions(n: int, seed: int, start_id: int = 0, **kwargs) -> list[Session]:
    rng = np.random.default_rng(seed)
    return [generate_session(start_id + i, rng, **kwargs) for i in range(n)]
