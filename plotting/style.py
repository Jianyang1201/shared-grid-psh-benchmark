"""Figure styles: a common base plus one namespace per figure, copied verbatim from the old scripts.

The old figures do not share one style, and that is preserved: each namespace keeps the old
constant names and values, with the old script and line range noted. Only export is unified
(PDF + 650 dpi PNG, see plotting.common.save).
"""
from types import SimpleNamespace as NS

# Colours: ColorBrewer only (2026-11-24). Entity colours are paper-wide (plotting/colorbrewer.py);
# neutral greys/black for reference lines, grids, text and basemaps are kept as before.
from plotting.colorbrewer import ENTITY_COLORS as EC, ENTITY_FILLS as EF, get_colors

BASE_RC = {
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "DejaVu Sans"],
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
}

# Fig. 1
FIG01 = NS(
    rc={
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "DejaVu Sans", "Liberation Sans"],
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "hatch.linewidth": 0.55,
    },
    FIG_WIDTH=7.4, FIG_HEIGHT=4.45,
    LEFT=0.078, RIGHT=0.985, BOTTOM=0.185, TOP=0.890, WSPACE=0.205,
    FONT_PANEL_LABEL=11.0, FONT_PANEL_TITLE=10.3,
    FONT_AXIS=9.8, FONT_TICK=8.7,
    FONT_ANNOTATION=8.25, FONT_SMALL=7.45, FONT_LEGEND=8.2,
    AXIS_LW=0.9, PROFILE_LW=0.82, LIMIT_LW=1.08, TOTAL_EXPORT_LW=0.72, ARROW_LW=0.78,
    WIND_COLOR=EF["Wind"], WIND_EDGE=EC["Wind"],
    PV_COLOR=EF["PV"], PV_EDGE=EC["PV"],
    PSH_PUMP_COLOR=EF["PSH pumping"], PSH_PUMP_EDGE=EC["PSH pumping"],
    PSH_GEN_COLOR=EF["PSH generation"], PSH_GEN_EDGE=EC["PSH generation"],
    ABSORBED_COLOR=EF["PSH pumping"], ABSORBED_EDGE=EC["PSH pumping"],   # surplus absorbed by pumping
    CURTAIL_COLOR=EC["Curtailment"], GRID_COLOR="#707070", TEXT_COLOR="#252525", TOTAL_EXPORT_COLOR="#343434",
    YMIN=-0.5, YMAX=1.65,
    ANN={
        "limit": (0.65, 1.055),
        "curtail_a": ((13.9, 1.16), (16.0, 1.31)),
        "pump": ((12.0, -0.23), (12.0, -0.40)),
        "curtail_b": ((14.2, 1.055), (23.35, 1.49)),
        "generation": ((20.55, 0.62), (23.2, 0.875)),
        "shift_text": (1.0, 1.485),
    },
    LEGEND_LOC=(0.5, 0.035),
    savefig={"facecolor": "white"},
)

# Fig. 2
FIG02 = NS(
    rc={
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans", "sans-serif"],
        "axes.unicode_minus": False,
        "axes.titlesize": 8.5,
        "axes.labelsize": 7.2,
        "xtick.labelsize": 6.4,
        "ytick.labelsize": 5.8,
        "legend.fontsize": 6.5,
        "figure.titlesize": 9,
        "axes.linewidth": 0.45,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "savefig.bbox": "tight",
        "savefig.facecolor": "white",
    },
    EUROPE_VIEW_BOUNDS=(-25.0, 34.0, 35.0, 72.0),
    PANEL_B_DPI=650,          # schematic PDF raster, dpi at its printed size in panel b (old: 700 dpi of the page)
    HEATMAP_COLOR_LEVELS=8,
    CMAPS={"wind": "BuPu", "pv": "YlOrBr", "price": "YlGnBu"},   # ColorBrewer, HEATMAP_COLOR_LEVELS classes
    MAP_FILL="#d8e3e6", MAP_EDGE="#f8faf9", MAP_EDGE_LW=0.50, MAP_BOUNDARY="#93a1a6", MAP_BOUNDARY_LW=0.32,
    FIGSIZE=(7.35, 6.66),
    GRID=dict(height_ratios=[1.28, 1.34], left=0.055, right=0.982, bottom=0.068, top=0.972, wspace=0.82, hspace=0.15),
    TOP_GRID=dict(width_ratios=[0.41, 0.59], wspace=0.020),
)

