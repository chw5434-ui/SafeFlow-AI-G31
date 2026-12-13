"""The three signal-control systems and the shared protection-time logic."""
from __future__ import annotations

import numpy as np

from . import config as C
from .features import FEATURES


# ------------------------------------------------------------ predictors ---
class FixedTimeController:
    """20 s of protection, no prediction, never extended."""
    name = "fixed"
    adaptive = False

    def predict_batch(self, feats: np.ndarray) -> np.ndarray:
        return np.full(len(feats), np.nan)


class RuleBasedController:
    """distance / speed, with a separate rule while the pedestrian is stopped.

    Stop rule: if the pedestrian is standing, assume they will resume at their
    average speed so far after an expected further pause of STOP_PENALTY_S.
    """
    name = "rule"
    adaptive = True
    STOP_PENALTY_S = 2.0
    MIN_SPEED = 0.2

    def predict_batch(self, feats: np.ndarray) -> np.ndarray:
        i = {k: n for n, k in enumerate(FEATURES)}
        dist = feats[:, i["dist_remaining"]]
        speed = feats[:, i["speed_now"]]
        resume = np.maximum(feats[:, i["avg_speed_all"]], 0.3)
        stopped = (feats[:, i["is_stopped"]] > 0) | (speed < self.MIN_SPEED)
        moving_pred = dist / np.maximum(speed, self.MIN_SPEED)
        stopped_pred = dist / resume + self.STOP_PENALTY_S
        return np.where(stopped, stopped_pred, moving_pred)


class AIController:
    """Random Forest prediction of remaining crossing time."""
    name = "ai"
    adaptive = True

    def __init__(self, model):
        self.model = model

    def predict_batch(self, feats: np.ndarray) -> np.ndarray:
        return np.maximum(self.model.predict(feats), 0.0)


# ---------------------------------------------------- protection timer ---
class ProtectionTimer:
    """Allocates and extends pedestrian protection time.

    * start: protection = prediction + margin (or the fixed 20 s)
    * every 1 s: if the protection still left is shorter than the new
      prediction, extend it to now + prediction + margin
    * protection that has been allocated is never shortened
    """

    def __init__(self, margin: float, fixed: float | None = None):
        self.margin = margin
        self.fixed = fixed
        self.end = None
        self.initial = None
        self.extensions = 0

    def start(self, prediction: float) -> float:
        self.end = self.fixed if self.fixed is not None else prediction + self.margin
        self.initial = self.end
        return self.end

    def update(self, t: float, prediction: float) -> bool:
        if self.fixed is not None or prediction is None or np.isnan(prediction):
            return False
        if self.end - t < prediction:
            self.end = max(self.end, t + prediction + self.margin)   # never shorten
            self.extensions += 1
            return True
        return False

    def remaining(self, t: float) -> float:
        return max(self.end - t, 0.0)


def make_timer(controller, traffic: str, base_margin=C.BASE_MARGIN_S,
               low_extra=C.LOW_TRAFFIC_EXTRA_S) -> ProtectionTimer:
    if not controller.adaptive:
        return ProtectionTimer(0.0, fixed=C.FIXED_PROTECTION_S)
    return ProtectionTimer(C.margin_for(traffic, base_margin, low_extra))
