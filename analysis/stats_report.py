"""Hypothesis tests, bootstrap CIs and target checks for the final report (Section 5).

    python analysis/stats_report.py

Reads only files already in outputs/ (no retraining, no new simulation) and writes
outputs/stats/. Every number in Section 5 of the report comes from here or from
outputs/model_metrics.json.

Primary metric (declared before the experiments): initial insufficient protection,
i.e. the first allocated protection time is shorter than the actual crossing time.
Comparison: AI vs each non-ML baseline on the SAME 1,000 held-out evaluation
sessions under each traffic condition (paired design).
"""
from __future__ import annotations

import json
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
ST = OUT / "stats"
ST.mkdir(parents=True, exist_ok=True)
SEED, N_BOOT, ALPHA = 2026, 2000, 0.05


def mcnemar_exact(better: int, worse: int) -> float:
    """Two-sided exact McNemar (binomial) test on the discordant pairs."""
    n = better + worse
    if n == 0:
        return 1.0
    k = min(better, worse)
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def main():
    ps = pd.read_csv(OUT / "results_main_per_session.csv")
    ps["initial_insufficient"] = ps["initial_insufficient"].astype(str).str.lower().eq("true").astype(int)
    wide = ps.pivot_table(index=["traffic", "session_id"], columns="system",
                          values="initial_insufficient", aggfunc="first")
    presented = pd.read_csv(OUT / "paired_bootstrap_exploratory.csv").set_index(["traffic", "baseline"])
    rng = np.random.default_rng(SEED)
    rows = []
    for traffic in ("low", "high"):
        w = wide.loc[traffic]
        for base in ("fixed", "rule"):
            d = (w[base] - w["ai"]).to_numpy()          # +1: baseline short, AI not
            better, worse = int((d == 1).sum()), int((d == -1).sum())
            boot = np.array([rng.choice(d, d.size).mean() * 100 for _ in range(N_BOOT)])
            p = mcnemar_exact(better, worse)
            pr = presented.loc[(traffic, base)]
            rows.append(dict(
                traffic=traffic, baseline=base, n_pairs=int(d.size),
                baseline_rate_pct=round(w[base].mean() * 100, 1), ai_rate_pct=round(w["ai"].mean() * 100, 1),
                improvement_pp=round(d.mean() * 100, 2), ai_better=better, ai_worse=worse,
                mcnemar_p=float(f"{p:.3g}"), reject_H0_at_0_05=bool(p < ALPHA),
                ci95_presented_low=pr.ci_low, ci95_presented_high=pr.ci_high,
                ci95_rerun_low=round(np.percentile(boot, 2.5), 2), ci95_rerun_high=round(np.percentile(boot, 97.5), 2)))
    tests = pd.DataFrame(rows)
    tests.to_csv(ST / "hypothesis_tests.csv", index=False)

    # ---- declared targets (slide 8) vs results ----
    summ = pd.read_csv(OUT / "results_main_summary.csv").set_index(["traffic", "system"])
    met = json.loads((OUT / "model_metrics.json").read_text())
    delay = {t: (summ.loc[(t, "ai"), "veh_delay_s_per_vehicle"] / summ.loc[(t, "fixed"), "veh_delay_s_per_vehicle"] - 1) * 100
             for t in ("low", "high")}
    targets = pd.DataFrame([
        dict(target="Vehicle mean delay -15% vs fixed", result=f"high {delay['high']:+.1f}% / low {delay['low']:+.1f}%",
             met="high only"),
        dict(target="Prediction MAE <= 1.5 s (test, every 1 s decision)", result=f"{met['test']['every_1s']['ai']['mae']:.2f} s",
             met="no"),
        dict(target="Pedestrian-vehicle signal conflicts = 0", result="0 in simulation (occupancy interlock); hardware: see measurement/",
             met="simulation yes; hardware pending"),
        dict(target="Decision -> LED latency <= 2.0 s", result="see measurement/ summary", met="pending"),
        dict(target="P90 coverage 90%", result="not measurable: P90 quantile model not implemented", met="not implemented"),
    ])
    targets.to_csv(ST / "targets_vs_results.csv", index=False)

    # ---- accuracy and per-type tables ----
    acc = []
    for k in ("rule", "ai"):
        e = met["test"]["every_1s"][k]
        acc.append(dict(model={"rule": "Rule (distance/speed)", "ai": "Random Forest (final)"}[k],
                        n=met["test"]["every_1s"]["n"], mae_s=round(e["mae"], 3), rmse_s=round(e["rmse"], 3),
                        bias_s=round(e["bias"], 3), under_pct=round(e["under_rate"] * 100, 1)))
    pd.DataFrame(acc).to_csv(ST / "accuracy_test.csv", index=False)
    bt = pd.read_csv(OUT / "results_main_by_type.csv")
    per = bt.pivot_table(index=["traffic", "ped_type"], columns="system", values="initial_insufficient_pct").round(1)
    per["sessions"] = bt.groupby(["traffic", "ped_type"])["sessions"].first()
    mae_t = pd.DataFrame(met["test"]["every_1s_by_type"]).T.round(2)
    per.to_csv(ST / "insufficient_by_type.csv")
    mae_t.to_csv(ST / "mae_by_type.csv")

    # ---- figure: improvement with 95% CI (presented values) ----
    lab = {("low", "fixed"): "Low traffic · vs Fixed 20 s", ("low", "rule"): "Low traffic · vs Rule",
           ("high", "fixed"): "High traffic · vs Fixed 20 s", ("high", "rule"): "High traffic · vs Rule"}
    t = tests.iloc[::-1]
    fig, ax = plt.subplots(figsize=(6.6, 2.9))
    y = np.arange(len(t))
    ax.errorbar(t["improvement_pp"], y, xerr=[t["improvement_pp"] - t["ci95_presented_low"], t["ci95_presented_high"] - t["improvement_pp"]],
                fmt="o", color="#257de0", ms=7, lw=2, capsize=4)
    for yi, (_, r) in zip(y, t.iterrows()):
        ax.text(r["ci95_presented_high"] + 0.12, yi, f"{r['improvement_pp']:.1f} pp  [{r['ci95_presented_low']}, {r['ci95_presented_high']}]   p={r['mcnemar_p']:.2g}",
                va="center", fontsize=8.5, color="#333")
    ax.set_yticks(y, [lab[(r.traffic, r.baseline)] for r in t.itertuples()])
    ax.axvline(0, color="#999", lw=1)
    ax.set_xlim(-0.3, 7.6)
    ax.set_xlabel("Reduction in initial insufficient protection, AI vs baseline (pp)", fontsize=9)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color="#e6e6e6", lw=0.8); ax.set_axisbelow(True)
    fig.tight_layout(); fig.savefig(OUT / "fig8_effect_ci.png", dpi=180); plt.close(fig)

    print(tests.to_string(index=False)); print(); print(targets.to_string(index=False)); print(); print(per); print(mae_t)


if __name__ == "__main__":
    main()
