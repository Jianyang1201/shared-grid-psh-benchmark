"""Fig. 4: standalone PSH benchmark per market and year.
a average daily price spread; b annual net arbitrage profit pi_PSH; c break-even initial
investment BE (cells >= 4.25 MEUR/MW marked). Markets sorted by descending six-year mean BE.

The spread definition of panel a is a parameter (SPREAD = "top4_bottom4" or "max_min").
Data: results/01_standalone_psh.xlsx, sheet annual.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
from matplotlib.colors import BoundaryNorm   # noqa: E402
from matplotlib.lines import Line2D   # noqa: E402
from matplotlib.ticker import FixedLocator, FuncFormatter, MaxNLocator, NullLocator   # noqa: E402

from plotting import common, style   # noqa: E402
from plotting.colorbrewer import get_cmap   # noqa: E402

S = style.FIG04
NAME = "fig04_standalone_psh"
SPREAD = "top4_bottom4"


def load(spread=SPREAD):
    """Market x year matrices sorted by descending six-year mean BE: spread, profit (kEUR/yr), BE."""
    annual = common.read_result("01_standalone_psh", "annual")

    def pivot(col):
        return annual.pivot(index="market", columns="year", values=col)

    investment = pivot("be_psh")
    order = investment.mean(axis=1).sort_values(ascending=False).index
    return {"spread": pivot(f"daily_spread_{spread}").loc[order], "profit": (pivot("pi_psh") / 1000).loc[order],
            "investment": investment.loc[order]}


def data_color_limits(values):
    finite = values[np.isfinite(values)]
    return min(float(finite.min()), 0.0), float(finite.max())


def colorbar_major_ticks(vmin, vmax):
    ticks = MaxNLocator(nbins=4).tick_values(vmin, vmax)
    ticks = ticks[(ticks >= vmin) & (ticks <= vmax)]
    if len(ticks) == 0:
        ticks = np.array([vmin, vmax])
    return np.unique(np.round(ticks.astype(float), decimals=10))


def draw_heatmap(ax, cax, data, title, colorbar_label, scheme, panel_label, show_y_labels):
    vmin, vmax = data_color_limits(data.to_numpy(dtype=float))
    n = S.DISCRETE_COLOR_LEVELS
    boundaries = np.linspace(vmin, vmax, n + 1)
    discrete = get_cmap(scheme, n)          # exact ColorBrewer n-class colours
    discrete.set_bad(color="white")
    norm = BoundaryNorm(boundaries, discrete.N, clip=True)
    im = ax.imshow(np.ma.masked_invalid(data.to_numpy(dtype=float)), cmap=discrete, norm=norm, aspect="auto",
                   interpolation="nearest")
    ax.annotate(title, xy=(0.0, 1.035), xycoords="axes fraction", xytext=(11, 0), textcoords="offset points",
                ha="left", va="bottom", fontsize=8.0, fontweight="normal", annotation_clip=False)
    ax.text(0.0, 1.035, panel_label, transform=ax.transAxes, fontsize=8.5, fontweight="bold", ha="left",
            va="bottom", clip_on=False)
    ax.set_xticks(np.arange(data.shape[1]))
    ax.set_xticklabels([str(year) for year in data.columns], fontsize=6.8)
    ax.set_yticks(np.arange(data.shape[0]))
    if show_y_labels:
        ax.set_yticklabels(data.index.tolist(), fontsize=6.4)
    else:
        ax.tick_params(axis="y", labelleft=False)
    ax.set_xticks(np.arange(-0.5, data.shape[1], 1), minor=True)
    ax.set_yticks(np.arange(-0.5, data.shape[0], 1), minor=True)
    ax.grid(which="minor", color="white", linewidth=0.35)
    ax.tick_params(axis="both", which="both", length=0)
    ax.set_frame_on(False)

    cbar = ax.figure.colorbar(im, cax=cax, boundaries=boundaries, spacing="proportional", ticks=[])
    cbar.set_label(colorbar_label, fontsize=6.8, labelpad=5)
    cbar.ax.yaxis.set_label_position("right")
    cbar.ax.yaxis.set_ticks_position("right")
    ticks = colorbar_major_ticks(vmin, vmax)
    cbar.ax.yaxis.set_major_locator(FixedLocator(ticks))
    cbar.ax.yaxis.set_minor_locator(NullLocator())
    cbar.ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: "0" if np.isclose(v, 0.0) else f"{v:g}"))
    cbar.set_ticks(ticks)
    cbar.minorticks_off()
    cbar.ax.tick_params(which="major", labelsize=6.1, length=0, width=0)
    cbar.ax.tick_params(which="minor", length=0, width=0)
    cbar.solids.set_edgecolor("face")
    cbar.solids.set_linewidth(0)
    if hasattr(cbar, "dividers"):
        cbar.dividers.set_linewidth(0)
    cbar.outline.set_linewidth(0.45)


def align_colorbar_labels(fig, caxes, pad_pt=5):
    """Same font size and the same distance from each colorbar for all three labels: every label starts
    pad_pt to the right of the widest tick labels among the three colorbars."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    offset = max(max((t.get_window_extent(renderer).x1 for t in cax.get_yticklabels() if t.get_text()),
                     default=cax.bbox.x1) - cax.bbox.x1 for cax in caxes)
    offset += pad_pt * fig.dpi / 72
    for cax in caxes:
        cax.yaxis.set_label_coords(1 + offset / cax.bbox.width, 0.5)
        cax.yaxis.label.set_fontsize(6.8)


