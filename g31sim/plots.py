"""Figures for the report (PNG, written to outputs/)."""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from .model import OUT

COLORS = {"fixed": "#257de0", "rule": "#f47230", "ai": "#00b894"}
LABELS = {"fixed": "Fixed-time (20 s)", "rule": "Rule-based", "ai": "AI (Random Forest)"}
SYSTEMS = ["fixed", "rule", "ai"]
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def _style(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(MUTED)
    ax.tick_params(colors=MUTED, length=0)
    ax.yaxis.grid(True, color=GRID, lw=0.8)
    ax.set_axisbelow(True)


def _grouped(ax, groups, values, fmt, ylabel):
    """values[system] -> list aligned with groups."""
    w = 0.26
    x = np.arange(len(groups))
    for k, sys_ in enumerate(SYSTEMS):
        v = values[sys_]
        bars = ax.bar(x + (k - 1) * w, v, w - 0.02, color=COLORS[sys_], label=LABELS[sys_])
        for b, val in zip(bars, v):
            if not np.isnan(val):
                ax.text(b.get_x() + b.get_width() / 2, b.get_height(), fmt.format(val),
                        ha="center", va="bottom", fontsize=8, color=TEXT)
    ax.set_xticks(x, groups, color=TEXT)
    ax.set_ylabel(ylabel, color=MUTED)
    _style(ax)


def make_plots(main_df, rob_df):
    OUT.mkdir(exist_ok=True)
    traffic = ["low", "high"]
    tnames = ["Low traffic", "High traffic"]
    g = main_df.groupby(["system", "traffic"])

    # 1. primary metric ---------------------------------------------------
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=150)
    vals = {s: [100 * g.initial_insufficient.mean()[(s, t)] for t in traffic] for s in SYSTEMS}
    _grouped(ax, tnames, vals, "{:.1f}%", "Crossings with insufficient initial protection (%)")
    ax.set_title("Primary metric: initial insufficient protection time rate\n(lower is safer)",
                 color=TEXT, fontsize=11, loc="left", pad=24)
    # legend in its own row above the plot so it never covers a bar or its label
    ax.legend(frameon=False, fontsize=8, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3,
              borderaxespad=0.2)
    ax.set_ylim(0, max(max(v) for v in vals.values()) * 1.12)
    fig.tight_layout(); fig.savefig(OUT / "fig1_primary_metric.png"); plt.close(fig)

    # 2. secondary metrics -----------------------------------------------
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8), dpi=150)
    specs = [("unnecessary_s", 1, "{:.1f}", "Unnecessary red after crossing (s)"),
             ("extensions", 1, "{:.2f}", "Signal extensions per crossing"),
             ("override", 100, "{:.1f}%", "Safety-override activations (%)")]
    for ax, (col, scale, fmt, title) in zip(axes, specs):
        m = g[col].mean()
        vals = {s: [scale * m[(s, t)] for t in traffic] for s in SYSTEMS}
        _grouped(ax, tnames, vals, fmt, "")
        ax.set_title(title, color=TEXT, fontsize=10, loc="left")
    axes[0].legend(frameon=False, fontsize=8, loc="upper right")
    fig.tight_layout(); fig.savefig(OUT / "fig2_secondary_metrics.png"); plt.close(fig)

    # 3. robustness --------------------------------------------------------
    exps = list(dict.fromkeys(rob_df.experiment))
    fig, axes = plt.subplots(2, 1, figsize=(12, 7.5), dpi=150, sharey=False)
    for ax, t, tn in zip(axes, traffic, tnames):
        d = rob_df[rob_df.traffic == t].groupby(["system", "experiment"]).initial_insufficient.mean()
        vals = {s: [100 * d.get((s, e), np.nan) for e in exps] for s in SYSTEMS}
        _grouped(ax, [e.replace(" (", "\n(") for e in exps], vals, "{:.0f}", "% insufficient")
        ax.tick_params(axis="x", labelsize=8)
        ax.set_title(f"Robustness — initial insufficient protection rate, {tn.lower()}",
                     color=TEXT, fontsize=10, loc="left")
    axes[0].legend(frameon=False, fontsize=8, loc="upper right")
    fig.tight_layout(); fig.savefig(OUT / "fig3_robustness.png"); plt.close(fig)

    # 4. prediction error over the crossing (AI vs rule) ------------------
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=150)
    m = main_df[main_df.traffic == "high"].groupby(["system", "ped_type"]).pred_mae.mean()
    types = ["adult", "child", "elderly", "limited_mobility"]
    w = 0.36
    x = np.arange(len(types))
    for k, s in enumerate(["rule", "ai"]):
        v = [m[(s, ty)] for ty in types]
        bars = ax.bar(x + (k - 0.5) * w, v, w - 0.02, color=COLORS[s], label=LABELS[s])
        for b, val in zip(bars, v):
            ax.text(b.get_x() + b.get_width() / 2, val, f"{val:.2f}", ha="center",
                    va="bottom", fontsize=8, color=TEXT)
    ax.set_xticks(x, [t.replace("_", " ") for t in types], color=TEXT)
    ax.set_ylabel("Mean |predicted − actual| remaining time (s)", color=MUTED)
    ax.set_title("Prediction error by pedestrian type (all 1 s updates)", color=TEXT,
                 fontsize=11, loc="left")
    ax.legend(frameon=False, fontsize=8)
    _style(ax)
    fig.tight_layout(); fig.savefig(OUT / "fig4_prediction_error_by_type.png"); plt.close(fig)
    type_plot(main_df)


TYPES = ["adult", "child", "elderly", "limited_mobility"]
TYPE_LABELS = ["Adult", "Child", "Elderly", "Limited mobility"]


