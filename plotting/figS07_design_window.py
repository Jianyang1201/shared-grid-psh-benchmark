"""Fig. S7: design-window sensitivity of the hybrid design.
a, b wind and PV capacity of the six single-year designs C_y, their mean and the joint 2019-2024
design C_h*; c NAB_h per year: single-year design in its own year ("yy-1Y") next to the joint design
in the same year ("yy-J"), plus the six-year means. Colour scale of c centred at zero, saturated at
the 98th percentile of |NAB| (old rule).

Data: results/sensitivity_design_window.xlsx
(designs: wind_mw, pv_mw, nab_in_sample; evaluation: NAB of the joint design per year).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib as mpl   # noqa: E402
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402
from matplotlib.colors import TwoSlopeNorm   # noqa: E402

from core import config   # noqa: E402
from plotting import common, style   # noqa: E402
from plotting.colorbrewer import get_cmap   # noqa: E402

S = style.FIGS07
NAME = "figS07_design_window"
YEARS = list(config.YEARS)
TEXT = {"c_title": "Wind–PV–PSH net annualized benefit, NAB$_h$", "nab_cbar": "NAB (kEUR/yr)"}


def load():
    """wind, pv: market x [years..., 'Mean 1Y', 'Joint'] (MW); nab: market x ['yy-1Y', 'yy-J'..., 'Mean-1Y', 'Mean-J'] (kEUR/yr)."""
    d = common.read_result("sensitivity_design_window", "designs")
    d["design"] = d.design.astype(str)
    e = common.read_result("sensitivity_design_window", "evaluation")
    e = e[e.design.astype(str) == "joint"]
    labels = {str(y): str(y) for y in YEARS} | {"mean_1y": "Mean 1Y", "joint": "Joint"}
    cap = d[d.design.isin(labels)].assign(design=lambda t: t.design.map(labels))
    wind = cap.pivot(index="market", columns="design", values="wind_mw").reindex(config.MARKETS)[list(labels.values())]
    pv = cap.pivot(index="market", columns="design", values="pv_mw").reindex(config.MARKETS)[list(labels.values())]
    one_y = d[d.design.isin([str(y) for y in YEARS])].pivot(index="market", columns="design", values="nab_in_sample")
    one_y = one_y.reindex(index=config.MARKETS, columns=[str(y) for y in YEARS]) / 1000
    joint = e.pivot(index="market", columns="year", values="nab_hybrid").reindex(index=config.MARKETS, columns=YEARS) / 1000
    nab = pd.DataFrame(index=list(config.MARKETS))
    for y in YEARS:
        nab[f"{str(y)[-2:]}-1Y"] = one_y[str(y)]
        nab[f"{str(y)[-2:]}-J"] = joint[y]
    nab["Mean-1Y"], nab["Mean-J"] = one_y.mean(axis=1), joint.mean(axis=1)
    return wind, pv, nab


def norm_center_zero(data):
    finite = data.to_numpy(dtype=float)
    finite = finite[np.isfinite(finite)]
    if finite.size == 0:
        return TwoSlopeNorm(vmin=-1.0, vcenter=0.0, vmax=1.0)
    robust, actual = float(np.nanpercentile(np.abs(finite), 98)), float(np.nanmax(np.abs(finite)))
    max_abs = max(robust, 1.0)
    if actual <= max_abs * 1.08:
        max_abs = actual
    return TwoSlopeNorm(vmin=-max_abs, vcenter=0.0, vmax=max_abs)


def heatmap(ax, data, cmap_name, vmin=None, vmax=None, norm=None, show_ylabels=True, grid_linewidth=0.11):
    cmap = get_cmap(cmap_name).copy()
    cmap.set_bad("#f0f0f0")
    mesh = ax.pcolormesh(np.ma.masked_invalid(data.to_numpy(dtype=float)), cmap=cmap,
                         vmin=None if norm is not None else vmin, vmax=None if norm is not None else vmax, norm=norm,
                         edgecolors="#fbfbfb", linewidth=grid_linewidth, shading="flat", rasterized=False)
    ax.set_xlim(0, data.shape[1])
    ax.set_ylim(data.shape[0], 0)
    ax.set_aspect("auto")
    ax.set_xticks(np.arange(data.shape[1]) + 0.5)
    ax.set_xticklabels(data.columns)
    ax.set_yticks(np.arange(data.shape[0]) + 0.5)
    ax.set_yticklabels(data.index if show_ylabels else [])
    ax.tick_params(axis="both", length=0)
    for spine in ax.spines.values():
        spine.set_visible(False)
    return mesh


def _colorbar(cbar, label):
    cbar.outline.set_linewidth(0.4)
    cbar.ax.tick_params(length=2.0, width=0.4, labelsize=6.7, pad=1.5)
    cbar.set_label(label, labelpad=4.0, fontsize=7.5)


def _title(ax, letter, title):
    ax.set_title(rf"$\bf{{{letter}}}$ {title}", loc="left", pad=2.5, fontsize=8.4, fontweight="normal")


def _xticks(ax, rotation=32):
    ax.tick_params(axis="x", labelrotation=rotation, pad=2.0)
    for label in ax.get_xticklabels():
        label.set_ha("right")
        label.set_rotation_mode("anchor")


def _capacity_separators(ax):
    ax.axvline(6, color="#4a4a4a", linewidth=0.55)
    ax.axvline(7, color="#2f2f2f", linewidth=0.65)


def draw(wind, pv, nab, out_dir=None, name=NAME, text=TEXT):
    common.apply_rc(S.rc)
    capacity_vmax = float(np.ceil(np.nanmax([wind.to_numpy(float), pv.to_numpy(float)]) * 2.0) / 2.0)
    nab_norm = norm_center_zero(nab)
    values = nab.to_numpy(dtype=float)
    extend = "both" if np.nanmin(values) < nab_norm.vmin or np.nanmax(values) > nab_norm.vmax else "neither"

    fig = plt.figure(figsize=S.FIGSIZE, constrained_layout=False)
    gs = fig.add_gridspec(2, 3, **S.GRID)
    ax_wind, ax_pv, ax_cap_cbar = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1]), fig.add_subplot(gs[0, 2])
    ax_nab, ax_nab_cbar = fig.add_subplot(gs[1, 0:2]), fig.add_subplot(gs[1, 2])

    mesh = heatmap(ax_wind, wind, S.CAPACITY_CMAP, vmin=0.0, vmax=capacity_vmax, grid_linewidth=0.10)
    _capacity_separators(ax_wind)
    _xticks(ax_wind)
    _title(ax_wind, "a", "Wind capacity")
    heatmap(ax_pv, pv, S.CAPACITY_CMAP, vmin=0.0, vmax=capacity_vmax, show_ylabels=False, grid_linewidth=0.10)
    _capacity_separators(ax_pv)
    _xticks(ax_pv)
    _title(ax_pv, "b", "PV capacity")
    ax_pv.tick_params(axis="y", left=False)
    _colorbar(fig.colorbar(mesh, cax=ax_cap_cbar), "Capacity (MW)")

    nab_mesh = heatmap(ax_nab, nab, S.NAB_CMAP, norm=nab_norm, grid_linewidth=0.095)
    for x in (2, 4, 6, 8, 10):        # thin lines close each yearly 1Y/J pair; stronger lines isolate the means
        ax_nab.axvline(x, color="#6f6f6f", linewidth=0.42)
    ax_nab.axvline(12, color="#303030", linewidth=0.68)
    ax_nab.axvline(13, color="#303030", linewidth=0.55)
    _xticks(ax_nab)
    _title(ax_nab, "c", text["c_title"])
    _colorbar(fig.colorbar(nab_mesh, cax=ax_nab_cbar, extend=extend), text["nab_cbar"])
    for ax in (ax_wind, ax_pv, ax_nab):
        ax.set_xlabel("")
        ax.set_ylabel("")
    return common.save(fig, name, out_dir, **S.savefig)


def main():
    draw(*load())


if __name__ == "__main__":
    main()
