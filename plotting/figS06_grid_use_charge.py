"""Fig. S6: grid-use charge on pumping energy for standalone PSH (2019-2024 mean annual performance).

Main figure: a annual net arbitrage profit, b break-even initial investment, against the charge;
grey lines = markets, bands = 10-90th and 25-75th percentiles across markets, black = mean,
coloured = markets with the highest, median and lowest profit at zero charge.
Two all-market figures (7 x 4 small multiples): profit and break-even investment.

Data: results/sensitivity_grid_use_charge.xlsx (summary; by_charge for mean and percentiles).
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from core import config   # noqa: E402
from plotting import common, style   # noqa: E402

S = style.FIGS06
NAME = "figS06_grid_use_charge"
METRICS = {"profit": "Standalone PSH annual net arbitrage profit\n" + r"(kEUR yr$^{-1}$)",
           "be": "Break-even initial investment\n" + r"(MEUR MW$^{-1}$)"}
TEXT = {
    "main_xlabel": r"grid-use charge (EUR MWh$^{-1}$)",
    "note": "2019–2024 mean annual performance",
    "all_xlabel": r"Grid-use charge on pumping (EUR MWh$^{-1}$)",
    "all_title_profit": "Country-level grid-use charge sensitivity: net arbitrage profit",
    "all_title_be": "Country-level grid-use charge sensitivity: break-even investment",
    "all_note": "2019–2024 mean annual performance; each panel is one market",
}


def load():
    """tidy: market, charge, profit (kEUR/yr), be (MEUR/MW); dist: charge plus {metric}_{mean,p10,p25,p75,p90}."""
    s = common.read_result("sensitivity_grid_use_charge", "summary")
    tidy = pd.DataFrame({"market": s.market, "charge": s.grid_use_charge, "profit": s.pi_psh / 1000, "be": s.be_psh})
    b = common.read_result("sensitivity_grid_use_charge", "by_charge")
    dist = pd.DataFrame({"charge": b.grid_use_charge})
    for metric, col, scale in (("profit", "pi_psh", 1000), ("be", "be_psh", 1)):
        for stat in ("mean", "p10", "p25", "p75", "p90"):
            dist[f"{metric}_{stat}"] = b[f"{col}_{stat}"] / scale
    return tidy, dist


def representatives(tidy):
    """Markets with the highest, median and lowest profit at the lowest (zero) charge."""
    base = tidy[np.isclose(tidy.charge, tidy.charge.min())].sort_values("profit").reset_index(drop=True)
    n = len(base)
    return {"Highest": base.market[n - 1], "Median": base.market[int(math.floor((n - 1) / 2 + 0.5))],
            "Lowest": base.market[0]}


def _panel(ax, tidy, dist, metric, letter, reps, zero_line=False, cost_line=False):
    charges = sorted(tidy.charge.unique())
    for _, g in tidy.groupby("market"):
        g = g.sort_values("charge")
        ax.plot(g.charge, g[metric], color="0.82", linewidth=0.36, alpha=0.24, zorder=1)
    x = dist.charge.to_numpy(dtype=float)
    ax.fill_between(x, dist[f"{metric}_p10"].to_numpy(float), dist[f"{metric}_p90"].to_numpy(float), color="0.90",
                    alpha=0.72, linewidth=0, zorder=2, label="10th-90th percentile")
    ax.fill_between(x, dist[f"{metric}_p25"].to_numpy(float), dist[f"{metric}_p75"].to_numpy(float), color="0.70",
                    alpha=0.68, linewidth=0, zorder=3, label="25th-75th percentile")
    ax.plot(dist.charge, dist[f"{metric}_mean"], color="0.05", linewidth=1.9, zorder=5, label="Mean")
    for role, market in reps.items():
        g = tidy[tidy.market == market].sort_values("charge")
        ax.plot(g.charge, g[metric], color=S.PALETTE.get(role, "0.25"), linewidth=1.15, alpha=0.96, zorder=6,
                label=f"{market} ({role})")
    if zero_line:
        ax.axhline(0, color="0.55", linewidth=0.55, linestyle=(0, (2.5, 2.5)), zorder=0)
    if cost_line:
        ax.axhline(S.REFERENCE_COST, color="0.20", linewidth=0.75, linestyle="--", zorder=4)
        lo, hi = min(charges), max(charges)
        ax.text(hi - 0.02 * (hi - lo if hi > lo else 1), S.REFERENCE_COST, r"Reference cost = 4.25 MEUR MW$^{-1}$",
                va="bottom", ha="right", fontsize=6.6, color="0.20")
    ax.set_ylabel(METRICS[metric])
    ax.set_xticks(charges)
    ax.grid(axis="y", color="0.90", linewidth=0.5)
    ax.text(0.0, 1.035, letter, transform=ax.transAxes, fontsize=9, fontweight="bold", va="bottom", ha="left")


def draw(tidy, dist, reps, out_dir=None, name=NAME, text=TEXT):
    common.apply_rc(S.rc)
    fig, axes = plt.subplots(1, 2, figsize=S.FIGSIZE, constrained_layout=False)
    _panel(axes[0], tidy, dist, "profit", "a", reps, zero_line=True)
    _panel(axes[1], tidy, dist, "be", "b", reps, cost_line=True)
    be = tidy.be.dropna()
    axes[1].set_ylim(min(0.0, be.min() - 0.08 * max(be.max() - be.min(), 1.0)),
                     max(S.REFERENCE_COST * 1.045, be.max() * 1.08))
    axes[1].set_yticks([0, 1, 2, 3, 4])
    handles, labels = axes[0].get_legend_handles_labels()
    by_label = dict(zip(labels, handles))
    order = ["10th-90th percentile", "25th-75th percentile", "Mean"] + [f"{reps[r]} ({r})" for r in reps]
    wanted = [(by_label[k], k) for k in order if k in by_label]
    fig.legend([h for h, _ in wanted], [k for _, k in wanted], loc="lower center", bbox_to_anchor=(0.5, 0.015),
               ncol=6, frameon=False, handlelength=1.85, columnspacing=0.85, handletextpad=0.45, borderaxespad=0.0)
    fig.text(0.33, 0.962, text["note"], ha="center", va="center", fontsize=6.9, color="0.35")
    fig.supxlabel(text["main_xlabel"], y=0.115, fontsize=8)
    fig.subplots_adjust(**S.ADJUST)
    return common.save(fig, name, out_dir, **S.savefig)


def draw_all(tidy, metric, out_dir=None, name=NAME, text=TEXT):
    """7 x 4 small multiples of one metric, markets in config order."""
    common.apply_rc(S.rc)
    markets = [m for m in config.MARKETS if m in set(tidy.market)]
    charges = sorted(tidy.charge.dropna().unique())
    values = tidy[metric].dropna()
    span = max(values.max() - values.min(), 1.0)
    lower, upper = min(0.0, values.min() - 0.08 * span), values.max() + 0.08 * span
    if metric == "be":
        upper = max(upper, S.REFERENCE_COST * 1.045)
    fig, axes = plt.subplots(4, 7, figsize=S.ALL_FIGSIZE, sharex=True, sharey=True, constrained_layout=False)
    for ax, market in zip(axes.ravel(), markets):
        g = tidy[tidy.market == market].sort_values("charge")
        ax.plot(g.charge, g[metric], color="0.12", linewidth=1.0, marker="o", markersize=2.2, markerfacecolor="white",
                markeredgewidth=0.65, zorder=3)
        if metric == "profit":
            ax.axhline(0, color="0.72", linewidth=0.5, linestyle=(0, (2.5, 2.5)), zorder=0)
        else:
            ax.axhline(S.REFERENCE_COST, color="0.55", linewidth=0.55, linestyle="--", zorder=0)
        ax.set_title(market, fontsize=7.2, fontweight="bold", pad=2.0)
        ax.set_ylim(lower, upper)
        ax.set_xticks(charges)
        ax.grid(axis="y", color="0.90", linewidth=0.45)
        ax.tick_params(labelsize=5.7, pad=1.5)
    for ax in axes[:-1, :].ravel():
        ax.tick_params(labelbottom=False)
    for ax in axes[:, 1:].ravel():
        ax.tick_params(labelleft=False)
    fig.suptitle(text[f"all_title_{metric}"], y=0.985, fontsize=9.2, fontweight="bold")
    fig.text(0.5, 0.955, text["all_note"], ha="center", va="center", fontsize=6.8, color="0.35")
    fig.supxlabel(text["all_xlabel"], y=0.055, fontsize=8.2)
    fig.supylabel(METRICS[metric], x=0.03, fontsize=7.8)
    fig.subplots_adjust(**S.ALL_ADJUST)
    suffix = {"profit": "_all_markets_profit", "be": "_all_markets_breakeven"}[metric]
    return common.save(fig, name + suffix, out_dir, **S.savefig)


def main():
    tidy, dist = load()
    reps = representatives(tidy)
    print("representative markets:", reps)
    draw(tidy, dist, reps)
    for metric in ("profit", "be"):
        draw_all(tidy, metric)


if __name__ == "__main__":
    main()
