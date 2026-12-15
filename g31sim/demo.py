"""Live visual simulation of the intersection (and the physical LEDs).

    python -m g31sim.demo                         # AI control, traffic alternates
    python -m g31sim.demo --controller rule       # rule-based / fixed for comparison
    python -m g31sim.demo --traffic high
    python -m g31sim.demo --arduino COM3          # also drive the LED traffic light
    python -m g31sim.demo --save demo.gif --duration 90   # record a clip (no window)

One pedestrian at a time crosses a 10 m crosswalk; vehicles queue from one
direction.  The AI re-predicts the remaining crossing time every second and the
signal is extended if the protection left is not enough.
"""
from __future__ import annotations

import argparse
import time

import numpy as np

from . import config as C
from .control import AIController, FixedTimeController, RuleBasedController, make_timer
from .features import FEATURES, FeatureTracker
from .hardware import open_lights
from .pedestrians import generate_session
from .signal_fsm import PED_WALK, VEH_GREEN, SignalFSM
from .traffic import VehicleQueue, classify, initial_queue

L = C.CROSSWALK_LENGTH_M


class World:
    """Headless simulation state, advanced in 0.1 s steps."""

    def __init__(self, controller, traffic_mode="alternate", seed=7, lights=None):
        self.rng = np.random.default_rng(seed)
        self.ctrl = controller
        self.traffic_mode = traffic_mode
        self.n_ped = 0
        first = "low" if traffic_mode in ("low", "alternate") else "high"
        self.queue = VehicleQueue(first, self.rng)
        self.fsm = SignalFSM()
        self.lights = lights
        self.t = 0.0
        self.log = []                        # finished crossings
        self._new_pedestrian()

    # ------------------------------------------------------------------
    def _new_pedestrian(self):
        self.n_ped += 1
        if self.traffic_mode == "alternate":
            tr = "low" if self.n_ped % 2 == 1 else "high"
            if tr != self.queue.traffic:
                self.queue.set_traffic(tr)
                if tr == "high":             # High Traffic tests start with >= 20 waiting
                    self.queue.queue = max(self.queue.queue, initial_queue("high", self.rng))
        self.ped = generate_session(self.n_ped, self.rng)
        self.wait_from = self.t + self.rng.uniform(2, 6)   # arrives at curb soon
        self.crossing = False
        self.i = 0
        self.tracker = None
        self.timer = None
        self.pred_hist = []                  # (t_rel, predicted, protection_left, true)
        self.override_active = False
        self.override_count = 0
        self.cond = None
        self.last_pred = None
        self.t_rel = 0.0

    @property
    def ped_waiting(self):
        return self.t >= self.wait_from and not self.crossing

    def _predict(self, feats):
        X = np.array([[feats[k] for k in FEATURES]])
        p = self.ctrl.predict_batch(X)[0]
        return None if np.isnan(p) else float(p)

    def step(self):
        dt = C.DT
        walking = self.fsm.state == PED_WALK and self.timer is not None
        ped_done = walking and self.t_rel >= self.ped.crossing_time
        walk_may_end = False
        if walking:
            prot_over = self.t_rel >= self.timer.end
            walk_may_end = prot_over and ped_done
            was = self.override_active
            self.override_active = prot_over and not ped_done
            if self.override_active and not was:
                self.override_count += 1

        ev = self.fsm.step(dt, self.ped_waiting, walk_may_end)
        self.queue.step(dt, self.fsm.state == VEH_GREEN)

        if ev == "walk":                     # pedestrian steps onto the crosswalk
            self.crossing, self.i, self.t_rel = True, 0, 0.0
            self.cond = classify(self.queue.queue)     # fixed for this crossing
            self.tracker = FeatureTracker(self.ped.approach_v, L)
            self.timer = make_timer(self.ctrl, self.cond)
        elif ev == "walk_end":
            self.override_active = False
            self.log.append(dict(type=self.ped.ped_type, traffic=self.cond,
                                 actual=self.ped.crossing_time, initial=self.timer.initial,
                                 final=self.timer.end, ext=self.timer.extensions,
                                 insufficient=self.timer.initial < self.ped.crossing_time,
                                 override=self.override_count > 0))
        elif ev == "veh_green":
            self._new_pedestrian()

        if self.fsm.state == PED_WALK and self.timer is not None:
            if self.t_rel < self.ped.crossing_time and self.i < self.ped.n_steps:
                k = self.i
                f = self.tracker.step(float(self.ped.v[k]), float(self.ped.x[k]), self.t_rel)
                if k % int(round(C.PREDICT_EVERY_S / dt)) == 0:
                    p = self._predict(f)
                    self.last_pred = p
                    if k == 0:
                        self.timer.start(p if p is not None else 0.0)
                    else:
                        self.timer.update(self.t_rel, p)
                    self.pred_hist.append((self.t_rel, p, self.timer.remaining(self.t_rel),
                                           self.ped.crossing_time - self.t_rel))
                self.i += 1
            self.t_rel = round(self.t_rel + dt, 10)

        if self.lights is not None:
            self.lights.send(self.fsm.code)
        self.t += dt

    @property
    def ped_pos(self):
        """(x along crosswalk, y) for drawing; y < 0 means waiting at curb."""
        if not self.crossing:
            return None if self.t < self.wait_from else -0.6
        return float(self.ped.x[min(self.i, self.ped.n_steps - 1)]) if self.i > 0 else 0.0