def draw(m, out_dir=None, name=NAME):
    common.apply_rc(S.rc)
    cmaps = S.CMAPS
    fig =plt.figure(figsize=S.FIGSIZE)
    gs = fig.add_gridspec(**S.GRID)
    ax_a, cax_a = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1])
    ax_b, cax_b = fig.add_subplot(gs[0, 3], sharey=ax_a), fig.add_subplot(gs[0, 4])
    ax_c, cax_c = fig.add_subplot(gs[0, 6], sharey=ax_a), fig.add_subplot(gs[0, 7])
    draw_heatmap(ax_a, cax_a, m["spread"], "Average daily price spread",
                 "Average daily price spread (EUR MWh$^{-1}$)",
                 cmaps["spread"], "a", True)
    draw_heatmap(ax_b, cax_b, m["profit"], "Annual net arbitrage profit",
                 "Annual net arbitrage profit (kEUR yr$^{-1}$)",
                 cmaps["profit"], "b", False)
    draw_heatmap(ax_c, cax_c, m["investment"], "Break-even initial investment",
                 "Break-even initial investment (MEUR MW$^{-1}$)", cmaps["investment"], "c", False)

    rows, cols = np.where(m["investment"].ge(S.THRESHOLD_INVESTMENT).to_numpy())
    if len(rows):
        ax_c.scatter(cols, rows, s=13, marker="o", facecolors="white", edgecolors="#202020", linewidths=0.35,
                     zorder=4)
    handle = Line2D([0], [0], marker="o", linestyle="None", markerfacecolor="white", markeredgecolor="#202020",
                    markeredgewidth=0.45, markersize=4.0, label=f"≥ {S.THRESHOLD_INVESTMENT:g} MEUR MW$^{{-1}}$")
    ax_c.legend(handles=[handle], loc="lower center", bbox_to_anchor=(0.5, -0.105), fontsize=6.2,
                handletextpad=0.35, borderaxespad=0.0, frameon=False)
    fig.subplots_adjust(**S.ADJUST)
    align_colorbar_labels(fig, (cax_a, cax_b, cax_c))
    return common.save(fig, name, out_dir, **S.savefig)


def main(spread=SPREAD):
    draw(load(spread))


if __name__ == "__main__":
    main()
