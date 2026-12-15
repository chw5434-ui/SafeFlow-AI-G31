"""Traffic-signal state machine shared by the simulation and the LED hardware.

Sequence for one pedestrian phase:

    VEH_GREEN --(pedestrian waiting)--> VEH_YELLOW (3 s) --> ALL_RED (1 s)
      --> PED_WALK (protection time, extendable, safety override)
      --> ALL_RED (1 s) --> VEH_GREEN

Interlock: the pedestrian green and the vehicle green are never on together.
"""
from __future__ import annotations

from . import config as C

VEH_GREEN, VEH_YELLOW, ALL_RED_IN, PED_WALK, ALL_RED_OUT = (
    "VEH_GREEN", "VEH_YELLOW", "ALL_RED_IN", "PED_WALK", "ALL_RED_OUT")

# One-character codes sent to the Arduino (see arduino/g31_traffic_light.ino)
STATE_CODE = {VEH_GREEN: "G", VEH_YELLOW: "Y", ALL_RED_IN: "R", PED_WALK: "W", ALL_RED_OUT: "R"}

LEDS = {
    #             veh_red veh_yellow veh_green ped_red ped_green
    VEH_GREEN:   (0, 0, 1, 1, 0),
    VEH_YELLOW:  (0, 1, 0, 1, 0),
    ALL_RED_IN:  (1, 0, 0, 1, 0),
    PED_WALK:    (1, 0, 0, 0, 1),
    ALL_RED_OUT: (1, 0, 0, 1, 0),
}
LED_NAMES = ("veh_red", "veh_yellow", "veh_green", "ped_red", "ped_green")


def leds(state: str) -> dict:
    vals = dict(zip(LED_NAMES, LEDS[state]))
    assert not (vals["veh_green"] and vals["ped_green"]), "interlock violated"
    return vals


class SignalFSM:
    def __init__(self):
        self.state = VEH_GREEN
        self.timer = 0.0           # time spent in the current state
        self.veh_green_time = 0.0

    def _go(self, state):
        self.state, self.timer = state, 0.0

    def step(self, dt: float, ped_waiting: bool, walk_may_end: bool) -> str | None:
        """Advance; returns the name of an event if one happened.

        walk_may_end: True when protection time is over AND the pedestrian has
        finished (safety override keeps PED_WALK while they are still crossing).
        """
        self.timer += dt
        s = self.state
        if s == VEH_GREEN:
            self.veh_green_time += dt
            if ped_waiting and self.timer >= C.MIN_VEHICLE_GREEN_S:
                self._go(VEH_YELLOW); return "yellow"
        elif s == VEH_YELLOW and self.timer >= C.YELLOW_S:
            self._go(ALL_RED_IN); return "all_red"
        elif s == ALL_RED_IN and self.timer >= C.ALL_RED_S:
            self._go(PED_WALK); return "walk"
        elif s == PED_WALK and walk_may_end:
            self._go(ALL_RED_OUT); return "walk_end"
        elif s == ALL_RED_OUT and self.timer >= C.ALL_RED_S:
            self._go(VEH_GREEN); return "veh_green"
        return None

    @property
    def leds(self) -> dict:
        return leds(self.state)

    @property
    def code(self) -> str:
        return STATE_CODE[self.state]