# Fig. 4
FIG04 = NS(
    rc={
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "DejaVu Sans", "Liberation Sans"],
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "font.size": 7.2,
        "axes.spines.right": False,
        "axes.spines.top": False,
        "axes.linewidth": 0.6,
        "legend.frameon": False,
        "xtick.major.width": 0.45,
        "ytick.major.width": 0.45,
    },
    THRESHOLD_INVESTMENT=4.25,
    DISCRETE_COLOR_LEVELS=8,
    CMAPS={"profit": "PuBu", "investment": "OrRd", "spread": "GnBu"},   # ColorBrewer, DISCRETE_COLOR_LEVELS classes
    FIGSIZE=(7.45, 4.95),
    # gap columns 0.08 -> 0.21 (2026-11-27) so the colorbar labels of a and b are not covered by the next panel
    GRID=dict(nrows=1, ncols=8, width_ratios=[1.0, 0.043, 0.21, 1.0, 0.043, 0.21, 1.0, 0.043], wspace=0.06),
    ADJUST=dict(left=0.075, right=0.99, top=0.91, bottom=0.12),
    savefig={"bbox_inches": "tight"},
)

# Fig. 6
FIG06 = NS(
    rc={
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "figure.facecolor": "#FFFFFF",
        "axes.facecolor": "#FFFFFF",
        "savefig.facecolor": "#FFFFFF",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    },
    PLOT_CRS="EPSG:3035",
    EUROPE_CLIP_BOUNDS=(-12.5, 34.0, 35.0, 72.0),
    CLASS_ORDER=["wind", "balanced", "pv", "none"],
    CLASS_LABELS={"wind": "Wind-dominant", "balanced": "Balanced", "pv": "PV-dominant", "none": "No RE capacity"},
    BACKGROUND_COLOR="#FFFFFF",
    BASEMAP_FILL="#F3F0E9",
    INTERIOR_EDGE_COLOR="#FFFFFF",
    OUTLINE_COLOR="#949A91",
    NO_RE_COLOR="#D9D5CE",
    INTERIOR_EDGE_WIDTH=0.70,
    OUTLINE_WIDTH=0.48,
    # in-class gradients, exact ColorBrewer classes (wind / balanced: light -> dark; PV: dark -> light, i.e.
    # always darker towards the class extreme)
    PALETTES={
        "wind": get_colors("Purples", 9)[2:6],
        "balanced": get_colors("Greens", 9)[2:6],
        "pv": get_colors("YlOrBr", 9)[5:1:-1],
    },
    LABEL_LAYOUTS={
        "AT": {"offset": (14, -10), "ha": "left"},
        "BE": {"offset": (5, 8), "ha": "left"},
        "CH": {"offset": (18, -18), "ha": "left"},
        "CZ": {"offset": (14, 12), "ha": "left"},
        "DK": {"offset": (0, 16), "ha": "center"},
        "HR": {"offset": (18, -10), "ha": "left"},
        "IE": {"offset": (-14, 10), "ha": "right"},
        "NL": {"offset": (22, 20), "ha": "left"},
        "SI": {"offset": (20, -18), "ha": "left"},
        "SK": {"offset": (18, 10), "ha": "left"},
        "LU": {"offset": (18, 8), "ha": "left"},
    },
    COUNTRY_LABEL_OFFSETS={"SI": (-38, 13)},
    COUNTRY_CODE_OFFSETS={"SI": (0, 0)},
    VALUE_TEXT_OFFSETS={"SI": (0, 1)},
    LEGEND_NOTE_BLOCKS=(
        ("Map labels:", ("x/y = optimized wind/PV capacity", "(MW per 1 MW PSH), wind first, PV second.")),
        ("Color coding:", ("Wind share = wind / (wind + PV)", "Wind-dominant: > 0.65", "Balanced: 0.35-0.65",
                           "PV-dominant: < 0.35")),
    ),
    LEGEND_NOTE_HEADER_SIZE=7.45,
    LEGEND_NOTE_BODY_SIZE=7.25,
    FIGSIZE=(10.6, 8.85),
    ADJUST=dict(left=0.012, right=0.795, top=0.988, bottom=0.012),
    LEGEND_AX=[0.762, 0.165, 0.225, 0.60],
    savefig={"bbox_inches": "tight", "pad_inches": 0.035, "facecolor": "#FFFFFF", "edgecolor": "none"},
)

