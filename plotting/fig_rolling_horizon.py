"""Rolling-horizon robustness (manuscript Section 3.4.1; see also Table 2 and Supplementary Table S4).

a retention of the standalone PSH profit, pi_PSH^Sk / pi_PSH^S0, for S1-S3;
b retention of the total wind-PV-PSH benefit, NAB_h^Sk / NAB_h^S0, for S1-S3;
c annual loss relative to S0 under S3 (kEUR/yr): L_PSH = pi_PSH^S0 - pi_PSH^S3 (standalone PSH) and
  L_h = NAB_h^S0 - NAB_h^S3 (wind-PV-PSH), two markers per market; the symbols are in the legend (as in
  Fig. 7a) and defined in the caption.
S1 24 h daily rolling (half full at midnight), S2 48 h rolling, S3 48 h rolling with the naive price forecast.
dNAB_h ratios are not plotted (they are in results/rolling_horizon.xlsx).
Style of Fig. 7 (fonts, sizes, gridlines, market labels and order); dashed reference line at 1 (a, b) and 0 (c).
Data: results/rolling_horizon.xlsx (summary; sensitivity/rolling_horizon.py).
Usage: python plotting/fig_rolling_horizon.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
from matplotlib.ticker import MaxNLocator   # noqa: E402
from matplotlib.transforms import ScaledTranslation   # noqa: E402

from plotting import common, style   # noqa: E402
from plotting.fig07_connection_use_comparison import load_dnab_order as load_fig07   # noqa: E402  (earlier Fig. 7 order, by dNAB_h)

S = style.FIG_ROLLING
NAME = "fig_rolling_horizon"
TEXT = {
    "title_a": "Standalone PSH",
    "title_b": "Wind–PV–PSH",
    "title_c": "Loss under naive price forecast (S3)",
    "xlabel_a": "Retention of PSH arbitrage profit,\nπ$_{PSH}^{Sk}$ / π$_{PSH}^{S0}$ (–)",
    "xlabel_b": "Retention of net annualized benefit,\nNAB$_h^{Sk}$ / NAB$_h^{S0}$ (–)",
    "xlabel_c": "Annual loss relative to S0 (kEUR yr$^{-1}$)",
    "S1": "S1: 24 h daily rolling",
    "S2": "S2: 48 h rolling",
    "S3": "S3: 48 h rolling, naive price forecast",
    "loss_psh": "Standalone PSH, $L_{PSH}$",
    "loss_h": "Wind–PV–PSH, $L_h$",
}


def load():
    """Wide table, markets in Fig. 7 order: {pi,nab}_{S1,S2,S3} retention and the S3 losses in kEUR/yr."""
    s = common.read_result("rolling_horizon", "summary")
    wide = s.pivot(index="market", columns="experiment", values=["retention_pi_psh", "retention_nab_hybrid"])
    wide.columns = [f"{'pi' if q == 'retention_pi_psh' else 'nab'}_{e}" for q, e in wide.columns]
    level = s.pivot(index="market", columns="experiment", values=["pi_psh", "nab_hybrid"])
    wide["loss_psh"] = (level["pi_psh"]["S0"] - level["pi_psh"]["S3"]) / 1000
    wide["loss_h"] = (level["nab_hybrid"]["S0"] - level["nab_hybrid"]["S3"]) / 1000
    order = [m for m in load_fig07().market if m in wide.index]
    return wide.loc[order].reset_index()


def _finish_x(ax, reference):
    """Margins, at most 5 ticks inside the limits, and the x range extended to the reference line."""
    ax.margins(x=.065)
    lo, hi = ax.get_xlim()
    pad = .065 * (hi - lo)
    ax.set_xlim(min(lo, reference - pad), max(hi, reference + pad))
    ax.xaxis.set_major_locator(MaxNLocator(5, steps=[1, 2, 2.5, 5, 10]))   # round steps, so 1 gets a label
    lo, hi = ax.get_xlim()
    ax.set_xticks([v for v in ax.xaxis.get_major_locator().tick_values(lo, hi) if lo <= v <= hi])


def draw(m, out_dir=None, name=NAME, text=TEXT):
    common.apply_rc(S.rc)
    fig, axes = plt.subplots(1, 3, figsize=S.FIGSIZE, sharey=True)
    fig.subplots_adjust(**S.ADJUST3)
    y = np.arange(len(m))
    for ax, quantity in zip(axes[:2], ("pi", "nab")):
        for e, kw in S.EXPERIMENTS.items():
            ax.scatter(m[f"{quantity}_{e}"], y + kw["dy"], s=17, marker=kw["marker"], color=kw["color"],
                       linewidths=.45, label=text[e], zorder=3)
    for field, kw in S.LOSS.items():
        axes[2].scatter(m[field], y + kw["dy"], s=17, marker=kw["marker"], facecolor=kw["face"],
                        edgecolor=kw["edge"], linewidths=kw["lw"], label=text[field], zorder=3)

    axes[0].set_yticks(y, m.market)
    axes[0].tick_params(axis="y", pad=2.0, length=2.6)
    for ax in axes[1:]:
        ax.tick_params(axis="y", left=False, labelleft=False)
    for letter, key, reference, ax in zip("abc", "abc", (1.0, 1.0, 0.0), axes):
        ax.set_xlabel(text[f"xlabel_{key}"], labelpad=3.5, linespacing=1.1)
        ax.axvline(reference, color="#777777", ls=(0, (3.2, 2.4)), lw=.65, zorder=0)
        ax.grid(axis="y", color="#ECECEC", lw=.30)
        ax.set_axisbelow(True)
        ax.set_ylim(len(m) - .5, -.5)
        ax.tick_params(axis="x", pad=2.0, length=2.6)
        _finish_x(ax, reference)
        ax.annotate(letter, xy=(0, 1), xycoords="axes fraction", xytext=(0, 20), textcoords="offset points",
                    fontweight="bold", fontsize=8, va="bottom")
        ax.annotate(text[f"title_{key}"], xy=(0, 1), xycoords="axes fraction", xytext=(10, 20),
                    textcoords="offset points", fontweight="normal", fontsize=7.4, va="bottom")
    legend_kw = dict(loc="lower left", bbox_to_anchor=(0, 1), borderaxespad=0, handletextpad=.35,
                     columnspacing=.9, labelspacing=.2, handlelength=1.0, borderpad=0)
    shift = ScaledTranslation(0, 7 / 72, fig.dpi_scale_trans)
    axes[0].legend(ncol=3, bbox_transform=axes[0].transAxes + shift, **legend_kw)
    axes[2].legend(ncol=2, bbox_transform=axes[2].transAxes + shift, **legend_kw)
    fig.canvas.draw()
    crop = fig.get_tightbbox(fig.canvas.get_renderer()).padded(S.CROP_PAD)
    return common.save(fig, name, out_dir, bbox_inches=crop, pad_inches=0)


def main():
    m = load()
    draw(m)
    print(f"{len(m)} markets")


if __name__ == "__main__":
    main()
