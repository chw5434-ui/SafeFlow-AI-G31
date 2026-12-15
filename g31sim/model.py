"""Generate the 1,000-session dataset and train the Random Forest model.

    python -m g31sim.model            # generate data, tune on validation, test
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

from . import config as C
from .control import RuleBasedController
from .features import FEATURES, build_dataset
from .pedestrians import generate_sessions

OUT = Path(__file__).resolve().parent.parent / "outputs"
DATA_SEED = 2026


def split_sessions(sessions, seed=0):
    rng = np.random.default_rng(seed)
    idx = rng.permutation(len(sessions))
    n_tr = int(C.SPLIT[0] * len(sessions))
    n_va = int(C.SPLIT[1] * len(sessions))
    pick = lambda ids: [sessions[i] for i in ids]
    return pick(idx[:n_tr]), pick(idx[n_tr:n_tr + n_va]), pick(idx[n_tr + n_va:])


def errors(pred, true):
    e = pred - true
    return dict(mae=float(np.mean(np.abs(e))), rmse=float(np.sqrt(np.mean(e ** 2))),
                bias=float(np.mean(e)), under_rate=float(np.mean(e < 0)))


def evaluate(model, df: pd.DataFrame) -> dict:
    """Errors of AI and rule-based on every 1 s decision point and at t = 0."""
    at_1s = df[np.isclose(df.elapsed % 1.0, 0) | np.isclose(df.elapsed % 1.0, 1.0)]
    at_0 = df[df.elapsed == 0]
    rule = RuleBasedController()
    out = {}
    for name, d in [("every_1s", at_1s), ("initial_t0", at_0)]:
        X, y = d[FEATURES].to_numpy(), d.target_remaining.to_numpy()
        out[name] = {"ai": errors(model.predict(X), y),
                     "rule": errors(rule.predict_batch(X), y), "n": int(len(d))}
    by_type = {}
    for t, d in at_1s.groupby("ped_type"):
        X, y = d[FEATURES].to_numpy(), d.target_remaining.to_numpy()
        by_type[t] = {"ai_mae": errors(model.predict(X), y)["mae"],
                      "rule_mae": errors(rule.predict_batch(X), y)["mae"]}
    out["every_1s_by_type"] = by_type
    return out


def train(n_sessions=C.N_SESSIONS, seed=DATA_SEED, quick=False, verbose=True,
          gen_kwargs=None, params=None, save=True):
    """Generate data and train.  gen_kwargs go to the pedestrian generator
    (used by the sensitivity study); params skips tuning; save=False keeps
    the main model / dataset files untouched."""
    OUT.mkdir(exist_ok=True)
    t0 = time.time()
    sessions = generate_sessions(n_sessions, seed, **(gen_kwargs or {}))
    tr, va, te = split_sessions(sessions)
    df_tr, df_va, df_te = build_dataset(tr), build_dataset(va), build_dataset(te)
    if verbose:
        print(f"sessions: train {len(tr)} / val {len(va)} / test {len(te)}; "
              f"rows: {len(df_tr)} / {len(df_va)} / {len(df_te)}  ({time.time()-t0:.1f}s)")

    grid = [dict(max_depth=d, min_samples_leaf=l) for d in (12, 20) for l in (5, 20)]
    if quick:
        grid = grid[:1]
    if params is not None:
        grid = [params]
    best, best_mae = None, np.inf
    for g in (grid if len(grid) > 1 else []):
        m = RandomForestRegressor(n_estimators=60, max_samples=0.5, n_jobs=-1,
                                  random_state=0, **g)
        m.fit(df_tr[FEATURES].to_numpy(), df_tr.target_remaining.to_numpy())
        mae = float(np.mean(np.abs(m.predict(df_va[FEATURES].to_numpy()) - df_va.target_remaining.to_numpy())))
        if verbose:
            print(f"  val MAE {mae:.3f} s  for {g}")
        if mae < best_mae:
            best, best_mae = g, mae
    if best is None:
        best, best_mae = grid[0], float("nan")

    model = RandomForestRegressor(n_estimators=150 if not quick else 60, max_samples=0.5,
                                  n_jobs=-1, random_state=0, **best)
    df_fit = pd.concat([df_tr, df_va])
    model.fit(df_fit[FEATURES].to_numpy(), df_fit.target_remaining.to_numpy())

    metrics = {"best_params": best, "val_mae": best_mae,
               "test": evaluate(model, df_te),
               "feature_importance": dict(sorted(zip(FEATURES, map(float, model.feature_importances_)),
                                                 key=lambda kv: -kv[1])),
               "rows": {"train": len(df_tr), "val": len(df_va), "test": len(df_te)}}
    if not save:
        return model, (tr, va, te), metrics
    joblib.dump(model, OUT / "rf_model.joblib", compress=3)
    pd.concat([df_tr.assign(split="train"), df_va.assign(split="val"), df_te.assign(split="test")]
              ).to_csv(OUT / "pedestrian_dataset.csv.gz", index=False, float_format="%.4f")
    (OUT / "model_metrics.json").write_text(json.dumps(metrics, indent=2))
    if verbose:
        t = metrics["test"]
        print(f"test MAE every 1 s: AI {t['every_1s']['ai']['mae']:.2f} s vs rule {t['every_1s']['rule']['mae']:.2f} s")
        print(f"test MAE at t=0   : AI {t['initial_t0']['ai']['mae']:.2f} s vs rule {t['initial_t0']['rule']['mae']:.2f} s")
        print(f"saved model + dataset + metrics to {OUT}  ({time.time()-t0:.0f}s total)")
    return model, (tr, va, te), metrics


def load_model():
    path = OUT / "rf_model.joblib"
    if not path.exists():
        raise SystemExit("No trained model found. Run:  python -m g31sim.model")
    return joblib.load(path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sessions", type=int, default=C.N_SESSIONS)
    ap.add_argument("--quick", action="store_true", help="smaller model, no tuning")
    a = ap.parse_args()
    train(a.sessions, quick=a.quick)