# Fig. 6, two panels (C_h* and C_v*), 183 mm wide; colours, classes and borders from FIG06.
# Lengths in inches unless noted; label positions in km of the map projection (EPSG:3035).
FIG06_2P = NS(
    WIDTH=183 / 25.4,
    MARGIN=0.03, PANEL_GAP=0.12, TOP=0.30, LEGEND_GAP=0.05, LEGEND_HEIGHT=0.36, BOTTOM=0.02,
    MAP_PAD=0.018,                       # map extent = data bounds +- 1.8 % (as the single map)
    # panel order (2026-11-23): a = wind-PV only (C_v*), b = behind the existing PSH (C_h*)
    PANELS=(("04_vre_only_design", "Wind–PV only, same 1 MW connection ($C_v^{*}$)"),
            ("03_hybrid_design", "Wind–PV behind existing PSH ($C_h^{*}$)")),
    LETTER_SIZE=8, TITLE_SIZE=7.4, SUBTITLE_SIZE=5.8, SUBTITLE_OFFSET=2.0, SUBTITLE_GAP=2.6,
    # map labels; sizes are final print sizes (the figure is exactly 183 mm wide); minimum 5.5 pt
    CODE_SIZE=6.4, VALUE_SIZE=5.7, LINE_GAP=0.4, HALO_WIDTH=1.9,
    DARK_CODE="#1F2320", DARK_VALUE="#3A403B", LIGHT_TEXT="#FFFFFF",
    # white text only where every point under the letters has a fill of relative luminance below this value
    # (about where white and the dark label text give equal WCAG contrast); otherwise dark text with a white,
    # round-joined halo. Tested at 0.375 (equal APCA contrast): white text on the mid greens read worse.
    LIGHT_TEXT_BELOW=0.22, LIGHT_HALO_WIDTH=1.0, LIGHT_HALO_DARKEN=0.82,
    LEADER_COLOR="#5E645C", LEADER_WIDTH=0.45, LEADER_GAP=0.8, LEADER_CASING=0.0,
    # labels moved away from small countries, joined by a leader line (km, EPSG:3035)
    LEADER_POS={
        "NL": (3930, 3490), "BE": (3700, 3130), "LU": (3840, 2850), "DK": (4050, 3730), "CH": (3990, 2450),
        "AT": (4460, 2840), "CZ": (4620, 3240), "SK": (5390, 3050), "SI": (4520, 2430), "HR": (5060, 2330),
    },
    INSIDE_POS={},                       # labels moved within their own country (no leader line)
    LEGEND_HEADING_SIZE=6.8, LEGEND_TEXT_SIZE=6.4, LEGEND_TICK_SIZE=6.0,
    BAR_X0=1.05, BAR_W=1.33, BAR_GAP=0.22, BAR_Y=0.12, BAR_H=0.075, NOTE_X=5.78,
)

# Fig. 9
FIG09 = NS(
    rc={
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "font.size": 7.2,
        "axes.spines.right": False,
        "axes.spines.top": False,
        "axes.linewidth": 0.65,
        "legend.frameon": False,
        "xtick.major.width": 0.5,
        "ytick.major.width": 0.5,
        "grid.linewidth": 0.35,
    },
    COLORS={"generation": EC["PSH generation"], "pumping": EC["PSH pumping"],
            "spread_pos": get_colors("PiYG", 11)[9], "spread_neg": get_colors("PiYG", 11)[1],
            "hybrid": EC["H"], "vre": EC["V"]},
    FIGSIZE=(9.2, 6.35),
    WIDTH_RATIOS=[1.08, 0.82, 1.05],
    ADJUST=dict(left=0.075, right=0.995, bottom=0.08, top=0.88, wspace=0.16),
    LEGEND=dict(loc="upper center", bbox_to_anchor=(0.55, 0.985), ncol=4, fontsize=6.7, columnspacing=1.1,
                handletextpad=0.35),
    savefig={"bbox_inches": "tight"},
)

