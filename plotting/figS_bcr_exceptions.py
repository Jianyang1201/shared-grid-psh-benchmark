"""Diagnostic of the Fig. 7 exception markets (not a numbered figure of the paper).

a  Components of dNAB_h at C_h* per market (Fig. 7 order): wind-PV net benefit in the hybrid W = NAB_h -
   pi_PSH^hyb (bar to the right; net of wind-PV annualized capex and fixed O&M, as NAB_v), PSH arbitrage loss
   (bar to the left; a positive loss drawn leftwards), their difference dNAB_h (diamond) and NAB_v (square).
b  BCR_h - BCR_v (y, either sign; BCR = (benefit + A + FOM) / (A + FOM), as Fig. 7b) against the cannibalization ratio (x, PSH arbitrage loss / W, always > 0);
   marker area proportional to the squared capacity ratio C_h*/C_v*; the exception markets are labelled.
Exception markets (BCR_h < BCR_v or dNAB_h < NAB_v) are in bold in a and coloured in b.
Style of Fig. 7 (fonts, sizes, gridlines, market order, reference lines).
Data: results/diagnostics_bcr_exceptions.xlsx, sheet decomposition (sensitivity/diagnostics/bcr_exceptions.py).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
from matplotlib.lines import Line2D   # noqa: E402
from matplotlib.patches import Patch   # noqa: E402
from matplotlib.ticker import MaxNLocator   # noqa: E402
from matplotlib.transforms import ScaledTranslation   # noqa: E402

from plotting import common, style   # noqa: E402
from plotting.fig07_connection_use_comparison import load_dnab_order as load_fig07   # noqa: E402  (earlier Fig. 7 order, by dNAB_h)

S = style.FIGS_BCR
NAME = "figS_bcr_exceptions"
TEXT = {
    "title_a": "Components of ΔNAB$_h$ at $C_h^{*}$",
    "title_b": "BCR gap and cannibalization",
    "xlabel_a": "Annual net benefit (kEUR yr$^{-1}$)",
    "xlabel_b": "Cannibalization ratio,\nPSH arbitrage loss / wind–PV net benefit in the hybrid (–)",
    "ylabel_b": "BCR$_h$ − BCR$_v$ (–)",
    "vre_benefit": "Wind–PV net benefit in the hybrid",
    "psh_loss": "PSH arbitrage loss",
    "dnab": "Wind–PV behind existing PSH, ΔNAB$_h$",
    "nab_v": "Wind–PV-only, NAB$_v$",
    "exception": "Exception (Fig. 7)",
    "other": "Other markets",
    "size_title": "Capacity ratio $C_h^{*}$ / $C_v^{*}$",
}


def load():
    t = common.read_result("diagnostics_bcr_exceptions", "decomposition").set_index("market")
    order = list(load_fig07().market)
    return t.loc[order].reset_index()


def _finish_x(ax, reference):
    ax.margins(x=.065)
    ax.xaxis.set_major_locator(MaxNLocator(5))
    lo, hi = ax.get_xlim()
    ax.set_xticks([v for v in ax.xaxis.get_major_locator().tick_values(lo, hi) if lo <= v <= hi])
    ax.axvline(reference, color="#777777", ls=(0, (3.2, 2.4)), lw=.65, zorder=0)


def _header(fig, ax, letter, title):
    ax.annotate(letter, xy=(0, 1), xycoords="axes fraction", xytext=(0, 29), textcoords="offset points",
                fontweight="bold", fontsize=8, va="bottom")
    ax.annotate(title, xy=(0, 1), xycoords="axes fraction", xytext=(10, 29), textcoords="offset points",
                fontsize=7.4, va="bottom")


def _legend(fig, ax, handles, ncol):
    ax.legend(handles=handles, loc="lower left", bbox_to_anchor=(0, 1), ncol=ncol,
              bbox_transform=ax.transAxes + ScaledTranslation(0, 7 / 72, fig.dpi_scale_trans), borderaxespad=0,
              handletextpad=.35, columnspacing=.9, labelspacing=.25, handlelength=1.0, borderpad=0)


def draw(t, out_dir=None, name=NAME, text=TEXT):
    common.apply_rc(S.rc)
    fig = plt.figure(figsize=S.FIGSIZE)
    grid = dict(S.GRID)
    gs = fig.add_gridspec(1, 2, width_ratios=grid.pop("width_ratios"), **grid)
    ax_a, ax_b = fig.add_subplot(gs[0]), fig.add_subplot(gs[1])
    c = S.COLORS
    k = 1e-3

    # a: components per market
    y = np.arange(len(t))
    ax_a.barh(y, t.vre_value_in_hybrid * k, height=S.BAR_HEIGHT, color=S.VRE_VALUE_COLOR, lw=0, zorder=2)
    ax_a.barh(y, -t.psh_arbitrage_loss * k, height=S.BAR_HEIGHT, color=S.PSH_LOSS_COLOR, lw=0, zorder=2)
    ax_a.scatter(t.nab_v * k, y - .10, s=17, marker="s", color=c["R"], linewidths=.45, zorder=3)
    ax_a.scatter(t.dnab_h * k, y + .10, s=17, marker="D", color=c["H"], linewidths=.45, zorder=3)
    ax_a.set_yticks(y, t.market)
    for label, exception in zip(ax_a.get_yticklabels(), t.exception):
        label.set_fontweight("bold" if exception else "normal")
    ax_a.tick_params(axis="y", pad=2.0, length=2.6)
    ax_a.set_ylim(len(t) - .5, -.5)
    ax_a.grid(axis="y", color="#ECECEC", lw=.30)
    ax_a.set_axisbelow(True)
    ax_a.set_xlabel(text["xlabel_a"], labelpad=3.5)
    _finish_x(ax_a, 0)
    _legend(fig, ax_a, [Patch(color=S.VRE_VALUE_COLOR, label=text["vre_benefit"]),
                        Patch(color=S.PSH_LOSS_COLOR, label=text["psh_loss"]),
                        Line2D([], [], ls="", marker="D", ms=4.1, color=c["H"], label=text["dnab"]),
                        Line2D([], [], ls="", marker="s", ms=4.1, color=c["R"], label=text["nab_v"])], ncol=2)

    # b: BCR gap vs cannibalization ratio
    sizes = S.SIZE_PER_RATIO2 * t.capacity_ratio ** 2
    colours = np.where(t.exception, S.EXCEPTION_COLOR, S.OTHER_COLOR)
    ax_b.scatter(t.cannibalization_ratio, t.bcr_h_minus_bcr_v, s=sizes, c=colours, alpha=.85,
                 edgecolors="white", linewidths=.5, zorder=3)
    for r in t[t.exception].itertuples():
        dx, dy, ha = S.LABEL_OFFSETS.get(r.market, (6, 0, "left"))
        ax_b.annotate(r.market, xy=(r.cannibalization_ratio, r.bcr_h_minus_bcr_v), xytext=(dx, dy),
                      textcoords="offset points", ha=ha, va="center", fontsize=6.5,
                      fontweight="bold", color="#3A3A3A", zorder=4)
    ax_b.axhline(0, color="#777777", ls=(0, (3.2, 2.4)), lw=.65, zorder=0)
    ax_b.grid(color="#ECECEC", lw=.30)
    ax_b.set_axisbelow(True)
    ax_b.set_xlabel(text["xlabel_b"], labelpad=3.5, linespacing=1.1)
    ax_b.set_ylabel(text["ylabel_b"], labelpad=3.0)
    ax_b.tick_params(pad=2.0, length=2.6)
    ax_b.margins(x=.08, y=.08)
    for axis in (ax_b.xaxis, ax_b.yaxis):
        axis.set_major_locator(MaxNLocator(5, steps=[1, 2, 2.5, 5, 10]))
    sizes_legend = ax_b.legend(
        handles=[Line2D([], [], ls="", marker="o", ms=np.sqrt(S.SIZE_PER_RATIO2) * r, mfc="none", mec="#777777",
                        mew=.5, label=f"{r:.1f}") for r in S.SIZE_LEGEND],
        title=text["size_title"], loc="upper right", ncol=len(S.SIZE_LEGEND), frameon=False, borderaxespad=.6,
        handletextpad=.3, columnspacing=.9, handlelength=1.2, title_fontsize=6.1)
    ax_b.add_artist(sizes_legend)              # keep it when the colour legend below replaces ax_b.legend_
    _legend(fig, ax_b, [Line2D([], [], ls="", marker="o", ms=4.6, color=S.EXCEPTION_COLOR, label=text["exception"]),
                        Line2D([], [], ls="", marker="o", ms=4.6, color=S.OTHER_COLOR, label=text["other"])],
            ncol=2)

    _header(fig, ax_a, "a", text["title_a"])
    _header(fig, ax_b, "b", text["title_b"])
    fig.canvas.draw()
    crop = fig.get_tightbbox(fig.canvas.get_renderer()).padded(S.CROP_PAD)
    return common.save(fig, name, out_dir, bbox_inches=crop, pad_inches=0)


def main():
    draw(load())


if __name__ == "__main__":
    main()
