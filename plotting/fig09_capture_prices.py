"""Fig. 9: price capture at the hybrid design C_h*.
a PSH pumping purchase price vs generation capture price; b efficiency-adjusted price spread;
c export capture price, hybrid vs same-capacity wind-PV-only reference (price >= 0 rule).
Markets sorted by descending spread.

Data: results/05_mechanism.xlsx, sheet summary.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
from matplotlib.lines import Line2D   # noqa: E402

from plotting import common, style   # noqa: E402

S = style.FIG09
NAME = "fig09_capture_prices"
TEXT = {"c_title": "Hybrid vs same-capacity wind–PV-only export price",
        "c_legend": "Same-capacity wind–PV-only export"}
COLUMNS = {"psh_pumping_price_hybrid": "pumping", "psh_generation_price_hybrid": "generation",
           "psh_captured_spread_hybrid": "spread", "export_capture_price_hybrid": "hybrid",
           "export_capture_price_ref": "vre"}


def load():
    t = common.read_result("05_mechanism", "summary").rename(columns=COLUMNS)
    return t[["market", *COLUMNS.values()]].sort_values("spread", ascending=False).reset_index(drop=True)


def dumbbell(ax, y, left, right, left_label, right_label, left_color, right_color):
    ax.hlines(y, np.minimum(left, right), np.maximum(left, right), color="#C6C6C6", lw=0.85, zorder=1)
    ax.scatter(left, y, s=15, color=left_color, edgecolor="white", linewidth=0.35, zorder=3, label=left_label)
    ax.scatter(right, y, s=15, color=right_color, edgecolor="white", linewidth=0.35, zorder=3, label=right_label)


def panel_title(ax, letter, title):
    ax.annotate(title, xy=(0.0, 1.025), xycoords="axes fraction", xytext=(11, 0), textcoords="offset points",
                ha="left", va="bottom", fontsize=8, fontweight="normal", annotation_clip=False)
    ax.grid(axis="x", color="#E4E4E4")
    ax.text(0.0, 1.025, letter, transform=ax.transAxes, fontsize=8.5, fontweight="bold", ha="left", va="bottom",
            clip_on=False)


def draw(df, out_dir=None, name=NAME, text=TEXT):
    common.apply_rc(S.rc)
    c = S.COLORS
    y = np.arange(len(df))
    fig, axes = plt.subplots(1, 3, figsize=S.FIGSIZE, sharey=True, gridspec_kw={"width_ratios": S.WIDTH_RATIOS})
    fig.subplots_adjust(**S.ADJUST)
    ax_a, ax_b, ax_c = axes

    dumbbell(ax_a, y, df.pumping.to_numpy(float), df.generation.to_numpy(float), "Pumping purchase",
             "Generation capture", c["pumping"], c["generation"])
    ax_a.set_yticks(y, df.market.astype(str).to_numpy())
    ax_a.invert_yaxis()
    ax_a.set_xlabel("Price (EUR MWh$^{-1}$)")
    panel_title(ax_a, "a", "PSH buy/sell price exposure")

    spread = df.spread.to_numpy(float)
    ax_b.axvline(0, color="#575757", lw=0.7)
    ax_b.barh(y, spread, color=np.where(spread >= 0, c["spread_pos"], c["spread_neg"]), height=0.64)
    ax_b.set_xlabel("Spread (EUR MWh$^{-1}$)")
    panel_title(ax_b, "b", "Efficiency-adjusted price spread")

    dumbbell(ax_c, y, df.vre.to_numpy(float), df.hybrid.to_numpy(float), "VRE-only", "Hybrid with PSH", c["vre"],
             c["hybrid"])
    ax_c.set_xlabel("Export capture price (EUR MWh$^{-1}$)")
    panel_title(ax_c, "c", text["c_title"])

    for ax in axes:
        ax.tick_params(axis="both", labelsize=6.2)
        ax.margins(y=0.01)

    def handle(color, label):
        return Line2D([0], [0], marker="o", color="none", markerfacecolor=color, markeredgecolor="white",
                      markersize=5, label=label)

    fig.legend(handles=[handle(c["pumping"], "PSH pumping purchase"), handle(c["generation"], "PSH generation capture"),
                        handle(c["vre"], text["c_legend"]), handle(c["hybrid"], "Hybrid export")], **S.LEGEND)
    return common.save(fig, name, out_dir, **S.savefig)


def main():
    draw(load())


if __name__ == "__main__":
    main()
