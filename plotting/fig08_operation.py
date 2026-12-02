"""Fig. 8: PSH operation at the hybrid design C_h* (168 market-years, equal weight).
a mean PSH generation / pumping by within-year price-percentile bin (20 bins), shading 25-75 %;
b mean pumping by would-be curtailment of the same-capacity wind-PV-only reference;
c pumping-source shares per market (mean of annual shares), sorted by otherwise-curtailed share; since
  2026-12-01 both renewable parts are split into wind and PV by the hourly shares of available output
  (run/07_pumping_sources_windpv.py; an accounting split, not a physical flow trace).

Zero prices follow the price >= 0 rule in the reference. Data: results/05_mechanism.xlsx, sheets
price_bins_summary and curtailment_bins_summary (a, b); results/07_pumping_sources_windpv.xlsx,
sheet by_market (c).
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
from matplotlib.patches import Patch   # noqa: E402
from matplotlib.ticker import MultipleLocator   # noqa: E402

from plotting import common, style   # noqa: E402

S = style.FIG08
NAME = "fig08_operation"
# Two lines: the one-line form of the longer label runs past the fixed canvas.
TEXT = {"b_xlabel": "Would-be curtailment in the same-capacity\nwind–PV-only reference (MW)"}


def load():
    read = lambda sheet: common.read_result("05_mechanism", sheet)   # noqa: E731
    shares = common.read_result("07_pumping_sources_windpv", "by_market")[
        ["market", "share_otherwise_curtailed", *[column for column, _, _ in S.SOURCES]]]
    return read("price_bins_summary"), read("curtailment_bins_summary"), shares


def draw(panel_a, panel_b, shares, out_dir=None, name=NAME, text=TEXT):
    """panel_a: percentile_midpoint, {generation,pumping}_{mean,q25,q75}_mw; panel_b: curtailment_bin,
    pumping_{mean,q25,q75}_mw; shares: market, share_otherwise_curtailed (sort key) and the five
    S.SOURCES share columns (fractions)."""
    common.apply_rc(S.rc)
    height = S.FIGURE_HEIGHT_MM
    fig = plt.figure(figsize=S.FIGSIZE, facecolor="white")
    grid = fig.add_gridspec(2, 2, **S.GRID)
    ax_a, ax_b = fig.add_subplot(grid[0, 0]), fig.add_subplot(grid[0, 1])
    ax_c = fig.add_subplot(grid[1, :])

    centers = panel_a.percentile_midpoint.to_numpy()
    for mode, color, sign in (("generation", S.GEN_COLOR, 1), ("pumping", S.PUMP_COLOR, -1)):
        ax_a.fill_between(centers, sign * panel_a[f"{mode}_q25_mw"].to_numpy(), sign * panel_a[f"{mode}_q75_mw"].to_numpy(),
                          color=color, alpha=.18, linewidth=0)
        ax_a.plot(centers, sign * panel_a[f"{mode}_mean_mw"].to_numpy(), color=color, lw=1.7, label=mode.capitalize(),
                  zorder=3)
    ax_a.axhline(0, color="#6C7278", lw=.6, zorder=1)
    ax_a.set_xlim(0, 100)
    ax_a.set_xticks([0, 25, 50, 75, 100], ["0", "25", "50", "75", "100"])
    limit = math.ceil(max(panel_a.generation_q75_mw.max(), panel_a.pumping_q75_mw.max()) * 5) / 5
    ax_a.set_ylim(-limit * 1.07, limit * 1.07)
    ax_a.yaxis.set_major_locator(MultipleLocator(.2))
    ax_a.set_xlabel("Within-country-year price percentile (%)", labelpad=5)
    ax_a.set_ylabel("Mean PSH power (MW)", labelpad=5)
    ax_a.legend(loc="upper left", handlelength=1.8, labelspacing=.4, borderaxespad=.3)

    positions = panel_b.curtailment_bin.to_numpy()
    ax_b.fill_between(positions, panel_b.pumping_q25_mw.to_numpy(), panel_b.pumping_q75_mw.to_numpy(),
                      color=S.PUMP_COLOR, alpha=.18, linewidth=0)
    ax_b.plot(positions, panel_b.pumping_mean_mw.to_numpy(), "o-", color=S.PUMP_COLOR, lw=1.7, ms=3.8, mec="white",
              mew=.55, zorder=3)
    ax_b.set_xticks(positions, S.CURTAILMENT_TICKLABELS[:len(positions)], fontsize=6.3)
    ax_b.set_xlim(-.35, positions[-1] + .35)
    ax_b.set_ylim(0, 1.03)
    ax_b.yaxis.set_major_locator(MultipleLocator(.2))
    ax_b.set_xlabel(text["b_xlabel"], labelpad=5, fontsize=7.2, linespacing=1.1)
    ax_b.set_ylabel("Mean PSH pumping power (MW)", labelpad=5)

    countries = shares.sort_values(["share_otherwise_curtailed", "market"], ascending=[False, True], kind="stable")
    y = np.arange(len(countries))
    left = np.zeros(len(countries))
    for column, label, color in S.SOURCES:
        width = countries[column].to_numpy(dtype=float) * 100
        ax_c.barh(y, width, left=left, height=.79, color=color, edgecolor="white", linewidth=.25, label=label, zorder=3)
        left += width
    ax_c.set_yticks(y, countries.market, fontsize=7)
    ax_c.set_ylim(len(countries) - .45, -.55)
    ax_c.set_xlim(0, 100)
    ax_c.set_xticks([0, 25, 50, 75, 100])
    ax_c.set_xlabel("Share of annual PSH pumping energy (%)", labelpad=4)
    ax_c.tick_params(axis="y", length=0, pad=4)
    ax_c.set_axisbelow(True)
    ax_c.grid(axis="x", color="#E9E9E7", lw=.4)
    pos_c = ax_c.get_position()
    # three columns: grid | wind, PV otherwise exportable | wind, PV otherwise curtailed (blank under grid)
    handles, labels = ax_c.get_legend_handles_labels()
    handles.insert(1, Patch(visible=False))
    labels.insert(1, "")
    fig.legend(handles, labels, loc="upper left", bbox_to_anchor=(pos_c.x0, pos_c.y1 + 7 / height),
               ncol=3, borderaxespad=0, columnspacing=2.2, handlelength=1.7, handleheight=.9, handletextpad=.6,
               labelspacing=.3, fontsize=7)
    for ax, letter, title, offset in ((ax_a, "a", "Price-conditioned PSH operation", 5 / height),
                                      (ax_b, "b", "PSH pumping under would-be curtailment", 5 / height),
                                      (ax_c, "c", "PSH pumping source decomposition", 11.5 / height)):
        pos = ax.get_position()
        fig.text(pos.x0 - .027, pos.y1 + offset, letter, fontsize=9, weight="bold", va="top")
        fig.text(pos.x0, pos.y1 + offset, title, fontsize=8.2, weight="normal", va="top")
    return common.save(fig, name, out_dir)


def main():
    draw(*load())


if __name__ == "__main__":
    main()
