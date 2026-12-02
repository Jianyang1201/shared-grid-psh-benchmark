"""Fig. 6: optimized wind-PV capacity per 1 MW grid connection, two maps with one shared legend.

a  Wind-PV only, same 1 MW connection: C_v* (results/04_vre_only_design.xlsx, sheet summary)
b  Wind-PV behind existing PSH: C_h* (results/03_hybrid_design.xlsx, sheet summary)
Under each title: cross-market mean wind/PV capacity and mean wind share (simple means over the markets).

Colour = wind share wind / (wind + PV) in three classes (wind-dominant > 0.65, balanced 0.35-0.65,
PV-dominant < 0.35) with a gradient within each class; labels "wind/PV" in MW per 1 MW connection.
Colour mapping, borders and projection are imported from fig06_design_map_single.py (the earlier one-map
version, kept for comparison), so both versions use identical code; both panels share the map extent.
Layout: 183 mm wide, maps side by side, legend in one row below both maps; the figure height follows from the
map extent, so the maps are not distorted. Small countries get their label beside them with a leader line
(style.FIG06_2P.LEADER_POS). Label colour follows the fill under the label: white text where the whole label
block lies on a dark fill (relative luminance < style.FIG06_2P.LIGHT_TEXT_BELOW), otherwise dark text with a
white halo. Map label sizes are final print sizes (>= 5.5 pt). layout_problems() checks that no label, leader line or title overlaps another and
that every label stays inside its panel, and the result is printed.
Reads result files only.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.colors as mcolors   # noqa: E402
import matplotlib.patheffects as pe   # noqa: E402
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402
from shapely import contains_xy   # noqa: E402
from matplotlib.patches import Rectangle   # noqa: E402
from matplotlib.transforms import Bbox   # noqa: E402

from plotting import common, style   # noqa: E402
from plotting.fig06_design_map_single import plot_design_map, prepare   # noqa: E402

S = style.FIG06          # colours, classes, borders, projection
L = style.FIG06_2P       # two-panel layout, fonts, label positions
NAME = "fig06_design_map"
KM = 1000.0


def load(step):
    """Country, wind, pv of the design in results/<step>.xlsx."""
    t = common.read_result(step, "summary")
    return t[["market", "wind_mw", "pv_mw"]].rename(columns={"market": "Country", "wind_mw": "wind", "pv_mw": "pv"})


def mean_line(capacity):
    """Cross-market means: wind and PV capacity, and the simple mean of the market wind shares."""
    total = capacity.wind + capacity.pv
    share = (capacity.wind / total.where(total > 1e-9)).mean()
    return f"Mean: {capacity.wind.mean():.2f}/{capacity.pv.mean():.2f} MW, wind share {share:.2f}"


def relative_luminance(color):
    rgb = np.array(mcolors.to_rgb(color))
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    return float(linear @ [0.2126, 0.7152, 0.0722])


def colour_labels(fig, ax, gdf, items, nx=9, ny=3, inset=0.12):
    """White text if every sampled point under the letters lies on a dark fill, else dark text + white halo.

    Samples a grid inside each text line's box (inset by 12 % on each side, i.e. roughly where the glyphs are),
    so the empty corners of the two-line label block do not count.
    """
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    inverse = ax.transData.inverted()
    for item in items:
        xs, ys = [], []
        for text in item["texts"]:
            box = text.get_window_extent(renderer)
            dx, dy = inset * box.width, inset * box.height
            (x0, y0), (x1, y1) = inverse.transform([[box.x0 + dx, box.y0 + dy], [box.x1 - dx, box.y1 - dy]])
            gx, gy = np.meshgrid(np.linspace(x0, x1, nx), np.linspace(y0, y1, ny))
            xs.append(gx.ravel())
            ys.append(gy.ravel())
        xs, ys = np.concatenate(xs), np.concatenate(ys)
        under = np.full(xs.size, S.BACKGROUND_COLOR, dtype=object)
        for geom, colour in zip(gdf.geometry, gdf.fill_color):
            under[contains_xy(geom, xs, ys)] = colour
        light = max(relative_luminance(c) for c in under) < L.LIGHT_TEXT_BELOW
        if light:
            halo_colour = np.mean([mcolors.to_rgb(c) for c in under], axis=0) * L.LIGHT_HALO_DARKEN
            halo = pe.withStroke(linewidth=L.LIGHT_HALO_WIDTH, foreground=halo_colour, joinstyle="round",
                                 capstyle="round")
            colours = (L.LIGHT_TEXT, L.LIGHT_TEXT)
        else:
            halo = pe.withStroke(linewidth=L.HALO_WIDTH, foreground=S.BACKGROUND_COLOR, joinstyle="round",
                                 capstyle="round")
            colours = (L.DARK_CODE, L.DARK_VALUE)
        for text, colour in zip(item["texts"], colours):
            text.set_color(colour)
            text.set_path_effects([halo])
        item["light_text"] = light


def anchor_point(geom):
    """Representative point of the largest polygon, so that islands (e.g. Crete) do not carry the label."""
    if geom.geom_type == "MultiPolygon":
        geom = max(geom.geoms, key=lambda g: g.area)
    return geom.representative_point()


def draw_labels(ax, gdf):
    """Country code above "wind/PV"; returns one item per country for the leader lines and the layout check."""
    halo = [pe.withStroke(linewidth=L.HALO_WIDTH, foreground=S.BACKGROUND_COLOR)]
    items = []
    for _, row in gdf.iterrows():
        if pd.isna(row.get("Country")):
            continue
        cid = row["zone_id"]
        point = anchor_point(row.geometry)
        pos = L.LEADER_POS.get(cid) or L.INSIDE_POS.get(cid)
        xy = (pos[0] * KM, pos[1] * KM) if pos else (point.x, point.y)
        code = ax.annotate(cid, xy=xy, xytext=(0, L.LINE_GAP), textcoords="offset points", ha="center", va="bottom",
                           fontsize=L.CODE_SIZE, fontweight="semibold", color="#1F2320", annotation_clip=False,
                           zorder=5)
        value = ax.annotate(f"{row['wind']:.1f}/{row['pv']:.1f}", xy=xy, xytext=(0, -L.LINE_GAP),
                            textcoords="offset points", ha="center", va="top", fontsize=L.VALUE_SIZE,
                            color="#59605B", annotation_clip=False, zorder=5)
        for text in (code, value):
            text.set_path_effects(halo)
        items.append({"cid": cid, "texts": [code, value], "point": (point.x, point.y),
                      "leader": cid in L.LEADER_POS, "line": None})
    return items


def label_box(item, renderer, pad_pt):
    fig = item["texts"][0].figure
    return Bbox.union([t.get_window_extent(renderer) for t in item["texts"]]).padded(pad_pt * fig.dpi / 72)


def draw_leaders(fig, ax, items):
    """Line from the country's anchor point to the edge of its label block (stops LEADER_GAP pt short)."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    inverse = ax.transData.inverted()
    for item in items:
        if not item["leader"]:
            continue
        box = label_box(item, renderer, L.LEADER_GAP)
        p = ax.transData.transform(item["point"])
        if box.contains(*p):
            continue
        c = np.array([(box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2])
        lo, hi = 0.0, 1.0
        for _ in range(40):                      # first point of the segment p -> c inside the box
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if box.contains(*(p + mid * (c - p))) else (mid, hi)
        end = inverse.transform(p + lo * (c - p))
        (item["line"],) = ax.plot([item["point"][0], end[0]], [item["point"][1], end[1]], color=L.LEADER_COLOR,
                                  lw=L.LEADER_WIDTH, solid_capstyle="butt", zorder=4)
        if L.LEADER_CASING:                     # optional white casing under the line
            item["line"].set_path_effects([pe.Stroke(linewidth=L.LEADER_WIDTH + L.LEADER_CASING,
                                                     foreground=S.BACKGROUND_COLOR), pe.Normal()])


def _segment_hits(box, a, b, n=200):
    t = np.linspace(0, 1, n)[:, None]
    pts = a + t * (b - a)
    return bool(((pts[:, 0] > box.x0) & (pts[:, 0] < box.x1) & (pts[:, 1] > box.y0) & (pts[:, 1] < box.y1)).any())


def _segments_cross(a, b, c, d):
    def orient(p, q, r):
        return np.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
    return orient(a, b, c) * orient(a, b, d) < 0 and orient(c, d, a) * orient(c, d, b) < 0


def layout_problems(fig, panels, extra_texts):
    """Overlaps between label blocks (incl. halo), leader lines crossing labels or each other, labels outside
    their panel, and labels touching the panel titles. Returns a list of strings (empty = clean)."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    problems = []
    others = [(t.get_text(), t.get_window_extent(renderer)) for t in extra_texts]
    for letter, (ax, items) in zip("ab", panels):
        frame = ax.get_window_extent(renderer)
        boxes = [(it["cid"], label_box(it, renderer, L.HALO_WIDTH / 2)) for it in items]
        for cid, box in boxes:
            if box.x0 < frame.x0 or box.x1 > frame.x1 or box.y0 < frame.y0 or box.y1 > frame.y1:
                problems.append(f"{letter}: {cid} label outside the panel")
            for name, other in others:
                if box.overlaps(other):
                    problems.append(f"{letter}: {cid} label overlaps '{name}'")
        for i, (ci, bi) in enumerate(boxes):
            for cj, bj in boxes[i + 1:]:
                if bi.overlaps(bj):
                    problems.append(f"{letter}: labels {ci} and {cj} overlap")
        lines = [(it["cid"], ax.transData.transform(np.column_stack(it["line"].get_data())))
                 for it in items if it["line"] is not None]
        for cid, seg in lines:
            for cj, box in boxes:
                if cj != cid and _segment_hits(box, seg[0], seg[1]):
                    problems.append(f"{letter}: leader of {cid} crosses label {cj}")
        for i, (ci, si) in enumerate(lines):
            for cj, sj in lines[i + 1:]:
                if _segments_cross(si[0], si[1], sj[0], sj[1]):
                    problems.append(f"{letter}: leaders of {ci} and {cj} cross")
    return problems


def draw_legend(fig, rect, width, no_re):
    """One row: wind-share heading, three class colour bars (low to high wind share), label explanation."""
    ax = fig.add_axes(rect)
    ax.set_axis_off()
    text = dict(color="#30342F", fontsize=L.LEGEND_TEXT_SIZE)
    yc = L.BAR_Y + L.BAR_H / 2
    ax.text(0, yc + 0.012, "Wind share", ha="left", va="bottom", fontsize=L.LEGEND_HEADING_SIZE,
            fontweight="semibold", color="#232620")
    ax.text(0, yc - 0.012, "wind / (wind + PV)", ha="left", va="top", **text)
    x = L.BAR_X0
    for category, vmin, vmax in (("pv", 0.00, 0.35), ("balanced", 0.35, 0.65), ("wind", 0.65, 1.00)):
        cmap = mcolors.LinearSegmentedColormap.from_list(category, S.PALETTES[category], N=256)
        ax.imshow(np.linspace(0, 1, 256).reshape(1, -1), extent=(x, x + L.BAR_W, L.BAR_Y, L.BAR_Y + L.BAR_H),
                  cmap=cmap, interpolation="bicubic", aspect="auto", zorder=10)
        ax.text(x, L.BAR_Y + L.BAR_H + 0.025, S.CLASS_LABELS[category], ha="left", va="bottom", **text)
        for value, xv, ha in ((vmin, x, "left"), (vmax, x + L.BAR_W, "right")):
            ax.text(xv, L.BAR_Y - 0.025, f"{value:.2f}", ha=ha, va="top", fontsize=L.LEGEND_TICK_SIZE,
                    color="#6A706A")
        x += L.BAR_W + L.BAR_GAP
    ax.text(L.NOTE_X, yc + 0.085, "Map labels:", ha="left", va="bottom", fontsize=L.LEGEND_HEADING_SIZE,
            fontweight="semibold", color="#232620")
    ax.text(L.NOTE_X, yc + 0.06, "wind/PV = optimized capacity", ha="left", va="top", **text)
    ax.text(L.NOTE_X, yc - 0.045, "(MW per 1 MW connection)", ha="left", va="top", **text)
    if no_re:
        ax.add_patch(Rectangle((L.NOTE_X - 0.35, L.BAR_Y), 0.2, L.BAR_H, facecolor=S.NO_RE_COLOR, edgecolor="none"))
    ax.set_xlim(0, width)
    ax.set_ylim(0, L.LEGEND_HEIGHT)
    return ax


def draw(panels, out_dir=None, name=NAME):
    """panels: [(capacity table, title), ...] in panel order (a, b)."""
    common.apply_rc(S.rc)
    capacities = [c for c, _ in panels]
    gdfs = [prepare(c) for c in capacities]
    bounds = np.array([g.total_bounds for g in gdfs])
    xmin, ymin = bounds[:, :2].min(axis=0)
    xmax, ymax = bounds[:, 2:].max(axis=0)
    dx, dy = xmax - xmin, ymax - ymin
    xlim = (xmin - L.MAP_PAD * dx, xmax + L.MAP_PAD * dx)
    ylim = (ymin - L.MAP_PAD * dy, ymax + L.MAP_PAD * dy)
    width = L.WIDTH
    aw = (width - 2 * L.MARGIN - L.PANEL_GAP) / 2
    ah = aw * (ylim[1] - ylim[0]) / (xlim[1] - xlim[0])           # equal aspect: no distortion, no blank band
    height = L.TOP + ah + L.LEGEND_GAP + L.LEGEND_HEIGHT + L.BOTTOM
    fig = plt.figure(figsize=(width, height), facecolor=S.BACKGROUND_COLOR)
    bottom = (L.BOTTOM + L.LEGEND_HEIGHT + L.LEGEND_GAP) / height
    drawn, titles = [], []
    for i, (gdf, capacity, letter, (_, title)) in enumerate(zip(gdfs, capacities, "ab", panels)):
        ax = fig.add_axes([(L.MARGIN + i * (aw + L.PANEL_GAP)) / width, bottom, aw / width, ah / height])
        ax.set_facecolor(S.BACKGROUND_COLOR)
        plot_design_map(ax, gdf)
        ax.set_xlim(*xlim)
        ax.set_ylim(*ylim)
        ax.set_aspect("equal")
        ax.set_axis_off()
        title_y = L.SUBTITLE_OFFSET + L.SUBTITLE_SIZE + L.SUBTITLE_GAP
        titles.append(ax.annotate(letter, xy=(0, 1), xycoords="axes fraction", xytext=(0, title_y),
                                  textcoords="offset points", fontweight="bold", fontsize=L.LETTER_SIZE,
                                  va="bottom"))
        titles.append(ax.annotate(title, xy=(0, 1), xycoords="axes fraction", xytext=(10, title_y),
                                  textcoords="offset points", fontsize=L.TITLE_SIZE, va="bottom"))
        titles.append(ax.annotate(mean_line(capacity), xy=(0, 1), xycoords="axes fraction",
                                  xytext=(10, L.SUBTITLE_OFFSET), textcoords="offset points",
                                  fontsize=L.SUBTITLE_SIZE, color=L.DARK_VALUE, va="bottom"))
        drawn.append((ax, gdf, draw_labels(ax, gdf)))
    no_re = any(((c.wind + c.pv) <= 1e-6).any() for c in capacities)
    draw_legend(fig, [L.MARGIN / width, L.BOTTOM / height, (width - 2 * L.MARGIN) / width, L.LEGEND_HEIGHT / height],
                width - 2 * L.MARGIN, no_re)
    for ax, gdf, items in drawn:
        colour_labels(fig, ax, gdf, items)
        draw_leaders(fig, ax, items)
    for p in layout_problems(fig, [(ax, items) for ax, _, items in drawn], titles):
        print("label layout warning:", p, file=sys.stderr)
    return common.save(fig, name, out_dir, facecolor=S.BACKGROUND_COLOR, edgecolor="none")


def main():
    draw([(load(step), title) for step, title in L.PANELS])


if __name__ == "__main__":
    main()
