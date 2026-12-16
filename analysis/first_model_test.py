"""Locked-test accuracy of the first candidate model ("first model" row, report Section 5.1).

    python analysis/first_model_test.py

The first candidate of the validation grid (max_depth=12, min_samples_leaf=5) is refitted
exactly as the final model is (150 trees, train + validation sessions, same seeds) and scored on
the same 1,804 whole-second test decision points. Selection is unchanged: the final model
(min_samples_leaf=20) was chosen on validation MAE alone (outputs/stats/validation_grid.csv).
Nothing in outputs/ is overwritten except outputs/stats/first_model_test.csv.
"""
from pathlib import Path
import sys

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from g31sim.model import train  # noqa: E402


def main():
    rows = []
    for label, p in [("First model (depth 12, leaf 5)", dict(max_depth=12, min_samples_leaf=5)),
                     ("Final model (depth 12, leaf 20)", dict(max_depth=12, min_samples_leaf=20))]:
        _, _, m = train(params=p, save=False, verbose=False)
        e = m["test"]["every_1s"]
        rows.append(dict(model=label, mae_s=e["ai"]["mae"], rmse_s=e["ai"]["rmse"], bias_s=e["ai"]["bias"],
                         under_rate=e["ai"]["under_rate"], n=e["n"]))
        if not any(r["model"].startswith("Rule") for r in rows[:-1]):
            rows.insert(0, dict(model="Rule baseline", mae_s=e["rule"]["mae"], rmse_s=e["rule"]["rmse"],
                                bias_s=e["rule"]["bias"], under_rate=e["rule"]["under_rate"], n=e["n"]))
        print(rows[-1], flush=True)
    out = ROOT / "outputs" / "stats" / "first_model_test.csv"
    pd.DataFrame(rows).round(4).to_csv(out, index=False)
    print(f"saved {out}")


if __name__ == "__main__":
    main()