# figS04_vre_only_capacity (not in the current paper)
FIGS04 = NS(
    rc={"font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "font.size": 7, "axes.labelsize": 7, "xtick.labelsize": 6.5, "ytick.labelsize": 6.5,
        "axes.linewidth": .58, "axes.spines.right": False, "axes.spines.top": False,
        "xtick.major.width": .48, "ytick.major.width": .48,
        "pdf.fonttype": 42, "ps.fonttype": 42, "savefig.facecolor": "white"},
    FIGSIZE=(7.1, 6.7), FIG_DPI=144,
    AXES=[[.08, .55, 2.65 / 7.1, 2.65 / 6.7], [.575, .55, 2.65 / 7.1, 2.65 / 6.7], [.3275, .045, 2.65 / 7.1, 2.65 / 6.7]],
    TITLES=["Optimized wind capacity", "Optimized PV capacity", "Optimized total wind–PV capacity"],
    # (technology, axis upper limit, lower margin, tick step)
    PANELS=[("wind", 3.6, .1, 1), ("pv", 6.0, .18, 2), ("total", 7.0, .2, 2)],
    POINT=dict(s=13, color=get_colors("Greys", 9)[6], edgecolors="white", linewidths=.3, zorder=3),
    CROP_PAD=.035,
)

# figS05_spread_vs_profit (not in the current paper)
FIGS05 = NS(
    rc={
        "font.family": "Arial",
        "font.size": 8,
        "axes.labelsize": 9,
        "axes.titlesize": 10,
        "xtick.labelsize": 7.5,
        "ytick.labelsize": 7.5,
        "axes.linewidth": 0.7,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.major.size": 3,
        "ytick.major.size": 3,
        "xtick.major.width": 0.7,
        "ytick.major.width": 0.7,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "figure.dpi": 650,
        "savefig.dpi": 650,
    },
    NROWS=2, NCOLS=3,
    POINT_COLOR=get_colors("Greys", 9)[6],   # not used by the script
    MISSING_POINT_COLOR="#B8B8B8", LINE_COLOR=get_colors("Set1", 9)[0],
    GRID_COLOR="#D9D9D9", LABEL_COLOR="#303030",
    # continuous colour bar through the exact YlGnBu-9 classes 3-9 (the two near-white classes are skipped)
    GENERATION_COLORS=get_colors("YlGnBu", 9)[2:],
    FIGSIZE=(10.5, 6.0),
    ADJUST=dict(hspace=0.32, wspace=0.24, right=0.88),
    CBAR_AX=[0.91, 0.18, 0.015, 0.64],
    savefig={"bbox_inches": "tight"},
)

# Fig. 10
FIG10 = NS(
    rc={
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans", "sans-serif"],
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "font.size": 7.0,
        "axes.spines.right": False,
        "axes.spines.top": False,
        "axes.linewidth": 0.65,
        "axes.titleweight": "bold",
        "axes.titlesize": 7.2,
        "legend.frameon": False,
        "xtick.major.width": 0.5,
        "ytick.major.width": 0.5,
        "xtick.major.size": 2.5,
        "ytick.major.size": 2.5,
    },
    DURATIONS=list(range(4, 13)),
    BENCHMARK_DURATION_H=8,
    # (threshold column, legend label, colour, marker)
    LINE_CONFIG=[("n_ge_80pct", r"$\geq$80% of the 12 h reference revenue", get_colors("Blues", 9)[5], "o"),
                 ("n_ge_90pct", r"$\geq$90% of the 12 h reference revenue", get_colors("Blues", 9)[8], "s")],
    FIGSIZE=(183 / 25.4, 76 / 25.4),
    ADJUST=dict(left=0.075, right=0.995, bottom=0.18, top=0.82, wspace=0.18),
    LEGEND=dict(loc="upper center", bbox_to_anchor=(0.53, 1.03), ncol=2, handlelength=2.0, columnspacing=1.4),
    savefig={"bbox_inches": "tight"},
)

