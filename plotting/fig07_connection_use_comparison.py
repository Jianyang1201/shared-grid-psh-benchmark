"""Fig. 7: best use of the shared 1 MW connection, 28 markets on one shared vertical axis, sorted by descending G
(ties by country name). All values are 2019-2024 means in kEUR/yr; each case at its own NAB-maximising design.

a  Main comparison: NAB_h(C_h*) and the best alternative use max(pi_PSH, NAB_v(C_v*)) joined by a line; the
   distance between the two points is G = NAB_h(C_h*) - max(pi_PSH, NAB_v(C_v*)). The marker of the best
   alternative shows whether it is wind-PV only (square) or the standalone PSH (circle).
b  Stricter test: dNAB_h = NAB_h(C_h*) - pi_PSH against NAB_v(C_v*) (the earlier panel a); dashed line at 0.
c  Diagnostic: standard benefit-cost ratios BCR_h vs BCR_v, BCR = (B + A + FOM) / (A + FOM), B = dNAB_h or NAB_v,
   A = annualised wind-PV capital cost, FOM = wind-PV fixed O&M; dashed line at break-even BCR = 1.

Renamed from fig07_with_vs_without_psh.py (two panels, now b and c) on 2026-11-25.
Data: results/04_vre_only_design.xlsx, sheet comparison.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
from matplotlib.ticker import MaxNLocator   # noqa: E402
from matplotlib.transforms import ScaledTranslation   # noqa: E402

from core import config   # noqa: E402
from plotting import common, style   # noqa: E402

S = style.FIG07
NAME = "fig07_connection_use_comparison"
TEXT = {
    "legend_h_a": "Hybrid (wind–PV behind existing PSH), NAB$_h$($C_h^*$)",
    "legend_v_a": "Better alternative: wind–PV only, NAB$_v$($C_v^*$)",
    "legend_p_a": "Better alternative: standalone PSH, $\\overline{\\Pi}^{\\mathrm{PSH}}$",
    "legend_r": "Wind–PV only, NAB$_v$",
    "legend_h": "Hybrid (wind–PV behind existing PSH), ΔNAB$_h$",
    "legend_r_c": "Wind–PV only, BCR$_v$",
    "legend_h_c": "Hybrid (wind–PV behind existing PSH), BCR$_h$",
    "xlabel_a": "Annual net benefit (kEUR yr$^{-1}$)\n"
                "$G$ = NAB$_h$($C_h^*$) − max($\\overline{\\Pi}^{\\mathrm{PSH}}$, NAB$_v$($C_v^*$))",
    "xlabel_b": "Annual net benefit of new wind–PV (kEUR yr$^{-1}$)\nΔNAB$_h$ = NAB$_h$ − $\\overline{\\Pi}^{\\mathrm{PSH}}$",
    "xlabel_c": "Benefit–cost ratio, BCR (–)\nadded market revenue /\n(annualized capex + fixed O&M)",
    "title_a": "Gain over the better alternative use ($G$)",
    "title_b": "Stricter test: ΔNAB$_h$ vs NAB$_v$",
    "title_c": "Benefit–cost ratio (diagnostic)",
}


def _read():
    t = common.read_result("04_vre_only_design", "comparison")
    m = t.rename(columns={"dnab_hybrid": "benefit_h", "nab_vre_only": "benefit_r", "bcr_hybrid": "bcr_h",
                          "bcr_vre_only": "bcr_r"})
    m["name"] = m.market.map(config.MARKET_NAMES)
    m["best_alt"] = np.maximum(m.pi_psh, m.benefit_r)
    m["best_alt_is_psh"] = m.pi_psh > m.benefit_r
    m["gain"] = m.nab_hybrid - m.best_alt
    return m


def load():
    """Fig. 7 table, markets sorted by descending G."""
    return _read().sort_values(["gain", "name"], ascending=[False, True]).reset_index(drop=True)


def load_dnab_order():
    """Same table sorted by descending dNAB_h (the order of the earlier Fig. 7); used by figS_bcr_exceptions
    and fig_rolling_horizon so that their market order does not change."""
    return _read().sort_values(["benefit_h", "name"], ascending=[False, True]).reset_index(drop=True)


def key_numbers(m):
    """Numbers quoted in the text (kEUR/yr where money)."""
    g = m.gain / 1000
    return {"markets": len(m), "G_gt_0": int((m.gain > 0).sum()), "G_mean": g.mean(), "G_median": g.median(),
            "G_min": g.min(), "G_min_market": m.market[g.idxmin()], "G_max": g.max(),
            "G_max_market": m.market[g.idxmax()],
            "best_alt_vre_only": int((~m.best_alt_is_psh).sum()), "best_alt_psh": int(m.best_alt_is_psh.sum()),
            "best_alt_psh_markets": ",".join(m.market[m.best_alt_is_psh]),
            "dnab_gt_nab_v": int((m.benefit_h > m.benefit_r).sum()), "bcr_h_gt_bcr_v": int((m.bcr_h > m.bcr_r).sum())}


def _finish_x(ax, reference=None):
    ax.margins(x=.065)
    if reference is not None:
        lo, hi = ax.get_xlim()
        pad = .065 * (hi - lo)
        ax.set_xlim(min(lo, reference - pad), max(hi, reference + pad))
    ax.xaxis.set_major_locator(MaxNLocator(5, steps=[1, 2, 2.5, 5, 10]))
    lo, hi = ax.get_xlim()
    ax.set_xticks([v for v in ax.xaxis.get_major_locator().tick_values(lo, hi) if lo <= v <= hi])


def draw(m, out_dir=None, name=NAME, text=TEXT):
    common.apply_rc(S.rc)
    fig, axes = plt.subplots(1, 3, figsize=S.FIGSIZE, sharey=True)
    fig.subplots_adjust(**S.ADJUST3)
    y = np.arange(len(m))
    c = S.COLORS
    kw = dict(s=17, linewidths=.45, zorder=3)

    # a  NAB_h vs the best alternative, joined; the line length is G
    ax = axes[0]
    for yi, r in zip(y, m.itertuples()):
        ax.plot([r.best_alt / 1000, r.nab_hybrid / 1000], [yi, yi], color="#A9A9A9", lw=.6, zorder=1)
    psh = m.best_alt_is_psh.to_numpy()
    ax.scatter(m.nab_hybrid / 1000, y, marker="D", color=c["H"], label=text["legend_h_a"], **kw)
    ax.scatter(m.best_alt[~psh] / 1000, y[~psh], marker="s", color=c["R"], label=text["legend_v_a"], **kw)
    ax.scatter(m.best_alt[psh] / 1000, y[psh], marker="o", color=c["P"], label=text["legend_p_a"], **kw)

    # b  dNAB_h vs NAB_v (the earlier panel a)
    for field, label, marker, color, dy in (("benefit_r", text["legend_r"], "s", c["R"], -.10),
                                            ("benefit_h", text["legend_h"], "D", c["H"], .10)):
        axes[1].scatter(m[field] / 1000, y + dy, marker=marker, color=color, label=label, **kw)

    # c  BCR_h vs BCR_v (the earlier panel b)
    for yi, r in zip(y, m.itertuples()):
        axes[2].plot([r.bcr_r, r.bcr_h], [yi, yi], color="#A9A9A9", lw=.6, zorder=1)
    axes[2].scatter(m.bcr_r, y, marker="s", color=c["R"], label=text["legend_r_c"], **kw)
    axes[2].scatter(m.bcr_h, y, marker="D", color=c["H"], label=text["legend_h_c"], **kw)

    axes[0].set_yticks(y, m.market)
    axes[0].tick_params(axis="y", pad=2.0, length=2.6)
    for a in axes[1:]:
        a.tick_params(axis="y", left=False, labelleft=False)
    legend_kw = dict(loc="lower left", bbox_to_anchor=(0, 1), borderaxespad=0, handletextpad=.35,
                     columnspacing=.65, labelspacing=.2, handlelength=1.0, borderpad=0, ncol=1)
    shift = ScaledTranslation(0, 5 / 72, fig.dpi_scale_trans)
    for letter, key, reference, a in zip("abc", "abc", (None, 0.0, 1.0), axes):
        a.set_xlabel(text[f"xlabel_{key}"], labelpad=3.5, linespacing=1.1)
        if reference is not None:
            a.axvline(reference, color="#777777", ls=(0, (3.2, 2.4)), lw=.65, zorder=0)
        a.grid(axis="y", color="#ECECEC", lw=.30)
        a.set_axisbelow(True)
        a.set_ylim(len(m) - .5, -.5)
        a.tick_params(axis="x", pad=2.0, length=2.6)
        _finish_x(a, reference)
        a.legend(bbox_transform=a.transAxes + shift, **legend_kw)
    # title blocks on one line above the tallest legend: letter in bold, short phrase in regular weight
    fig.canvas.draw()
    top = max(a.get_legend().get_window_extent().transformed(a.transAxes.inverted()).y1 for a in axes)
    for letter, key, a in zip("abc", "abc", axes):
        a.annotate(letter, xy=(0, top), xycoords="axes fraction", xytext=(0, 5), textcoords="offset points",
                   fontweight="bold", fontsize=8, va="bottom")
        a.annotate(text[f"title_{key}"], xy=(0, top), xycoords="axes fraction", xytext=(10, 5),
                   textcoords="offset points", fontweight="normal", fontsize=7.4, va="bottom")
    fig.canvas.draw()
    crop = fig.get_tightbbox(fig.canvas.get_renderer()).padded(S.CROP_PAD)
    return common.save(fig, name, out_dir, bbox_inches=crop, pad_inches=0)


def main():
    m = load()
    draw(m)
    return key_numbers(m)


if __name__ == "__main__":
    print(main())
