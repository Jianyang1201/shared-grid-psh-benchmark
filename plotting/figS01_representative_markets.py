"""Fig. S1: representative market selection.
a Pearson correlation of daily price spreads (top 4 - bottom 4), markets ordered by cluster with the
medoid first; b average-linkage dendrogram (distance = 1 - correlation) with the k = 4 cut.

Data: results/representative_markets.xlsx (tools/representative_markets.py).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402
from scipy.cluster.hierarchy import dendrogram, set_link_color_palette   # noqa: E402

from plotting import common, style   # noqa: E402
from plotting.colorbrewer import get_cmap   # noqa: E402

S = style.FIGS01
NAME = "figS01_representative_markets"
N_CLUSTERS = 4


def load():
    read = lambda sheet: pd.read_excel(common.RESULTS_DIR / "representative_markets.xlsx", sheet_name=sheet)  # noqa: E731
    corr = read("correlation").set_index("market")
    return corr, read("linkage").to_numpy(dtype=float), read("clusters")


def ordered_markets(clusters):
    """Cluster by cluster, medoid first, then the other members alphabetically."""
    order = []
    for _, g in clusters.groupby("cluster", sort=True):
        medoid = g.loc[g.is_medoid, "market"].item()
        order += [medoid] + sorted(m for m in g.market if m != medoid)
    return order


def cluster_boundaries(order, clusters):
    lookup = clusters.set_index("market").cluster
    return [i - .5 for i in range(1, len(order)) if lookup[order[i]] != lookup[order[i - 1]]]


def cut_height(z, n_clusters):
    return 0.0 if len(z) <= n_clusters else float((z[-n_clusters, 2] + z[-n_clusters + 1, 2]) / 2)


def draw(corr, z, clusters, out_dir=None, name=NAME):
    common.apply_rc(S.rc)
    order = ordered_markets(clusters)
    ordered = corr.loc[order, order]
    cmap, vmin, vmax = ((get_cmap("RdBu").reversed(), -1, 1) if np.nanmin(ordered.values) < 0
                        else (get_cmap("YlGnBu"), 0, 1))

    fig = plt.figure(figsize=S.FIGSIZE, constrained_layout=False)
    gs = fig.add_gridspec(1, 3, **S.GRID)
    ax_heat, cax, ax_den = fig.add_subplot(gs[0, 0]), fig.add_subplot(gs[0, 1]), fig.add_subplot(gs[0, 2])

    im = ax_heat.imshow(ordered.values, cmap=cmap, vmin=vmin, vmax=vmax, interpolation="nearest")
    ax_heat.set_anchor("NW")
    ax_heat.set_xticks(range(len(order)))
    ax_heat.set_yticks(range(len(order)))
    ax_heat.set_xticklabels(order, rotation=90, fontsize=5.4)
    ax_heat.set_yticklabels(order, fontsize=5.4)
    ax_heat.tick_params(length=0, pad=1.5)
    for b in cluster_boundaries(order, clusters):
        ax_heat.axhline(b, color="#2f2f2f", linewidth=0.65)
        ax_heat.axvline(b, color="#2f2f2f", linewidth=0.65)
    for spine in ax_heat.spines.values():
        spine.set_visible(True)
        spine.set_linewidth(0.55)
        spine.set_color("#3a3a3a")

    cbar = fig.colorbar(im, cax=cax)
    cbar.set_label("Pearson correlation", fontsize=6.5)
    cbar.ax.yaxis.set_label_position("left")
    cbar.ax.yaxis.set_ticks_position("left")
    cbar.ax.yaxis.labelpad = 4
    cbar.ax.tick_params(labelsize=5.8, width=0.6, length=2, labelleft=True, labelright=False)
    cbar.outline.set_linewidth(0.55)

    cut = cut_height(z, N_CLUSTERS)
    set_link_color_palette(S.LINK_COLORS)
    try:
        dendrogram(z, labels=list(corr.columns), leaf_rotation=90, leaf_font_size=5.4, color_threshold=cut,
                   above_threshold_color="#4a4a4a", ax=ax_den)
    finally:
        set_link_color_palette(None)
    if cut > 0:
        ax_den.axhline(cut, color="#555555", linestyle=(0, (3, 2)), linewidth=0.75)
    ax_den.set_ylabel("Distance (1 - correlation)")
    ax_den.tick_params(axis="x", length=0, pad=1.5)
    ax_den.tick_params(axis="y", width=0.6, length=2.5)
    ax_den.spines["right"].set_visible(False)
    ax_den.spines["top"].set_visible(False)

    fig.canvas.draw()
    heat_pos, cbar_pos, den_pos = ax_heat.get_position(), cax.get_position(), ax_den.get_position()
    cax.set_position([cbar_pos.x0, heat_pos.y0, cbar_pos.width, heat_pos.height])
    title_y = max(heat_pos.y1, den_pos.y1) + 0.025
    offset = 11 / 72 / fig.get_figwidth()
    kw = {"fontsize": 7.2, "fontweight": "normal", "ha": "left", "va": "bottom"}
    for x, letter, title in ((heat_pos.x0, "a", "Daily price-spread correlation"),
                             (den_pos.x0, "b", "Hierarchical clustering")):
        fig.text(x, title_y, letter, fontsize=7.2, fontweight="bold", ha="left", va="bottom")
        fig.text(x + offset, title_y, title, **kw)
    return common.save(fig, name, out_dir, **S.savefig)


def main():
    draw(*load())


if __name__ == "__main__":
    main()