# Fig. 7
FIG07 = NS(
    rc={"font.family": "sans-serif", "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
        "pdf.fonttype": 42, "ps.fonttype": 42, "font.size": 7, "axes.labelsize": 7,
        "xtick.labelsize": 6.5, "ytick.labelsize": 6.5, "axes.linewidth": 0.58,
        "axes.spines.right": False, "axes.spines.top": False, "legend.frameon": False,
        "legend.fontsize": 6.1, "xtick.major.width": 0.48, "ytick.major.width": 0.48},
    FIGSIZE=(7.1, 5.75),
    ADJUST=dict(left=.045, right=.994, bottom=.107, top=.927, wspace=.075),
    COLORS={"R": EC["V"], "H": EC["H"],      # R = wind-PV-only (V), H = behind existing PSH
            "P": EC["Standalone PSH"]},      # P = standalone PSH as the best alternative (Fig. 7a)
    CROP_PAD=.035,
    # three panels (Fig. 7 since 2026-11-25): same margins, wspace scaled so the absolute gap matches two panels
    ADJUST3=dict(left=.045, right=.994, bottom=.107, top=.927, wspace=.115),
)

# Fig. 8
FIG08 = NS(
    rc={"font.family": "sans-serif", "font.sans-serif": ["Arial", "DejaVu Sans"],
        "font.size": 7.5, "axes.labelsize": 7.5, "xtick.labelsize": 7, "ytick.labelsize": 7,
        "axes.linewidth": .65, "axes.spines.top": False, "axes.spines.right": False,
        "xtick.major.width": .65, "ytick.major.width": .65, "xtick.major.size": 3,
        "ytick.major.size": 3, "legend.fontsize": 7, "legend.frameon": False,
        "pdf.fonttype": 42, "ps.fonttype": 42, "savefig.facecolor": "white"},
    FIGURE_HEIGHT_MM=185,
    FIGSIZE=(183 / 25.4, 185 / 25.4),
    GRID=dict(left=.072, right=.985, bottom=11 / 185, top=1 - 9 / 185, wspace=.28, hspace=25 / 70,
              height_ratios=[50, 90]),
    PUMP_COLOR=EC["PSH pumping"], GEN_COLOR=EC["PSH generation"],
    # panel c, five parts (2026-12-01): grid colour unchanged; otherwise exportable keeps the yellow-green hue
    # (ColorBrewer YlGn) and otherwise curtailed the magenta hue (RdPu) of the former two parts; wind dark, PV light
    SOURCES=[("share_grid", "Grid-supplied", EC["Grid"]),
             ("share_otherwise_exportable_wind", "Wind, otherwise exportable", get_colors("YlGn", 9)[6]),
             ("share_otherwise_exportable_pv", "PV, otherwise exportable", get_colors("YlGn", 9)[3]),
             ("share_otherwise_curtailed_wind", "Wind, otherwise curtailed", get_colors("RdPu", 9)[6]),
             ("share_otherwise_curtailed_pv", "PV, otherwise curtailed", get_colors("RdPu", 9)[3])],
    CURTAILMENT_TICKLABELS=["0", "0–0.1", "0.1–0.2", "0.2–0.4", "0.4–0.6", "0.6–0.8", "0.8–1.0", ">1.0"],
)

