"""Vehicles approaching from one direction (no ML; schedule-based arrivals)."""
from __future__ import annotations

import numpy as np

from . import config as C


def classify(queue_len: int) -> str:
    """Traffic condition is decided from the queue when the crossing starts."""
    return "high" if queue_len >= C.HIGH_TRAFFIC_QUEUE else "low"


def initial_queue(traffic: str, rng) -> int:
    """High Traffic experiments start with at least 20 waiting vehicles."""
    return int(rng.integers(20, 31)) if traffic == "high" else int(rng.integers(2, 15))


def arrival_mean(traffic: str) -> float:
    return C.HIGH_ARRIVAL_MEAN_S if traffic == "high" else C.LOW_ARRIVAL_MEAN_S


def arrival_schedule(traffic: str, duration: float, rng) -> np.ndarray:
    """Predefined (Poisson) arrival times within [0, duration)."""
    mean = arrival_mean(traffic)
    times, t = [], rng.exponential(mean)
    while t < duration:
        times.append(t)
        t += rng.exponential(mean)
    return np.array(times)


def vehicle_delay(queue0: int, arrivals: np.ndarray, red_s: float) -> tuple[int, float]:
    """Vehicles held and total vehicle-seconds of delay caused by a red of red_s.

    Vehicles already waiting wait the whole red; vehicles arriving during the
    red wait from arrival until it ends.  (Simple, deliberately — vehicles are
    only here to set the traffic condition and show the cost of long reds.)
    """
    during = arrivals[arrivals < red_s]
    return queue0 + len(during), queue0 * red_s + float(np.sum(red_s - during))


class VehicleQueue:
    """Live queue for the visual demo."""

    def __init__(self, traffic: str, rng):
        self.rng = rng
        self.traffic = traffic
        self.queue = initial_queue(traffic, rng)
        self.next_arrival = rng.exponential(arrival_mean(traffic))
        self.discharge_timer = 0.0
        self.passed = 0

    def set_traffic(self, traffic: str):
        self.traffic = traffic

    def step(self, dt: float, vehicle_green: bool):
        self.next_arrival -= dt
        while self.next_arrival <= 0:
            self.queue += 1
            self.next_arrival += self.rng.exponential(arrival_mean(self.traffic))
        if vehicle_green and self.queue > 0:
            self.discharge_timer += dt
            if self.discharge_timer >= C.SATURATION_HEADWAY_S:
                self.discharge_timer -= C.SATURATION_HEADWAY_S
                self.queue -= 1
                self.passed += 1
        else:
            self.discharge_timer = 0.0