# ======================================================================
def run_visual(world: World, speed=1.0, save=None, duration=120.0, fps=10):
    import matplotlib
    if save:
        matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation
    from matplotlib.patches import Circle, Rectangle

    fig = plt.figure(figsize=(12, 6.4), dpi=100)
    fig.patch.set_facecolor("white")
    ax = fig.add_axes([0.02, 0.05, 0.58, 0.9])
    axp = fig.add_axes([0.66, 0.12, 0.32, 0.36])
    axt = fig.add_axes([0.64, 0.55, 0.35, 0.42]); axt.axis("off")

    # ---- static scene: road runs left->right, crosswalk is vertical -----
    ax.set_xlim(-32, 12); ax.set_ylim(-4, L + 4); ax.set_aspect("equal"); ax.axis("off")
    ax.add_patch(Rectangle((-32, 0), 44, L, color="#4a4a4a"))
    ax.add_patch(Rectangle((-32, -4), 44, 4, color="#cfcfcf"))
    ax.add_patch(Rectangle((-32, L), 44, 4, color="#cfcfcf"))
    for k in range(10):                                  # zebra stripes
        ax.add_patch(Rectangle((-1.5, k * 1.0 + 0.15), 3, 0.6, color="white", alpha=0.9))
    ax.plot([-2.2, -2.2], [0, L / 2], color="white", lw=3)           # stop line
    ax.plot([-32, 12], [L / 2, L / 2], color="#e8c547", lw=1.5, ls=(0, (6, 6)))
    ax.text(0, -3.4, "crosswalk 10 m", ha="center", fontsize=9, color="#333")

    # signal heads
    veh_lamps = [Circle((-4.5, -1.2 - 0.9 * j), 0.38, ec="black", lw=0.8) for j in range(3)]
    for c in veh_lamps: ax.add_patch(c)
    ax.add_patch(Rectangle((-5.0, -3.35), 1.0, 2.6, fill=False, ec="black", lw=0.8))
    ped_lamps = [Circle((3.6, L + 1.6 - 1.0 * j), 0.42, ec="black", lw=0.8) for j in range(2)]
    for c in ped_lamps: ax.add_patch(c)
    ax.text(4.4, L + 1.1, "ped", fontsize=8, va="center")
    ax.text(-5.3, -2.1, "veh", fontsize=8, va="center", ha="right")
    ped_dot = Circle((0, -1), 0.45, color="#f47230", zorder=5); ax.add_patch(ped_dot)
    cars = [Rectangle((0, 0), 1.6, 1.0, color="#257de0", zorder=4) for _ in range(14)]
    for c in cars: ax.add_patch(c)
    qtext = ax.text(-31, L / 4, "", color="white", fontsize=9, va="center")
    banner = ax.text(0, L + 3.2, "", ha="center", fontsize=11, weight="bold")

    info = axt.text(0, 1, "", va="top", family="monospace", fontsize=9)
    axp.set_title("Remaining time (s) — current pedestrian", fontsize=9, loc="left")
    l_pred, = axp.plot([], [], "-o", ms=3, color="#00b894", label="predicted remaining")
    l_prot, = axp.plot([], [], "-", color="#257de0", label="protection left")
    l_true, = axp.plot([], [], "--", color="#999", label="actual remaining (hidden)")
    axp.legend(fontsize=7, frameon=False, loc="upper right")
    axp.set_xlabel("time since WALK (s)", fontsize=8); axp.tick_params(labelsize=7)
    for s in ("top", "right"): axp.spines[s].set_visible(False)

    steps_per_frame = max(1, int(round(speed / (C.DT * fps))))

    def draw(_):
        for _ in range(steps_per_frame):
            world.step()
        led = world.fsm.leds
        for c, on, col in zip(veh_lamps, (led["veh_red"], led["veh_yellow"], led["veh_green"]),
                              ("#ec4647", "#f2a600", "#0aac23")):
            c.set_facecolor(col if on else "#2b2b2b")
        for c, on, col in zip(ped_lamps, (led["ped_red"], led["ped_green"]), ("#ec4647", "#0aac23")):
            c.set_facecolor(col if on else "#2b2b2b")

        pos = world.ped_pos
        if pos is None:
            ped_dot.set_visible(False)
        else:
            ped_dot.set_visible(True); ped_dot.center = (0, pos)
            stopped = world.crossing and world.ped.stopped[min(world.i, world.ped.n_steps - 1)]
            ped_dot.set_color("#ec4647" if stopped else "#f47230")

        q = world.queue.queue
        for j, c in enumerate(cars):
            c.set_visible(j < q)
            c.set_xy((-4.2 - j * 2.0, 0.6))
        qtext.set_text(f"{q} vehicles waiting" if q else "")

        st = world.fsm.state
        if world.override_active:
            banner.set_text("SAFETY OVERRIDE — pedestrian still crossing"); banner.set_color("#ec4647")
        elif st == PED_WALK:
            banner.set_text("WALK — vehicles held"); banner.set_color("#0a7d1e")
        else:
            banner.set_text(st.replace("_", " ")); banner.set_color("#333")

        tm = world.timer
        lines = [f"controller : {world.ctrl.name.upper()}",
                 f"sim time   : {world.t:6.1f} s",
                 f"signal     : {st}",
                 f"pedestrian : #{world.n_ped} {world.ped.ped_type}"]
        if world.crossing and tm is not None:
            ped_done = world.t_rel >= world.ped.crossing_time
            lines += [f"traffic    : {world.cond.upper()} (margin {tm.margin:.0f} s)" if tm.fixed is None
                      else f"traffic    : {world.cond.upper()} (fixed {tm.fixed:.0f} s)",
                      f"position   : {world.ped_pos:5.1f} / {L:.0f} m" + ("  done" if ped_done else ""),
                      f"speed      : {world.ped.v[min(world.i, world.ped.n_steps-1)]:5.2f} m/s",
                      f"prediction : {world.last_pred:5.1f} s" if world.last_pred is not None else "prediction :   n/a",
                      f"initial    : {tm.initial:5.1f} s allocated",
                      f"protection : {tm.remaining(world.t_rel):5.1f} s left",
                      f"extensions : {tm.extensions}"]
        else:
            lines.append(f"waiting at curb" if world.ped_waiting else "")
        if world.log:
            n = len(world.log)
            lines += ["", f"finished   : {n} crossings",
                      f"insufficient initial : {sum(r['insufficient'] for r in world.log)}",
                      f"safety overrides     : {sum(r['override'] for r in world.log)}"]
        info.set_text("\n".join(lines))

        if world.pred_hist:
            h = np.array([(a, np.nan if b is None else b, c, d) for a, b, c, d in world.pred_hist])
            l_pred.set_data(h[:, 0], h[:, 1]); l_prot.set_data(h[:, 0], h[:, 2]); l_true.set_data(h[:, 0], h[:, 3])
            axp.set_xlim(0, max(10, h[-1, 0] + 2)); axp.set_ylim(0, np.nanmax(h[:, 1:]) * 1.15 + 1)
        else:
            for l in (l_pred, l_prot, l_true): l.set_data([], [])
        return []

    anim = FuncAnimation(fig, draw, frames=int(duration * fps / speed) if save else None,
                         interval=1000 / fps, blit=False, cache_frame_data=False)
    if save:
        writer = "pillow" if save.endswith(".gif") else "ffmpeg"
        anim.save(save, writer=writer, fps=fps)
        print(f"saved {save}")
    else:
        plt.show()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--controller", choices=["ai", "rule", "fixed"], default="ai")
    ap.add_argument("--traffic", choices=["low", "high", "alternate"], default="alternate")
    ap.add_argument("--arduino", metavar="PORT", help="serial port of the Arduino (e.g. COM3)")
    ap.add_argument("--speed", type=float, default=1.0, help="simulation speed-up (1 = real time)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--save", help="write an animation (.gif or .mp4) instead of opening a window")
    ap.add_argument("--duration", type=float, default=120, help="simulated seconds to record with --save")
    ap.add_argument("--headless", action="store_true", help="no graphics; print LED changes only")
    a = ap.parse_args()

    if a.controller == "ai":
        from .model import load_model
        m = load_model(); m.n_jobs = 1          # single predictions: faster without threads
        ctrl = AIController(m)
    else:
        ctrl = RuleBasedController() if a.controller == "rule" else FixedTimeController()

    lights = open_lights(a.arduino, verbose=a.headless or bool(a.arduino))
    world = World(ctrl, a.traffic, a.seed, lights)
    try:
        if a.headless:
            n_steps = int(a.duration / C.DT)
            for _ in range(n_steps):
                t0 = time.monotonic()
                world.step()
                if a.speed > 0 and a.arduino:
                    time.sleep(max(0.0, C.DT / a.speed - (time.monotonic() - t0)))
            for r in world.log:
                print(r)
        else:
            run_visual(world, a.speed, a.save, a.duration)
    finally:
        lights.close()


if __name__ == "__main__":
    main()