# Fig. 5 and Fig. S2
_FIG05_RC = {
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans", "sans-serif"],
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "font.size": 7,
    "axes.linewidth": 0.45,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "xtick.major.width": 0.45,
    "ytick.major.width": 0.45,
    "xtick.major.size": 2.0,
    "ytick.major.size": 2.0,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
}
FIG05 = NS(
    rc=_FIG05_RC, CMAP="RdBu",          # ColorBrewer diverging; centred at 0 (TwoSlopeNorm in fig05)
    width_in=7.2, height_in=6.15, font_size=7.5, tick_size=7.0, panel_size=8.5, contour_label_size=6.7,
    contour_width=0.58, contour_keyline_width=1.10, max_contours=5, star_size=48, compact=False,
    ADJUST=dict(left=0.080, right=0.835, bottom=0.072, top=0.923, wspace=0.12, hspace=0.19),
    COLORBAR_RECT=[0.875, 0.205, 0.022, 0.56],
    LEGEND=dict(loc="upper center", bbox_to_anchor=(0.48, 0.997), frameon=False, fontsize=7.0, handlelength=1.9,
                columnspacing=2, handletextpad=0.6),
    savefig={"bbox_inches": "tight", "pad_inches": 0.025},
)
FIGS02 = NS(
    rc=_FIG05_RC, CMAP=FIG05.CMAP,
    width_in=7.4, height_in=10.5, font_size=7.0, tick_size=5.8, panel_size=7.3, contour_label_size=5.5,
    contour_width=0.42, contour_keyline_width=0.78, max_contours=4, star_size=31, compact=True,
    ADJUST=dict(left=0.078, right=0.876, bottom=0.047, top=0.942, wspace=0.10, hspace=0.27),
    COLORBAR_RECT=[0.907, 0.215, 0.017, 0.56],
    LEGEND=FIG05.LEGEND,
    savefig=FIG05.savefig,
)

# Fig. S1
FIGS01 = NS(
    rc={
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans", "sans-serif"],
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "font.size": 7,
        "axes.spines.right": False,
        "axes.spines.top": False,
        "axes.linewidth": 0.8,
        "axes.titleweight": "bold",
        "axes.labelsize": 7,
        "axes.titlesize": 7.5,
        "xtick.labelsize": 6,
        "ytick.labelsize": 6,
        "xtick.major.width": 0.7,
        "ytick.major.width": 0.7,
        "legend.frameon": False,
    },
    FIGSIZE=(183 / 25.4, 92 / 25.4),
    GRID=dict(left=0.055, right=0.985, bottom=0.16, top=0.82, width_ratios=[0.68, 0.045, 1.0], wspace=0.22),
    LINK_COLORS=get_colors("Dark2", 4),
    savefig={"bbox_inches": "tight"},
)

# Fig. S3
FIGS03 = NS(
    width_mm=183.0, height_mm=204.0, font="Arial", font_size=7.5, tick_size=7.0, panel_size=8.5, date_size=7.0,
    legend_size=7.1, axis_width=0.55, boundary_width=0.45, price_width=0.7, baseline_width=0.65, limit_width=0.6,
    wind=EF["Wind"], pv=EF["PV"], generation=EF["PSH generation"], pumping=EF["PSH pumping"],
    curtailment=EF["Curtailment"], curtailment_edge=EC["Curtailment"], price="#292929", ink="#242424", reference="#E3E3E3",
    grid_export_limit_mw=1.0, window_hours=96, bottom_padding_mm=0.8, panel_name_offset_pt=11.5,
    OUTER=dict(left=0.1, right=0.9, bottom=0.075, top=0.908, hspace=0.25),
)
FIGS03.rc = {
    "font.family": "sans-serif", "font.sans-serif": [FIGS03.font, "Helvetica", "DejaVu Sans"],
    "font.size": FIGS03.font_size, "axes.labelsize": FIGS03.font_size, "axes.labelcolor": FIGS03.ink,
    "text.color": FIGS03.ink, "xtick.color": FIGS03.ink, "ytick.color": FIGS03.ink, "axes.edgecolor": FIGS03.ink,
    "axes.linewidth": FIGS03.axis_width, "axes.spines.top": False, "axes.spines.right": False,
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white", "pdf.fonttype": 42,
    "ps.fonttype": 42, "legend.frameon": False, "hatch.linewidth": 0.3, "path.simplify": False,
    "axes.unicode_minus": True,
}

# Fig. S4
FIGS06 = NS(
    rc={
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans", "sans-serif"],
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "font.size": 7.5,
        "axes.labelsize": 8,
        "axes.titlesize": 8,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "legend.fontsize": 6.7,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.linewidth": 0.7,
        "xtick.major.width": 0.7,
        "ytick.major.width": 0.7,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
    },
    FIGSIZE=(7.25, 3.18),
    ADJUST=dict(left=0.115, right=0.985, top=0.92, bottom=0.255, wspace=0.30),
    PALETTE={"Highest": get_colors("Blues", 9)[8], "Median": get_colors("Blues", 9)[6],
             "Lowest": get_colors("Blues", 9)[4]},   # ordered: darker = higher profit
    REFERENCE_COST=4.25,
    ALL_FIGSIZE=(10.4, 6.2),
    ALL_ADJUST=dict(left=0.085, right=0.995, top=0.91, bottom=0.11, wspace=0.12, hspace=0.34),
    savefig={"bbox_inches": "tight"},
)