def type_plot(main_df):
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), dpi=150, sharey=True)
    for ax, t, tn in zip(axes, ["low", "high"], ["Low traffic", "High traffic"]):
        d = main_df[main_df.traffic == t].groupby(["system", "ped_type"]).initial_insufficient.mean()
        vals = {s: [100 * d[(s, ty)] for ty in TYPES] for s in SYSTEMS}
        _grouped(ax, TYPE_LABELS, vals, "{:.1f}", "% insufficient" if t == "low" else "")
        ax.set_title(f"Initial insufficient protection by pedestrian type — {tn.lower()}",
                     color=TEXT, fontsize=10, loc="left")
    axes[0].legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout(); fig.savefig(OUT / "fig5_by_pedestrian_type.png"); plt.close(fig)


def sensitivity_plot(df):
    variants = list(dict.fromkeys(df.variant))
    sys_ = ["fixed", "rule", "ai", "ai_base_model"]
    cols = dict(COLORS, ai_base_model="#9b9b9b")
    labs = dict(LABELS, ai_base_model="AI trained on base assumption")
    fig, axes = plt.subplots(2, 1, figsize=(12, 7), dpi=150)
    for ax, t, tn in zip(axes, ["low", "high"], ["low traffic", "high traffic"]):
        d = df[df.traffic == t].groupby(["system", "variant"]).initial_insufficient.mean()
        x = np.arange(len(variants)); w = 0.2
        for k, s in enumerate(sys_):
            v = [100 * d.get((s, vname), np.nan) for vname in variants]
            bars = ax.bar(x + (k - 1.5) * w, v, w - 0.02, color=cols[s], label=labs[s])
            for b, val in zip(bars, v):
                if not np.isnan(val):
                    ax.text(b.get_x() + b.get_width() / 2, val, f"{val:.1f}", ha="center",
                            va="bottom", fontsize=7, color=TEXT)
        ax.set_xticks(x, variants, color=TEXT)
        ax.set_ylabel("% insufficient", color=MUTED)
        ax.set_title(f"Assumption sensitivity — initial insufficient protection, {tn}",
                     color=TEXT, fontsize=10, loc="left")
        _style(ax)
    axes[0].legend(frameon=False, fontsize=8, loc="upper right")
    fig.tight_layout(); fig.savefig(OUT / "fig6_assumption_sensitivity.png"); plt.close(fig)


def validation_plot(real, sim, maps, data_dir):
    import pandas as pd
    from .validate_sind import RECORDINGS
    fig = plt.figure(figsize=(13, 4.6), dpi=150)
    # (a) where the crossings are: Tianjin map
    ax0 = fig.add_axes([0.03, 0.12, 0.27, 0.78])
    city = "Tianjin"
    rec = RECORDINGS[city][0]
    df = pd.read_csv(data_dir / city / rec / "Ped_smoothed_tracks.csv")
    ax0.scatter(df.x[::4], df.y[::4], s=0.2, color="#bbbbbb")
    for cw in maps.get(city, []):
        ax0.plot(*cw["pts"].T, ".", ms=2, color="#ec4647")
    for tid in real[real.city == city].track.unique():
        t = df[df.track_id == tid]
        ax0.plot(t.x, t.y, lw=0.8, color="#257de0")
    ax0.set_aspect("equal"); ax0.axis("off")
    ax0.set_title("Tianjin: crossings used (blue)", fontsize=9, loc="left", color=TEXT)

    # (b) crossing speed distribution
    ax1 = fig.add_axes([0.36, 0.14, 0.3, 0.72])
    bins = np.arange(0.3, 2.3, 0.1)
    ax1.hist(sim.mean_speed, bins=bins, density=True, color="#00b894", alpha=0.55,
             label="simulation (all types)")
    ad = sim[sim.ped_type.isin(["adult", "elderly"])]
    ax1.hist(ad.mean_speed, bins=bins, density=True, histtype="step", lw=1.5,
             color="#0a7d63", label="simulation (adult + elderly)")
    ax1.hist(real.mean_speed, bins=bins, density=True, histtype="step", lw=2,
             color="#257de0", label=f"SinD real (n={len(real)})")
    ax1.set_xlabel("mean crossing speed (m/s)", color=MUTED)
    ax1.set_title("Crossing speed", fontsize=10, loc="left", color=TEXT)
    ax1.legend(frameon=False, fontsize=7)
    _style(ax1)

    # (c) share of crossings with a stop, with 95 % Wilson interval
    ax2 = fig.add_axes([0.72, 0.14, 0.26, 0.72])
    def wilson(k, n, z=1.96):
        p = k / n; d = 1 + z * z / n
        c = (p + z * z / (2 * n)) / d
        h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
        return 100 * p, 100 * (c - h), 100 * (c + h)
    groups = [("SinD real", real, "#257de0"), ("sim: adult+elderly", ad, "#0a7d63"),
              ("sim: all types", sim, "#00b894")]
    for i, (lab, d, col) in enumerate(groups):
        p, lo, hi = wilson(int((d.n_stops > 0).sum()), len(d))
        ax2.bar(i, p, 0.6, color=col)
        ax2.errorbar(i, p, yerr=[[p - lo], [hi - p]], color=TEXT, capsize=4, lw=1)
        ax2.text(i + 0.33, p, f"{p:.1f}%", ha="left", va="center", fontsize=8, color=TEXT)
    ax2.set_xticks(range(3), [g[0] for g in groups], fontsize=8, color=TEXT)
    ax2.set_title("Crossings with at least one stop (95 % CI)", fontsize=10, loc="left", color=TEXT)
    _style(ax2)
    fig.savefig(OUT / "fig7_validation_sind.png"); plt.close(fig)
