"""Fig. 2: case scope and inputs. a 28 markets; b wind, PV and PSH connected through a collector substation;
c-e annual mean wind CF, PV CF and day-ahead price per market and year.

The schematic (data/external/fig2_b.pdf, a Visio export; not distributed with the repository) is cropped
to its drawing (a page frame is ignored) and rasterised at 650 dpi of its printed size in panel b; the map
reads only data/shp (all 28 markets came from it).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import geopandas as gpd   # noqa: E402
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402
import pypdfium2 as pdfium   # noqa: E402
from matplotlib.colors import BoundaryNorm   # noqa: E402
from matplotlib.ticker import MaxNLocator, NullLocator   # noqa: E402
from mpl_toolkits.axes_grid1 import make_axes_locatable   # noqa: E402
from shapely.geometry import box   # noqa: E402
from shapely.ops import unary_union   # noqa: E402

from core import config, data   # noqa: E402
from plotting import common, style   # noqa: E402
from plotting.colorbrewer import get_cmap   # noqa: E402

S = style.FIG02
NAME = "fig02_case_inputs"
SCHEMATIC_PDF = common.EXTERNAL_DIR / "fig2_b.pdf"
ISO3 = {"AT": "AUT", "BE": "BEL", "BG": "BGR", "CH": "CHE", "CZ": "CZE", "DE": "DEU", "DK": "DNK", "EE": "EST",
        "ES": "ESP", "FI": "FIN", "FR": "FRA", "GR": "GRC", "HR": "HRV", "HU": "HUN", "IE": "IRL", "IT": "ITA",
        "LT": "LTU", "LU": "LUX", "LV": "LVA", "NL": "NLD", "NO": "NOR", "PL": "POL", "PT": "PRT", "RO": "ROU",
        "SE": "SWE", "SI": "SVN", "SK": "SVK", "UK": "GBR"}
MATCH_FIELDS = ("ISO_A2", "ISO_A2_EH", "CNTR_ID", "ADM0_A3", "ADM0_A3_US", "ADM0_A3_GB", "ADM0_A3_UN", "ISO_A3",
                "ISO_A3_EH", "ADM0_ISO", "WB_A2", "WB_A3", "NAME", "NAME_EN", "NAME_LONG", "ADMIN")


def load():
    """Annual means per market and year: wind CF (%), PV CF (%), price (EUR/MWh)."""
    markets = data.load()
    frames = {}
    for key, attr, scale in (("wind", "wind", 100), ("pv", "pv", 100), ("price", "price", 1)):
        frames[key] = pd.DataFrame({m: getattr(md, attr).mean(axis=1) * scale for m, md in markets.items()},
                                   index=list(config.YEARS)).T.reindex(config.MARKETS)
    return frames


def study_area():
    """Country polygons from Natural Earth admin-0, clipped to the European view, in EPSG:3035."""
    source = gpd.read_file(common.SHP_FILE).to_crs("EPSG:4326")
    records = []
    for country in config.MARKETS:
        values = {country, ISO3[country], config.MARKET_NAMES[country]}
        if country == "UK":
            values |= {"GB", "GBR", "United Kingdom", "Great Britain"}
        values = {v.upper() for v in values}
        mask = pd.Series(False, index=source.index)
        for field in MATCH_FIELDS:
            if field in source.columns:
                mask |= source[field].astype(str).str.strip().str.upper().isin(values)
        geometry = unary_union([g.buffer(0) for g in source.loc[mask].geometry.dropna()])
        clipped = geometry.intersection(box(*S.EUROPE_VIEW_BOUNDS)).buffer(0)
        records.append({"country": country, "geometry": clipped if not clipped.is_empty else geometry})
    return gpd.GeoDataFrame(records, crs="EPSG:4326").to_crs("EPSG:3035")


def draw_study_area_map(ax):
    gdf = study_area()
    gdf.plot(ax=ax, color=S.MAP_FILL, edgecolor=S.MAP_EDGE, linewidth=S.MAP_EDGE_LW)
    gdf.boundary.plot(ax=ax, color=S.MAP_BOUNDARY, linewidth=S.MAP_BOUNDARY_LW)
    minx, miny, maxx, maxy = gdf.total_bounds
    dx, dy = maxx - minx, maxy - miny
    ax.set_xlim(minx - 0.002 * dx, maxx + 0.002 * dx)
    ax.set_ylim(miny - 0.004 * dy, maxy + 0.004 * dy)
    ax.set_aspect("equal", adjustable="box")
    ax.set_anchor("C")
    ax.set_axis_off()


def content_box(page, pad=1.5):
    """Box (left, bottom, right, top; PDF points) around the drawing on the page: union of the page objects
    except page-sized ones (e.g. a page frame exported by Visio), plus `pad` points on each side."""
    width, height = page.get_size()
    boxes = [o.get_bounds() for o in page.get_objects(max_depth=1)]
    boxes = [b for b in boxes if b[2] - b[0] < 0.9 * width and b[3] - b[1] < 0.9 * height]
    return (max(0.0, min(b[0] for b in boxes) - pad), max(0.0, min(b[1] for b in boxes) - pad),
            min(width, max(b[2] for b in boxes) + pad), min(height, max(b[3] for b in boxes) + pad))


def draw_schematic(ax):
    """Schematic PDF cropped to its drawing and rasterised at S.PANEL_B_DPI at the size it is printed in the panel."""
    page = pdfium.PdfDocument(str(SCHEMATIC_PDF))[0]
    width, height = page.get_size()
    left, bottom, right, top = content_box(page)
    fig, pos = ax.figure, ax.get_position()
    # printed size / drawing size (the image keeps its aspect ratio and fills the panel in one direction)
    shown = min(pos.width * fig.get_figwidth() / ((right - left) / 72),
                pos.height * fig.get_figheight() / ((top - bottom) / 72))
    image = page.render(scale=S.PANEL_B_DPI * shown / 72, crop=(left, bottom, width - right, height - top)).to_pil()
    ax.imshow(image, aspect="equal", interpolation="none")
    ax.set_anchor("C")
    ax.set_axis_off()


def add_panel_label(ax, label, x=0.0, y=1.018):
    ax.text(x, y, label, transform=ax.transAxes, fontsize=9.2, fontweight="bold", va="bottom", ha="left",
            color="#202020")


def discrete_heatmap_scale(scheme, vmin, vmax):
    n = S.HEATMAP_COLOR_LEVELS
    discrete = get_cmap(scheme, n)          # exact ColorBrewer n-class colours
    discrete.set_bad("#f1f1f1")
    boundaries = np.linspace(vmin, vmax, n + 1)
    norm = BoundaryNorm(boundaries, ncolors=discrete.N, clip=True)
    ticks = MaxNLocator(nbins=4).tick_values(vmin, vmax)
    tolerance = max(abs(vmax - vmin) * 1e-9, 1e-9)
    ticks = ticks[(ticks >= vmin - tolerance) & (ticks <= vmax + tolerance)]
    if ticks.size < 2:
        ticks = np.linspace(vmin, vmax, min(5, n + 1))
    return discrete, norm, boundaries, ticks


def draw_heatmap(ax, values, title, cbar_label, cmap, show_ylabels):
    vmin, vmax = float(np.nanmin(values.to_numpy())), float(np.nanmax(values.to_numpy()))
    cmap, norm, boundaries, ticks = discrete_heatmap_scale(cmap, vmin, vmax)
    im = ax.imshow(np.ma.masked_invalid(values.to_numpy(dtype=float)), aspect="auto", cmap=cmap, norm=norm,
                   interpolation="nearest")
    ax.annotate(title, xy=(0.0, 1.018), xycoords="axes fraction", xytext=(12, 0), textcoords="offset points",
                ha="left", va="bottom", fontsize=8.6, fontweight="normal", color="#202020", annotation_clip=False)
    ax.set_xticks(np.arange(values.shape[1]))
    ax.set_xticklabels([str(y) for y in values.columns])
    ax.set_yticks(np.arange(values.shape[0]))
    ax.set_yticklabels(list(values.index) if show_ylabels else [])
    ax.tick_params(axis="both", which="major", length=0, pad=2, colors="#303030")
    ax.set_xticks(np.arange(-0.5, values.shape[1], 1), minor=True)
    ax.set_yticks(np.arange(-0.5, values.shape[0], 1), minor=True)
    ax.grid(which="minor", color="#ffffff", linewidth=0.35)
    ax.tick_params(which="minor", bottom=False, left=False)
    for spine in ax.spines.values():
        spine.set_visible(True)
        spine.set_linewidth(0.4)
        spine.set_edgecolor("#c8c8c8")
    cax = make_axes_locatable(ax).append_axes("right", size="4.8%", pad=0.035)
    cbar = ax.figure.colorbar(im, cax=cax, boundaries=boundaries, ticks=ticks, spacing="uniform")
    cbar.ax.yaxis.set_minor_locator(NullLocator())
    cbar.ax.tick_params(labelsize=5.8, length=2.2, width=0.35, pad=1.5, colors="#303030")
    cbar.ax.tick_params(which="minor", length=0)
    cbar.outline.set_linewidth(0.35)
    cbar.outline.set_edgecolor("#b8b8b8")
    cbar.set_label(cbar_label, fontsize=6.2, labelpad=2.5, color="#303030")


def draw(frames, out_dir=None, name=NAME):
    common.apply_rc(S.rc)
    cmaps = S.CMAPS
    fig = plt.figure(figsize=S.FIGSIZE, facecolor="white")
    gs = fig.add_gridspec(2, 6, **S.GRID)
    top = gs[0, :].subgridspec(1, 2, **S.TOP_GRID)
    ax_a, ax_b = fig.add_subplot(top[0, 0]), fig.add_subplot(top[0, 1])
    ax_c, ax_d, ax_e = (fig.add_subplot(gs[1, 2 * i:2 * i + 2]) for i in range(3))
    draw_study_area_map(ax_a)
    draw_schematic(ax_b)
    # Anchor both letters to the grid, independent of the map and PDF aspect ratios.
    for ax, label in ((ax_a, "a"), (ax_b, "b")):
        slot = ax.get_position(original=True)
        fig.text(slot.x0, slot.y1 + 0.018 * slot.height, label, fontsize=9.2,
                 fontweight="bold", va="bottom", ha="left", color="#202020")
    draw_heatmap(ax_c, frames["wind"], "Annual mean wind capacity factor", "%", cmaps["wind"], True)
    draw_heatmap(ax_d, frames["pv"], "Annual mean PV capacity factor", "%", cmaps["pv"], False)
    draw_heatmap(ax_e, frames["price"], "Annual mean price", "EUR/MWh", cmaps["price"], False)
    for ax, label in ((ax_c, "c"), (ax_d, "d"), (ax_e, "e")):
        add_panel_label(ax, label)
    return common.save(fig, name, out_dir)


def main():
    draw(load())


if __name__ == "__main__":
    main()
