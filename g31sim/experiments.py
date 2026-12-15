"""Compare Fixed-Time, Rule-Based and AI-Based control (scope doc §4).

    python -m g31sim.experiments            # all experiments -> outputs/
    python -m g31sim.experiments --quick    # fewer sessions, for a fast check

Every system sees exactly the same pedestrian trajectories and the same
vehicle arrival schedules.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import config as C
from .control import AIController, FixedTimeController, RuleBasedController, make_timer
from .features import FEATURES, FeatureTracker, observe
from .model import OUT, load_model
from .pedestrians import generate_sessions
from .traffic import arrival_schedule, classify, initial_queue, vehicle_delay

EVAL_SEED = 777       # independent of the training data seed
STEPS_PER_PRED = int(round(C.PREDICT_EVERY_S / C.DT))


def decision_features(session, noise_sd=0.0):
    """Features at t = 0, 1, 2, ... s (the controller decision points)."""
    v_full, x_obs = observe(session, noise_sd)
    n_app = len(session.approach_v)
    tr = FeatureTracker(v_full[:n_app], session.length)
    rows, times = [], []
    for i in range(session.n_steps):
        t = float(session.t[i])
        if t >= session.crossing_time:
            break
        f = tr.step(float(v_full[n_app + i]), float(x_obs[i]), t)
        if i % STEPS_PER_PRED == 0:
            rows.append([f[k] for k in FEATURES]); times.append(t)
    return np.array(rows), np.array(times)


def run(sessions, controllers, traffic, noise_sd=0.0, base_margin=C.BASE_MARGIN_S,
        low_extra=C.LOW_TRAFFIC_EXTRA_S, seed=0):
    """Simulate every session under every controller. Returns one row per (session, system)."""
    feats = [decision_features(s, noise_sd) for s in sessions]
    rng = np.random.default_rng(seed)
    q0s = [initial_queue(traffic, rng) for _ in sessions]
    arrs = [arrival_schedule(traffic, C.MAX_SESSION_S, rng) for _ in sessions]
    records = []
    for ctrl in controllers:
        allX = np.vstack([X for X, _ in feats])
        allP = ctrl.predict_batch(allX)
        offs = np.cumsum([0] + [len(X) for X, _ in feats])
        for k, s in enumerate(sessions):
            X, times = feats[k]
            preds = allP[offs[k]:offs[k + 1]]
            cond = classify(q0s[k])                  # decided at crossing start
            timer = make_timer(ctrl, cond, base_margin, low_extra)
            timer.start(preds[0])
            for t, p in zip(times[1:], preds[1:]):
                timer.update(t, p)
            actual = s.crossing_time
            red = max(timer.end, actual)
            held, delay = vehicle_delay(q0s[k], arrs[k], red)
            true_rem = actual - times
            err = preds - true_rem
            records.append(dict(
                system=ctrl.name, traffic=cond, session_id=s.session_id, ped_type=s.ped_type,
                actual_s=actual, initial_alloc_s=timer.initial, final_alloc_s=timer.end,
                initial_insufficient=timer.initial < actual,
                extensions=timer.extensions,
                override=timer.end < actual, override_s=max(actual - timer.end, 0.0),
                unnecessary_s=max(timer.end - actual, 0.0),
                pred_mae=float(np.nanmean(np.abs(err))) if ctrl.adaptive else np.nan,
                pred_bias=float(np.nanmean(err)) if ctrl.adaptive else np.nan,
                initial_pred_err=float(err[0]) if ctrl.adaptive else np.nan,
                veh_red_s=red, veh_held=held, veh_delay_s=delay,
            ))
    return pd.DataFrame(records)


def summarise(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(["traffic", "system"], sort=False)
    out = pd.DataFrame({
        "sessions": g.size(),
        "initial_insufficient_%": g.initial_insufficient.mean() * 100,
        "pred_MAE_s": g.pred_mae.mean(),
        "initial_pred_bias_s": g.initial_pred_err.mean(),
        "unnecessary_ext_s": g.unnecessary_s.mean(),
        "extensions_per_crossing": g.extensions.mean(),
        "overrides_%": g.override.mean() * 100,
        "override_s_mean": g.override_s.mean(),
        "veh_red_s": g.veh_red_s.mean(),
        "veh_delay_s_per_vehicle": g.veh_delay_s.sum() / g.veh_held.sum(),
    })
    return out.round(3)


def main(n_eval=1000, quick=False):
    model = load_model()
    systems = [FixedTimeController(), RuleBasedController(), AIController(model)]
    if quick:
        n_eval = 200
    OUT.mkdir(exist_ok=True)
    results = {}

    def both(sessions, label, **kw):
        df = pd.concat([run(sessions, systems, tr, seed=i, **kw)
                        for i, tr in enumerate(("low", "high"))], ignore_index=True)
        df.insert(0, "experiment", label)
        return df

    base = generate_sessions(n_eval, EVAL_SEED, start_id=100_000)
    print(f"[1/5] main comparison on {n_eval} unseen sessions x 2 traffic conditions")
    main_df = both(base, "main")
    main_df.to_csv(OUT / "results_main_per_session.csv", index=False)
    main_sum = summarise(main_df)
    main_sum.to_csv(OUT / "results_main_summary.csv")
    results["main"] = main_sum
    print(main_sum.to_string(), "\n")
    by_type = (main_df.groupby(["traffic", "system", "ped_type"], sort=False)
               .agg(sessions=("session_id", "size"),
                    initial_insufficient_pct=("initial_insufficient", lambda x: 100 * x.mean()),
                    pred_MAE_s=("pred_mae", "mean"),
                    unnecessary_ext_s=("unnecessary_s", "mean"),
                    overrides_pct=("override", lambda x: 100 * x.mean())).round(2))
    by_type.to_csv(OUT / "results_main_by_type.csv")
    print(by_type["initial_insufficient_pct"].unstack().to_string(), "\n")

    rows = []
    n_r = max(n_eval // 2, 100)
    print("[2/5] unexpected stops / irregular speed")
    s = generate_sessions(n_r, EVAL_SEED + 1, start_id=200_000, forced_stops=2, irregularity=2.0)
    rows.append(both(s, "stops+irregular"))

    print("[3/5] walking speeds outside the training range")
    rng = np.random.default_rng(EVAL_SEED + 2)
    slow = [generate_sessions(1, EVAL_SEED + 10 + i, start_id=300_000 + i,
                              ped_type="limited_mobility",
                              speed_override=float(rng.uniform(0.30, 0.44)))[0] for i in range(n_r // 2)]
    fast = [generate_sessions(1, EVAL_SEED + 5000 + i, start_id=310_000 + i, ped_type="adult",
                              speed_override=float(rng.uniform(2.05, 2.50)))[0] for i in range(n_r // 2)]
    rows += [both(slow, "very slow (0.30-0.44 m/s)"), both(fast, "very fast (2.05-2.50 m/s)")]

    print("[4/5] measurement noise on speed / position")
    for sd in (0.05, 0.10, 0.20):
        rows.append(both(base[:n_r], f"noise sd={sd:.2f} m/s", noise_sd=sd))

    print("[5/5] safety margin 3 / 5 / 10 s (same margin in both traffic conditions)")
    for m in (3.0, 5.0, 10.0):
        rows.append(both(base[:n_r], f"margin={m:.0f}s", base_margin=m, low_extra=0.0))

    rob = pd.concat(rows, ignore_index=True)
    rob.to_csv(OUT / "results_robustness_per_session.csv", index=False)
    rob_sum = (rob.groupby(["experiment", "traffic", "system"], sort=False)
               .agg(sessions=("session_id", "size"),
                    initial_insufficient_pct=("initial_insufficient", lambda x: 100 * x.mean()),
                    pred_MAE_s=("pred_mae", "mean"),
                    overrides_pct=("override", lambda x: 100 * x.mean()),
                    unnecessary_ext_s=("unnecessary_s", "mean"),
                    extensions=("extensions", "mean")).round(3))
    rob_sum.to_csv(OUT / "results_robustness_summary.csv")
    print(rob_sum.to_string())

    from .plots import make_plots
    make_plots(main_df, rob)
    print(f"\nTables and figures written to {OUT}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sessions", type=int, default=1000, help="evaluation sessions")
    ap.add_argument("--quick", action="store_true")
    a = ap.parse_args()
    main(a.sessions, a.quick)
