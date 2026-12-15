"""Does the conclusion depend on assumptions we could not back with data?

    python -m g31sim.sensitivity          (run after g31sim.model)

The stop model (how often pedestrians stop, and whether past stops predict
future ones) has no field data behind it.  For each alternative assumption we

  (a) regenerate 1,000 training sessions under that assumption, retrain the
      Random Forest and test on 1,000 new sessions from the same assumption
      -> "would the AI still win if the world worked this way?"
  (b) apply the *main* model (trained on our base assumption) to that world
      -> "what if our assumption is wrong and we deploy anyway?"

Variants
  base          the assumptions used everywhere else
  memoryless    no history dependence at all; per-type stop rates rescaled so
                each type still stops as often per crossing as in base
  stops x0.5    half as many stops (history dependence kept)
  stops x2      twice as many stops
  no stops      pedestrians never stop (only speed variation remains)

Equal-buffer check: is the AI just "adding a bit of time"?  The rule-based
prediction plus a constant buffer (0.5-1.5 s) is compared with the AI at a
similar amount of unnecessary red time.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from . import config as C
from .control import AIController, FixedTimeController, RuleBasedController
from .experiments import run
from .model import DATA_SEED, OUT, load_model, train
from .pedestrians import generate_sessions

EVAL_SEED = 4242


def stops_per_type(sessions):
    out = {}
    for t in C.PEDESTRIAN_TYPES:
        ss = [s for s in sessions if s.ped_type == t]
        out[t] = float(np.mean([np.sum(np.diff(s.stopped.astype(int)) == 1) for s in ss]))
    return out


def memoryless_factors(n=4000, seed=99):
    """Per-type stop multipliers so memoryless stops/crossing == base."""
    target = stops_per_type(generate_sessions(n, seed))
    f = {t: 1.0 for t in target}
    for _ in range(3):                       # fixed-point refinement
        got = stops_per_type(generate_sessions(n, seed, history=False, stop_multiplier=f))
        f = {t: f[t] * target[t] / max(got[t], 1e-6) for t in f}
    got = stops_per_type(generate_sessions(n, seed, history=False, stop_multiplier=f))
    return f, target, got


class RulePlusBuffer(RuleBasedController):
    def __init__(self, buffer_s):
        self.buffer = buffer_s
        self.name = f"rule+{buffer_s:g}s"

    def predict_batch(self, feats):
        return super().predict_batch(feats) + self.buffer


def equal_buffer_check(base_model):
    from .experiments import EVAL_SEED as MAIN_SEED
    sessions = generate_sessions(C.N_SESSIONS, MAIN_SEED, start_id=100_000)
    ctrls = [RuleBasedController(), AIController(base_model)] + \
        [RulePlusBuffer(b) for b in (0.5, 0.7, 1.0, 1.5)]
    df = pd.concat([run(sessions, ctrls, tr, seed=i) for i, tr in enumerate(("low", "high"))])
    g = df.groupby(["traffic", "system"], sort=False)
    out = pd.DataFrame({
        "initial_insufficient_pct": g.initial_insufficient.mean() * 100,
        "limited_mobility_insufficient_pct": g.apply(
            lambda d: 100 * d[d.ped_type == "limited_mobility"].initial_insufficient.mean(),
            include_groups=False),
        "unnecessary_ext_s": g.unnecessary_s.mean(),
    }).round(2)
    out.to_csv(OUT / "results_equal_buffer.csv")
    print("\nEqual-buffer check (same sessions as the main comparison)\n", out.to_string())


def main():
    base_model = load_model()
    params = json.loads((OUT / "model_metrics.json").read_text())["best_params"]

    f, target, got = memoryless_factors()
    print("memoryless stop multipliers:", {k: round(v, 2) for k, v in f.items()})
    print("  stops/crossing base      :", {k: round(v, 3) for k, v in target.items()})
    print("  stops/crossing memoryless:", {k: round(v, 3) for k, v in got.items()})

    variants = {
        "base": {},
        "memoryless": dict(history=False, stop_multiplier=f),
        "stops x0.5": dict(stop_multiplier=0.5),
        "stops x2": dict(stop_multiplier=2.0),
        "no stops": dict(stop_multiplier=0.0),
    }
    rows = []
    for name, kw in variants.items():
        print(f"\n== {name}")
        if name == "base":
            model = base_model
        else:
            model, _, m = train(seed=DATA_SEED, gen_kwargs=kw, params=params, save=False, verbose=False)
            print(f"   retrained: test MAE AI {m['test']['every_1s']['ai']['mae']:.2f} s, "
                  f"rule {m['test']['every_1s']['rule']['mae']:.2f} s")
        sessions = generate_sessions(C.N_SESSIONS, EVAL_SEED, start_id=500_000, **kw)
        systems = [FixedTimeController(), RuleBasedController(), AIController(model)]
        if name != "base":
            mis = AIController(base_model); mis.name = "ai_base_model"
            systems.append(mis)
        df = pd.concat([run(sessions, systems, tr, seed=i) for i, tr in enumerate(("low", "high"))])
        df.insert(0, "variant", name)
        rows.append(df)

    all_df = pd.concat(rows, ignore_index=True)
    all_df.to_csv(OUT / "results_sensitivity_per_session.csv", index=False)
    g = all_df.groupby(["variant", "traffic", "system"], sort=False)
    summ = pd.DataFrame({
        "initial_insufficient_pct": g.initial_insufficient.mean() * 100,
        "limited_mobility_insufficient_pct": g.apply(
            lambda d: 100 * d[d.ped_type == "limited_mobility"].initial_insufficient.mean(),
            include_groups=False),
        "pred_MAE_s": g.pred_mae.mean(),
        "unnecessary_ext_s": g.unnecessary_s.mean(),
        "overrides_pct": g.override.mean() * 100,
    }).round(2)
    summ.to_csv(OUT / "results_sensitivity_summary.csv")
    (OUT / "sensitivity_memoryless_calibration.json").write_text(json.dumps(
        {"multipliers": f, "stops_per_crossing_base": target, "stops_per_crossing_memoryless": got}, indent=2))
    print("\n", summ.to_string())

    equal_buffer_check(base_model)

    from .plots import sensitivity_plot
    sensitivity_plot(all_df)
    print(f"\nwritten to {OUT}")


if __name__ == "__main__":
    main()
