"""Fig. 6, single-map version (kept for comparison): map of the hybrid design C_h* per market, coloured by
wind share (wind-dominant > 0.65, balanced 0.35-0.65, PV-dominant < 0.35), labelled wind/PV in MW.

This was fig06_design_map.py until 2026-11-23; the manuscript Fig. 6 is now the two-panel version
(fig06_design_map.py), which imports the colour mapping, borders and projection from this module.
Data: results/03_hybrid_design.xlsx, sheet summary (market, wind_mw, pv_mw); data/shp.
Output: figures/fig06_design_map_single.pdf/.png
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import geopandas as gpd   # noqa: E402
import matplotlib.colors as mcolors   # noqa: E402
import matplotlib.patheffects as pe   # noqa: E402
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402
from matplotlib.patches import Rectangle   # noqa: E402
from shapely.geometry import box   # noqa: E402

from plotting import common, style   # noqa: E402

S = style.FIG06
NAME = "fig06_design_map_single"
SHAPE_ISO2 = {"UK": "GB"}
NEAR_ZERO = 1e-9


def load():
    """market, wind, pv of C_h*."""
    t = common.read_result("03_hybrid_design", "summary")
    return t[["market", "wind_mw", "pv_mw"]].rename(columns={"market": "Country", "wind_mw": "wind", "pv_mw": "pv"})


def classify(wind_share):
    if np.isnan(wind_share):
        return "none"
    return "wind" if wind_share >= 0.65 else "pv" if wind_share <= 0.35 else "balanced"


def class_position(wind_share, category):
    if category == "wind":
        return float(np.clip((wind_share - 0.65) / 0.35, 0, 1))
    if category == "balanced":
        return float(np.clip((wind_share - 0.35) / 0.30, 0, 1))
    if category == "pv":
        return float(np.clip(wind_share / 0.35, 0, 1))
    return np.nan


def fill_color(category, position):
    if category == "none":
        return S.NO_RE_COLOR
    cmap = mcolors.LinearSegmentedColormap.from_list("class_gradient", S.PALETTES[category], N=256)
    return mcolors.to_hex(cmap(np.clip(position, 0, 1)))


def boundaries(countries):
    """Natural Earth admin-0 polygons matched on ISO A2 and clipped to the European view."""
    ne = gpd.read_file(common.SHP_FILE)
    clip = box(*S.EUROPE_CLIP_BOUNDS)
    rows = []
    for country in sorted(countries):
        code = SHAPE_ISO2.get(country, country)
        mask = pd.Series(False, index=ne.index)
        for field in ("ISO_A2", "ISO_A2_EH", "WB_A2"):
            if field in ne.columns:
                mask |= ne[field].map(lambda v: str(v).strip().upper()).eq(code)
        geoms = [g.intersection(clip) for g in ne.loc[mask].geometry if g is not None and not g.is_empty]
        geoms = [g for g in geoms if not g.is_empty]
        union = gpd.GeoSeries(geoms, crs=ne.crs).union_all()
        rows.append({"zone_id": country, "geometry": union if union.is_valid else union.buffer(0)})
    return gpd.GeoDataFrame(rows, geometry="geometry", crs=ne.crs)


def prepare(capacity):
    capacity = capacity.copy()
    total = capacity.wind + capacity.pv
    capacity["wind_share"] = np.where(total <= NEAR_ZERO, np.nan, capacity.wind / total.where(total > NEAR_ZERO))
    capacity["cat"] = capacity.wind_share.map(classify)
    gdf = boundaries(capacity.Country).merge(capacity, left_on="zone_id", right_on="Country", how="left")
    gdf["cat"] = pd.Categorical(gdf["cat"].fillna("none"), categories=S.CLASS_ORDER, ordered=True)
    gdf["fill_color"] = [fill_color(c, class_position(s, c)) for c, s in zip(gdf["cat"], gdf.wind_share)]
    return gdf.to_crs(S.PLOT_CRS)


def plot_design_map(ax, gdf):
    landmass = gdf.dissolve()
    landmass.plot(ax=ax, color=S.BASEMAP_FILL, edgecolor="none", zorder=0)
    for category in ["none", "pv", "balanced", "wind"]:
        subset = gdf[gdf["cat"] == category]
        if not subset.empty:
            subset.plot(ax=ax, color=subset["fill_color"], edgecolor=S.INTERIOR_EDGE_COLOR,
                        linewidth=S.INTERIOR_EDGE_WIDTH, zorder=1)
    landmass.boundary.plot(ax=ax, color=S.OUTLINE_COLOR, linewidth=S.OUTLINE_WIDTH, zorder=2)


def draw_labels(ax, gdf):
    halo = [pe.withStroke(linewidth=2.4, foreground=S.BACKGROUND_COLOR)]
    for _, row in gdf.iterrows():
        if pd.isna(row.get("Country")):
            continue
        point = row.geometry.representative_point()
        cid = row["zone_id"]
        layout = S.LABEL_LAYOUTS.get(cid, {"offset": (0, 0), "ha": "center"})
        dx, dy = layout["offset"]
        ldx, ldy = S.COUNTRY_LABEL_OFFSETS.get(cid, (0, 0))
        cdx, cdy = S.COUNTRY_CODE_OFFSETS.get(cid, (0, 0))
        vdx, vdy = S.VALUE_TEXT_OFFSETS.get(cid, (0, 0))
        code_xy = (dx + ldx + cdx, dy + ldy + cdy + 4)
        value_xy = (dx + ldx + vdx, dy + ldy + vdy - 4)
        arrowprops = None
        if code_xy[0] or code_xy[1]:
            arrowprops = {"arrowstyle": "-", "lw": 0.55, "color": "#93988F", "shrinkA": 0, "shrinkB": 4,
                          "connectionstyle": "arc3"}
        code = ax.annotate(cid, xy=(point.x, point.y), xycoords="data", xytext=code_xy, textcoords="offset points",
                           ha=layout["ha"], va="bottom", fontsize=7.7, fontweight="semibold", color="#1F2320",
                           arrowprops=arrowprops, annotation_clip=False, zorder=5)
        code.set_path_effects(halo)
        value = ax.annotate(f"{row['wind']:.1f}/{row['pv']:.1f}", xy=(point.x, point.y), xycoords="data",
                            xytext=value_xy, textcoords="offset points", ha=layout["ha"], va="top", fontsize=6.2,
                            color="#59605B", annotation_clip=False, zorder=5)
        value.set_path_effects(halo)


def draw_gradient_swatch(ax, x0, y0, width, height, colors, label, vmin, vmax):
    cmap = mcolors.LinearSegmentedColormap.from_list(label, colors, N=256)
    ax.imshow(np.linspace(0, 1, 256).reshape(1, -1), extent=(x0, x0 + width, y0, y0 + height),
              transform=ax.transAxes, cmap=cmap, interpolation="bicubic", aspect="auto", zorder=10)
    ax.text(x0, y0 + height + 0.018, label, transform=ax.transAxes, ha="left", va="bottom", fontsize=8.6,
            color="#30342F")
    ax.text(x0, y0 - 0.020, f"{vmin:.2f}", transform=ax.transAxes, ha="left", va="top", fontsize=7.8,
            color="#6A706A")
    ax.text(x0 + width, y0 - 0.020, f"{vmax:.2f}", transform=ax.transAxes, ha="right", va="top", fontsize=7.8,
            color="#6A706A")


def draw_legend(fig, no_re):
    ax = fig.add_axes(S.LEGEND_AX)
    ax.set_facecolor(S.BACKGROUND_COLOR)
    ax.set_axis_off()
    ax.text(0.0, 0.965, "Wind share", ha="left", va="bottom", fontsize=9.6, fontweight="semibold",
            color="#232620", transform=ax.transAxes)
    draw_gradient_swatch(ax, 0.0, 0.75, 0.74, 0.075, S.PALETTES["wind"], S.CLASS_LABELS["wind"], 0.65, 1.00)
    draw_gradient_swatch(ax, 0.0, 0.56, 0.74, 0.075, S.PALETTES["balanced"], S.CLASS_LABELS["balanced"], 0.35, 0.65)
    draw_gradient_swatch(ax, 0.0, 0.37, 0.74, 0.075, S.PALETTES["pv"], S.CLASS_LABELS["pv"], 0.00, 0.35)
    y = 0.305
    for heading, lines in S.LEGEND_NOTE_BLOCKS:
        ax.text(0.0, y, heading, transform=ax.transAxes, ha="left", va="top", fontsize=S.LEGEND_NOTE_HEADER_SIZE,
                fontweight="semibold", color="#30342F")
        y -= 0.043
        for line in lines:
            ax.text(0.0, y, line, transform=ax.transAxes, ha="left", va="top", fontsize=S.LEGEND_NOTE_BODY_SIZE,
                    color="#30342F")
            y -= 0.039
        y -= 0.023
    if no_re:
        ax.add_patch(Rectangle((0.0, 0.045), 0.14, 0.065, transform=ax.transAxes, facecolor=S.NO_RE_COLOR,
                               edgecolor="none"))
        ax.text(0.18, 0.0775, S.CLASS_LABELS["none"], transform=ax.transAxes, ha="left", va="center", fontsize=8.6,
                color="#30342F")


def draw(capacity, out_dir=None, name=NAME):
    common.apply_rc(S.rc)
    gdf = prepare(capacity)
    fig, ax = plt.subplots(figsize=S.FIGSIZE, facecolor=S.BACKGROUND_COLOR)
    fig.patch.set_facecolor(S.BACKGROUND_COLOR)
    ax.set_facecolor(S.BACKGROUND_COLOR)
    plot_design_map(ax, gdf)
    draw_labels(ax, gdf)
    draw_legend(fig, bool(((capacity.wind + capacity.pv) <= 1e-6).any()))
    xmin, ymin, xmax, ymax = gdf.total_bounds
    dx, dy = xmax - xmin, ymax - ymin
    ax.set_xlim(xmin - 0.018 * dx, xmax + 0.018 * dx)
    ax.set_ylim(ymin - 0.018 * dy, ymax + 0.018 * dy)
    ax.set_axis_off()
    ax.set_aspect("equal")
    fig.subplots_adjust(**S.ADJUST)
    return common.save(fig, name, out_dir, **S.savefig)


def main():
    draw(load())


if __name__ == "__main__":
    main()