# Fig. S5
FIGS07 = NS(
    rc={
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans", "sans-serif"],
        "font.size": 7.2,
        "axes.titlesize": 8.2,
        "axes.labelsize": 7.4,
        "xtick.labelsize": 6.7,
        "ytick.labelsize": 6.8,
        "axes.linewidth": 0.55,
        "xtick.major.width": 0.45,
        "ytick.major.width": 0.45,
        "axes.spines.left": False,
        "axes.spines.bottom": False,
        "axes.spines.right": False,
        "axes.spines.top": False,
        "legend.frameon": False,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    },
    FIGSIZE=(7.35, 6.25),
    GRID=dict(height_ratios=[1.0, 1.14], width_ratios=[1.0, 1.0, 0.045], hspace=0.18, wspace=0.105, left=0.070,
              right=0.975, top=0.965, bottom=0.112),
    CAPACITY_CMAP="GnBu", NAB_CMAP="RdBu",   # NAB: negative red, positive blue (as Fig. 5)
    savefig={"bbox_inches": "tight"},
)

# Rolling-horizon figure -- Fig. 7 style (fonts, sizes, gridlines, layout)
FIG_ROLLING = NS(
    rc=FIG07.rc,
    FIGSIZE=FIG07.FIGSIZE,
    ADJUST=FIG07.ADJUST,
    CROP_PAD=FIG07.CROP_PAD,
    EXPERIMENTS={"S1": dict(marker="o", color=get_colors("Dark2", 3)[0], dy=-.19),
                 "S2": dict(marker="s", color=get_colors("Dark2", 3)[1], dy=0.0),
                 "S3": dict(marker="^", color=get_colors("Dark2", 3)[2], dy=.19)},
    # three panels: same margins as Fig. 7, wspace scaled so the absolute gap matches the two-panel figure
    ADJUST3=dict(FIG07.ADJUST, wspace=.115),
    # panel c (S3 losses): S3 triangle, open for the standalone PSH, filled for wind-PV-PSH
    LOSS={"loss_psh": dict(marker="^", face="white", edge=get_colors("Dark2", 3)[2], lw=.7, dy=-.12),
          "loss_h": dict(marker="^", face=get_colors("Dark2", 3)[2], edge=get_colors("Dark2", 3)[2], lw=.45, dy=.12)},
)

# Diagnostic of the Fig. 7 exceptions -- Fig. 7 style
FIGS_BCR = NS(
    rc=FIG07.rc,
    FIGSIZE=FIG07.FIGSIZE,
    GRID=dict(left=.045, right=.994, bottom=.107, top=.905, wspace=.30, width_ratios=[1.0, 1.0]),
    CROP_PAD=FIG07.CROP_PAD,
    COLORS=FIG07.COLORS,                       # R wind-PV-only, H behind existing PSH
    VRE_VALUE_COLOR=get_colors("Blues", 9)[2], PSH_LOSS_COLOR=get_colors("Greys", 9)[2], BAR_HEIGHT=.62,
    OTHER_COLOR=EC["H"], EXCEPTION_COLOR=EC["V"],
    SIZE_PER_RATIO2=26.0,                      # marker area (pt^2) = SIZE_PER_RATIO2 * capacity ratio^2
    SIZE_LEGEND=(0.8, 1.2, 1.6),
    LABEL_OFFSETS={"SE": (0, 7, "center"), "EE": (6, -3, "left"), "FI": (0, -7, "center"),
                   "LV": (-6, 0, "right"), "LT": (-6, 2, "right"), "NO": (0, -7, "center"),
                   "SI": (8, -1, "left")},  # points from the marker centre, horizontal alignment
)
