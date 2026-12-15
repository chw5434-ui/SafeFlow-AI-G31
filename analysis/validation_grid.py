"""Validation-set model selection table ("first model -> final model", report Section 5).

    python analysis/validation_grid.py

Re-runs exactly the hyperparameter search in g31sim/model.py.train() (same data seed, same
session split, same grid, same forest settings) and saves every candidate's validation MAE,
which train() only prints. The test sessions are not touched. Nothing in outputs/ is
overwritten except outputs/stats/validation_grid.csv.
"""
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from g31sim import config as C                                    # noqa: E402
from g31sim.control import RuleBasedController                    # noqa: E402
from g31sim.features import FEATURES                              # noqa: E402
from g31sim.model import DATA_SEED, build_dataset, split_sessions  # noqa: E402
from g31sim.pedestrians import generate_sessions                  # noqa: E402


def main():
    sessions = generate_sessions(C.N_SESSIONS, DATA_SEED)
    tr, va, _ = split_sessions(sessions)
    df_tr, df_va = build_dataset(tr), build_dataset(va)
    Xtr, ytr = df_tr[FEATURES].to_numpy(), df_tr.target_remaining.to_numpy()
    Xva, yva = df_va[FEATURES].to_numpy(), df_va.target_remaining.to_numpy()
    rows = [dict(candidate="Rule baseline (distance/speed)", max_depth="", min_samples_leaf="",
                 val_mae_s=round(float(np.mean(np.abs(RuleBasedController().predict_batch(Xva) - yva))), 3))]
    for d in (12, 20):
        for leaf in (5, 20):
            m = RandomForestRegressor(n_estimators=60, max_samples=0.5, n_jobs=-1, random_state=0,
                                      max_depth=d, min_samples_leaf=leaf).fit(Xtr, ytr)
            mae = float(np.mean(np.abs(m.predict(Xva) - yva)))
            rows.append(dict(candidate="Random Forest", max_depth=d, min_samples_leaf=leaf, val_mae_s=round(mae, 3)))
            print(rows[-1], flush=True)
    out = pd.DataFrame(rows)
    rf = out[out.candidate == "Random Forest"]
    out["selected"] = out.index == rf.val_mae_s.idxmin()
    (ROOT / "outputs" / "stats").mkdir(parents=True, exist_ok=True)
    out.to_csv(ROOT / "outputs" / "stats" / "validation_grid.csv", index=False)
    print(out.to_string(index=False))


if __name__ == "__main__":
    main()
