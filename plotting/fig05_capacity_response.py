"""Fig. 5: capacity response of the 4 representative markets (ES, CZ, UK, IE) on the 7x7 sweep grid.
Fill: dNAB_h = NAB_h - pi_PSH (kEUR/yr, one colour scale shared by all 28 markets); star: the NAB-maximising
design C_h*. Manuscript Fig. 5 (fig05_capacity_response, since 2026-11-25): contours of the benefit-cost ratio
BCR_h = (dNAB_h + A + FOM) / (A + FOM) at each grid point (A, FOM: wind-PV annualised capex and fixed O&M;
undefined at the (0, 0) point). Variant fig05_capacity_response_psh_profit (the main version before
2026-11-25): contours of the PSH arbitrage profit within hybrid dispatch (kEUR/yr); open diamond: grid point
of maximum PSH arbitrage profit (shown when the maxima are spatially distinct).

Fig. S2 (all 28 markets)
reuses draw() with the compact style, see figS02_capacity_response_all.py.
Data: results/02_hybrid_sweep.xlsx (points), results/03_hybrid_design.xlsx (summary).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib as mpl   # noqa: E402
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
from matplotlib import patheffects   # noqa: E402
from matplotlib.lines import Line2D   # noqa: E402
from matplotlib.ticker import MaxNLocator   # noqa: E402

from core import config   # noqa: E402
from plotting import common, style   # noqa: E402
from plotting.colorbrewer import get_cmap   # noqa: E402

NAME = "fig05_capacity_response"
FILL_LABEL = "Increase in net annualized benefit, ΔNAB$_h$ (kEUR yr$^{-1}$)"
CONTOURS = {
    "profit": "PSH arbitrage profit (kEUR yr$^{-1}$)",
    "bcr": "Benefit–cost ratio, BCR$_h$ (–)",
}
STAR_LABEL = "Optimized design $C_h^*$"
COLORBAR_TICKS = (-400, -200, 0, 200, 400)   # kEUR/yr; the extremes (-429, 520) are not labelled
MAX_LABEL = "maximum PSH arbitrage profit"


def load():
    """Sweep points (market, wind, pv, fill, profit, bcr; amounts in kEUR/yr) and C_h* per market."""
    p = common.read_result("02_hybrid_sweep", "points")
    sweep = p.assign(fill=p.dnab_hybrid / 1000, profit=p.psh_arbitrage_profit / 1000, bcr=p.bcr_hybrid)[
        ["market", "wind_mw", "pv_mw", "fill", "profit", "bcr"]]
    optima = common.read_result("03_hybrid_design", "summary").set_index("market")[["wind_mw", "pv_mw"]]
    return sweep, optima


def capacity_edges(values):
    values = np.asarray(sorted(np.unique(values.astype(float))))
    mids = (values[:-1] + values[1:]) / 2
    return np.concatenate([[values[0] - (mids[0] - values[0])], mids, [values[-1] + (values[-1] - mids[-1])]])


def grid(sweep, market, key):
    pivot = sweep[sweep.market == market].pivot_table(index="pv_mw", columns="wind_mw", values=key,
                                                      aggfunc="mean", dropna=False)
    pivot = pivot.sort_index().sort_index(axis=1)
    return pivot.columns.to_numpy(float), pivot.index.to_numpy(float), pivot.to_numpy(float)


def maximum_assessment(sweep, markets):
    """Show the PSH-profit maximum marker only when the maxima are spatially distinct (old rule)."""
    records = {}
    for m in markets:
        sub = sweep[sweep.market == m]
        row = sub.loc[sub.profit.idxmax()]
        records[m] = (float(row.wind_mw), float(row.pv_mw))
    points = np.array(list(records.values()))
    near_origin = np.linalg.norm(points, axis=1) <= 0.5
    distances = np.linalg.norm(points[:, None, :] - points[None, :, :], axis=-1)
    return bool(distances.max() >= 1.0 and near_origin.mean() < 0.75), records


def informative_levels(values, max_levels=5, compact=False, fallback_decimals=None):
    """Short set of round, range-based contour levels including the zero crossing (old rule).

    fallback_decimals rounds the evenly spaced fallback levels (used for BCR_h, whose flat surfaces
    can leave no round level set; the old rule would label e.g. 1.98415).
    """
    finite = values[np.isfinite(values)]
    lo, hi = float(finite.min()), float(finite.max())
    if not lo < hi:
        return np.array([])
    choices = []
    for bins in range(3, 10):
        ticks = MaxNLocator(nbins=bins, steps=[1, 1.5, 2, 2.5, 3, 4, 5, 10]).tick_values(lo, hi)
        upper_margin = 0.16 if compact else 0.035
        levels = ticks[(ticks > lo + 0.035 * (hi - lo)) & (ticks < hi - upper_margin * (hi - lo))]
        if lo < 0 < hi:
            levels = np.unique(np.r_[levels, 0.0])
            if not np.any(levels < 0) and (not compact or abs(lo) > 0.10 * (hi - lo)):
                negative = MaxNLocator(nbins=2, steps=[1, 2, 2.5, 5, 10]).tick_values(lo, 0)
                negative = negative[(negative > lo) & (negative < 0)]
                if len(negative):
                    levels = np.unique(np.r_[levels, negative[len(negative) // 2]])
        if not (3 <= len(levels) <= max_levels):
            continue
        coverage = float((levels[-1] - levels[0]) / (hi - lo))
        choices.append((3.0 * min(len(levels), max_levels) + coverage, levels))
    if choices:
        return max(choices, key=lambda item: item[0])[1]
    levels = np.linspace(lo, hi, max_levels + 2)[1:-1]
    if lo < 0 < hi:
        levels[np.argmin(np.abs(levels))] = 0
    if fallback_decimals is not None:
        levels = np.round(levels, fallback_decimals)
    return np.unique(levels)


def label_positions(curves, wind, pv, star, compact=False, relaxed=False):
    """One uncluttered label position per drawn contour (old rule); relaxed halves the clearances."""
    positions, retained = [], []
    factor = 0.5 if relaxed else 1.0
    border_min = (0.47 if compact else 0.28) * factor
    star_clearance = (0.82 if compact else 0.52) * factor
    label_clearance = (1.00 if compact else 0.75) * factor
    centre = np.array([(wind[0] + wind[-1]) / 2, (pv[0] + pv[-1]) / 2])
    for level, segments in zip(curves.levels, curves.allsegs):
        candidates = []
        for segment in segments:
            if len(segment) < 2:
                continue
            arc = np.r_[0, np.cumsum(np.linalg.norm(np.diff(segment, axis=0), axis=1))]
            if arc[-1] <= 0:
                continue
            for distance in np.linspace(0.04, 0.96, 101) * arc[-1]:
                point = np.array([np.interp(distance, arc, segment[:, k]) for k in (0, 1)])
                x, y = point
                border = min(x - wind[0], wind[-1] - x, y - pv[0], pv[-1] - y)
                separation = min((np.linalg.norm(point - q) for q in positions), default=2)
                if border < border_min or np.linalg.norm(point - star) < star_clearance or separation < label_clearance:
                    continue
                candidates.append((-np.linalg.norm(point - centre) + 0.25 * min(separation, 2), point))
        if candidates:
            positions.append(max(candidates, key=lambda item: item[0])[1])
            retained.append(level)
    return np.array(retained), [tuple(point) for point in positions]


def panel_letter(index):
    text, index = "", index + 1
    while index:
        index, remainder = divmod(index - 1, 26)
        text = chr(97 + remainder) + text
    return text


def draw(sweep, optima, markets, shape, S, contour="profit", out_dir=None, name=NAME, fill_label=FILL_LABEL,
         contour_label=None, star_label=STAR_LABEL):
    """sweep: market, wind_mw, pv_mw, fill, profit[, bcr]; optima: index market, columns wind_mw, pv_mw."""
    common.apply_rc(S.rc)
    contour_label = contour_label or CONTOURS[contour]
    show_max, maxima = maximum_assessment(sweep, markets)
    finite = sweep.fill.replace([np.inf, -np.inf], np.nan).dropna()
    lo, hi = float(finite.min()), float(finite.max())          # one scale shared by all markets
    # diverging fill: white at dNAB_h = 0, each side stretched to its own extreme
    norm = (mpl.colors.TwoSlopeNorm(vmin=lo, vcenter=0.0, vmax=hi) if lo < 0 < hi
            else mpl.colors.Normalize(vmin=lo, vmax=hi))
    cmap = get_cmap(S.CMAP)
    fig, axes = plt.subplots(*shape, figsize=(S.width_in, S.height_in), sharex=True, sharey=True,
                             constrained_layout=False)
    fig.subplots_adjust(**S.ADJUST)
    for idx, (ax, market) in enumerate(zip(axes.ravel(), markets)):
        wind, pv, fill = grid(sweep, market, "fill")
        values = grid(sweep, market, contour)[2]
        mesh = ax.pcolormesh(capacity_edges(wind), capacity_edges(pv), fill, shading="flat", cmap=cmap, norm=norm,
                             edgecolors="face", linewidth=0.05, antialiased=False, rasterized=False, zorder=1)
        ax.set_xlim(wind[0], wind[-1])
        ax.set_ylim(pv[0], pv[-1])
        ax.set_aspect("equal", adjustable="box")
        point = optima.loc[market, ["wind_mw", "pv_mw"]].to_numpy(float)
        masked = np.ma.masked_invalid(values)
        levels = informative_levels(values, S.max_contours, S.compact, fallback_decimals=1 if contour == "bcr" else None)
        trial = ax.contour(wind, pv, masked, levels=levels, colors="black", linewidths=S.contour_width,
                           linestyles="solid", corner_mask=False)
        retained, locations = label_positions(trial, wind, pv, point, S.compact)
        if len(retained) < 3:          # flatter surfaces (e.g. BCR_h): relax the label clearances
            retained, locations = label_positions(trial, wind, pv, point, S.compact, relaxed=True)
        trial.remove()
        if len(retained):
            curves = ax.contour(wind, pv, masked, levels=retained, colors="#202020", linewidths=S.contour_width,
                                linestyles="solid", corner_mask=False, zorder=3)
            curves.set_path_effects([patheffects.Stroke(linewidth=S.contour_keyline_width, foreground="white"),
                                     patheffects.Normal()])
            labels = ax.clabel(curves, levels=retained, manual=locations, inline=True,
                               inline_spacing=1.8 if S.compact else 2.5, fontsize=S.contour_label_size,
                               fmt=lambda value: f"{value:g}".replace("-", "−"), use_clabeltext=True)
            for label in labels:
                label.set_bbox({"facecolor": "white", "edgecolor": "none", "pad": 0.10})
        ax.scatter(*point, marker="*", s=S.star_size, facecolor="black", edgecolor="white",
                   linewidth=0.38 if S.compact else 0.50, zorder=7, clip_on=False)
        if show_max:
            ax.scatter(*maxima[market], marker="D", s=S.star_size * 0.6, facecolor="none", edgecolor="#202020",
                       linewidth=0.7, zorder=7, clip_on=False)
        ax.text(0, 1.035, panel_letter(idx), transform=ax.transAxes, ha="left", va="bottom", fontsize=S.panel_size,
                fontweight="bold")
        ax.annotate(market, xy=(0, 1.035), xycoords="axes fraction", xytext=(14 if S.compact else 11.5, 0),
                    textcoords="offset points", ha="left", va="bottom", fontsize=S.panel_size, fontweight="normal",
                    annotation_clip=False)
        ax.set_xticks(wind if not S.compact else wind[::2])
        ax.set_yticks(pv if not S.compact else pv[::2])
        ax.tick_params(labelsize=S.tick_size, pad=1.5 if S.compact else 2.2, width=0.45, length=2.0)
        for spine in ax.spines.values():
            spine.set_linewidth(0.45)
    if S.compact:
        fig.text(0.475, 0.009, "Wind capacity (MW per 1 MW PSH)", ha="center", va="bottom", fontsize=S.font_size)
        fig.text(0.010, 0.49, "PV capacity (MW per 1 MW PSH)", rotation=90, ha="left", va="center",
                 fontsize=S.font_size)
    else:
        for ax in axes[-1]:
            ax.set_xlabel("Wind capacity (MW per 1 MW PSH)", fontsize=S.font_size, labelpad=4)
        for ax in axes[:, 0]:
            ax.set_ylabel("PV capacity (MW per 1 MW PSH)", fontsize=S.font_size, labelpad=4)
    handles = [Line2D([], [], color="#202020", lw=S.contour_width, label=contour_label),
               Line2D([], [], color="black", marker="*", markersize=7, linestyle="none", label=star_label)]
    if show_max:
        handles.append(Line2D([], [], color="#202020", marker="D", markerfacecolor="none", linestyle="none",
                              label=MAX_LABEL))
    fig.legend(handles=handles, ncol=len(handles), **S.LEGEND)
    cbar = fig.colorbar(mesh, cax=fig.add_axes(S.COLORBAR_RECT))
    cbar.solids.set_rasterized(False)
    cbar.solids.set_edgecolor("face")
    cbar.set_label(fill_label, fontsize=7.0 if S.compact else 7.6, labelpad=6)
    ticks = [v for v in COLORBAR_TICKS if norm.vmin <= v <= norm.vmax]   # round ticks only; no data-extreme end labels
    cbar.set_ticks(ticks, labels=[f"{v:.0f}".replace("-", "−") for v in ticks])
    cbar.ax.tick_params(labelsize=6.2 if S.compact else 7.0, width=0.45, length=2.0)
    cbar.outline.set_linewidth(0.45)
    return common.save(fig, name, out_dir, **S.savefig)


def main():
    sweep, optima = load()
    markets = list(config.REPRESENTATIVE_MARKETS)
    # Manuscript Fig. 5 (R1, 2026-11-25) is the BCR_h-contour version under the plain name; the PSH-profit
    # contour version is kept as *_psh_profit.
    for contour, suffix in (("bcr", ""), ("profit", "_psh_profit")):
        draw(sweep, optima, markets, (2, 2), style.FIG05, contour=contour, name=NAME + suffix)


if __name__ == "__main__":
    main()
