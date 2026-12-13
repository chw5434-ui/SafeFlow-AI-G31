"""Turn a session into model features, exactly as a controller would see them.

Everything here is *causal*: the features at time t only use measurements up
to t.  Measurement noise (for the robustness test) is applied to the observed
speed and position before any feature is computed.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import config as C
from .pedestrians import Session

FEATURES = [
    "speed_now",          # current walking speed (m/s)
    "dist_remaining",     # remaining crossing distance (m)
    "avg_speed_3s",       # mean speed over the last 3 s
    "avg_speed_all",      # mean speed since the pedestrian was first observed
    "accel_1s",           # speed change over the last 1 s (m/s per s)
    "speed_std_3s",       # speed variability over the last 3 s
    "min_speed_3s",       # slowest speed in the last 3 s (catches slow-downs)
    "n_stops",            # number of stops so far on the crosswalk
    "stop_time_total",    # total time spent stopped so far (s)
    "time_since_stop",    # seconds since the last stop ended (30 if none)
    "is_stopped",         # 1 if currently standing still
    "elapsed",            # time since WALK started (s)
    # derived from distance & speed: the RF cannot easily learn a division,
    # so we give it the simple distance / speed estimates as extra inputs
    "eta_now",            # dist_remaining / speed_now
    "eta_avg3",           # dist_remaining / avg_speed_3s
    "eta_all",            # dist_remaining / avg_speed_all
]
ETA_MIN_SPEED = 0.2

STOP_SPEED = 0.10        # m/s: below this (smoothed) counts as standing
STOP_MIN_STEPS = 5       # must be still for 0.5 s to count as a stop


def observe(session: Session, noise_sd: float = 0.0, rng=None):
    """Return (observed speed incl. approach, observed position) arrays."""
    v_full = np.concatenate([session.approach_v, session.v])
    x = session.x.copy()
    if noise_sd > 0:
        rng = rng or np.random.default_rng(session.session_id + 99_999)
        v_full = np.clip(v_full + rng.normal(0, noise_sd, v_full.shape), 0, None)
        x = x + rng.normal(0, noise_sd * 0.5, x.shape)   # position noise ~ half speed noise
    return v_full, x


class FeatureTracker:
    """Online feature computation, one 0.1 s step at a time.

    Used both to build the training set and inside the live simulation, so the
    model sees identical features in training and in control.
    """

    def __init__(self, approach_v: np.ndarray, length: float = C.CROSSWALK_LENGTH_M):
        self.length = length
        self.hist = list(approach_v)       # observed speeds so far
        self.n_app = len(approach_v)
        self.n_stops = 0
        self.stop_steps_total = 0
        self.still_run = 0
        self.last_stop_end_t = None
        self.in_stop = False

    def step(self, v_obs: float, x_obs: float, t: float) -> dict:
        h = self.hist
        h.append(v_obs)
        smooth = float(np.mean(h[-3:]))
        is_still = smooth < STOP_SPEED

        if is_still:
            self.still_run += 1
            if self.still_run == STOP_MIN_STEPS and len(h) > self.n_app:
                self.n_stops += 1
                self.in_stop = True
                self.stop_steps_total += STOP_MIN_STEPS
            elif self.in_stop:
                self.stop_steps_total += 1
        else:
            if self.in_stop:
                self.last_stop_end_t = t
            self.in_stop = False
            self.still_run = 0

        w1, w3 = int(1 / C.DT), int(3 / C.DT)
        last3 = np.asarray(h[-w3:])
        prev = h[-w1 - 1] if len(h) > w1 else h[0]
        dist = max(self.length - x_obs, 0.0)
        avg3, avg_all = float(last3.mean()), float(np.mean(h))
        return {
            "speed_now": smooth,
            "dist_remaining": dist,
            "avg_speed_3s": avg3,
            "avg_speed_all": avg_all,
            "accel_1s": (smooth - prev) / 1.0,
            "speed_std_3s": float(last3.std()),
            "min_speed_3s": float(last3.min()),
            "n_stops": self.n_stops,
            "stop_time_total": self.stop_steps_total * C.DT,
            "time_since_stop": 30.0 if self.last_stop_end_t is None else min(t - self.last_stop_end_t, 30.0),
            "is_stopped": float(self.in_stop),
            "elapsed": t,
            "eta_now": dist / max(smooth, ETA_MIN_SPEED),
            "eta_avg3": dist / max(avg3, ETA_MIN_SPEED),
            "eta_all": dist / max(avg_all, ETA_MIN_SPEED),
        }


def session_features(session: Session, noise_sd: float = 0.0) -> pd.DataFrame:
    """Features + label for every 0.1 s step of one session (until finish)."""
    v_full, x_obs = observe(session, noise_sd)
    n_app = len(session.approach_v)
    tracker = FeatureTracker(v_full[:n_app], session.length)
    rows = []
    for i in range(session.n_steps):
        t = float(session.t[i])
        if t >= session.crossing_time:
            break
        f = tracker.step(float(v_full[n_app + i]), float(x_obs[i]), t)
        f["target_remaining"] = session.crossing_time - t
        f["session_id"] = session.session_id
        f["ped_type"] = session.ped_type
        rows.append(f)
    return pd.DataFrame(rows)


def build_dataset(sessions, noise_sd: float = 0.0) -> pd.DataFrame:
    return pd.concat([session_features(s, noise_sd) for s in sessions], ignore_index=True)
