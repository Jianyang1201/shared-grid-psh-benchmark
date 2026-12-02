"""Supplementary Fig. S8: duration curves of the net exchange at the shared 1 MW grid connection.

One panel per market (4 x 7, market order of Fig. S2 and S9: config.MARKETS, alphabetical, row-major). Each
panel shows the three cases of run/06 (standalone PSH, wind-PV only at C_v*, hybrid at C_h*): all 52,560
hours of 2019-2024 sorted from the highest to the lowest net exchange / connection capacity (+1 = full
export, -1 = full import); x = share of hours (%). S0 perfect foresight. The label in each panel gives the
export utilisation U (2019-2024 mean of annual export energy / (1 MW x 8760 h), by_market sheet of
results/06_connection_utilisation.xlsx) of the cases in U_CASES, in the legend order and colours.
Sized for the double-column page width (190 mm); fonts and font sizes as Fig. S2 (style.FIGS02).
Colours: ColorBrewer Set1 entity colours shared with Fig. 7 (plotting/colorbrewer.ENTITY_COLORS).
Data: results/06_connection_utilisation/hourly/{market}.parquet and results/06_connection_utilisation.xlsx
(run/06_connection_utilisation.py). Output: figures/ and figures/manuscript_R1/, PDF + PNG at 600 dpi.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
from matplotlib.lines import Line2D   # noqa: E402
from matplotlib.offsetbox import AnchoredOffsetbox, HPacker, TextArea   # noqa: E402

from core import config, io   # noqa: E402
from plotting import common, style   # noqa: E402
from plotting.colorbrewer import ENTITY_COLORS as EC   # noqa: E402

S = style.FIGS02                         # SM multi-panel fonts: font_size 7.0, tick_size 5.8, panel_size 7.3
NAME = "figS08_connection_duration"
STEP = "06_connection_utilisation"
DPI = 600
ROWS, COLS = 4, 7
FIGSIZE = (190 / 25.4, 128 / 25.4)       # double-column full width
ADJUST = dict(left=0.072, right=0.995, bottom=0.085, top=0.905, wspace=0.10, hspace=0.34)
N_POINTS = 2001                          # points per curve after resampling the 52,560 sorted hours (0.05 % steps)
# (case, legend label, colour, line width); legend and U-label order
CASES = [("standalone", "Standalone PSH", EC["Standalone PSH"], 0.85),
         ("vre_only", "Wind–PV only ($C_v^*$)", EC["V"], 0.85),
         ("hybrid", "Hybrid (wind–PV behind existing PSH, $C_h^*$)", EC["H"], 0.95)]
DRAW_ORDER = ["vre_only", "standalone", "hybrid"]   # hybrid on top (it overlaps wind-PV only on the +1 plateau)
# Two values only: with all three ("U: 20 / 68 / 79%", 64 % of the panel width) the label touches the standalone
# curve in EE and comes within ~1 pt of it in LT and LV; with two the smallest gap is 12 pt (EE).
U_CASES = ("vre_only", "hybrid")
U_SIZE = S.tick_size
U_ANCHOR = (0.025, 0.035)                # lower-left corner of the label, axes fraction (empty in every panel)
LABEL_TEXT = "#333333"
REFERENCE = dict(color="#7A7A7A", lw=0.45, zorder=1)


def duration_curve(values, capacity_mw=config.GRID_EXPORT_MW, n=N_POINTS):
    """Sorted (descending) exchange / capacity, resampled at n evenly spaced hour shares (0-100 %)."""
    y = np.sort(np.asarray(values, dtype=float))[::-1] / capacity_mw
    share = (np.arange(len(y)) + 0.5) / len(y) * 100
    x = np.linspace(0, 100, n)
    return x, np.interp(x, share, y)


def load(markets=config.MARKETS):
    """{market: {case: (x, y)}} from the run/06 hourly files and {market: {case: U}} from by_market."""
    curves = {}
    for m in markets:
        h = io.read_hourly(STEP, m)
        n = h.groupby("case", observed=True).size()
        if (n != len(config.YEARS) * config.HOURS_PER_YEAR).any():
            raise ValueError(f"{m}: expected {len(config.YEARS) * config.HOURS_PER_YEAR} hours per case, got {dict(n)}")
        curves[m] = {case: duration_curve(g.net_exchange_mw.to_numpy()) for case, g in h.groupby("case", observed=True)}
    u = common.read_result(STEP, "by_market").pivot(index="market", columns="case", values="export_utilisation")
    return curves, {m: u.loc[m].to_dict() for m in markets}


def u_label(ax, u, cases=U_CASES):
    """'U: a / b / c%' in the lower-left corner, each number in its case colour."""
    colour = {case: c for case, _, c, _ in CASES}
    parts = [TextArea("U: ", textprops=dict(color=LABEL_TEXT, size=U_SIZE))]
    for i, case in enumerate(cases):
        if i:
            parts.append(TextArea(" / ", textprops=dict(color=LABEL_TEXT, size=U_SIZE)))
        parts.append(TextArea(f"{100 * u[case]:.0f}", textprops=dict(color=colour[case], size=U_SIZE,
                                                                       weight="bold")))
    parts.append(TextArea("%", textprops=dict(color=LABEL_TEXT, size=U_SIZE)))
    box = AnchoredOffsetbox(loc="lower left", child=HPacker(children=parts, align="baseline", pad=0, sep=0),
                            bbox_to_anchor=U_ANCHOR, bbox_transform=ax.transAxes, frameon=False, pad=0,
                            borderpad=0)
    ax.add_artist(box)
    return box


def label_clashes(fig, boxes, curves, pad_pt=1.0):
    """Markets whose U label box contains a point of any drawn curve or of the y = 0 line."""
    renderer = fig.canvas.get_renderer()
    pad = pad_pt * fig.dpi / 72
    out = []
    for (market, ax), box in boxes.items():
        bb = box.get_window_extent(renderer).padded(pad)
        points = [np.column_stack(curves[market][case]) for case in curves[market]]
        points.append(np.array([[0, 0], [100, 0]]))
        hit = False
        for p in points:
            if len(p) == 2:     # the y = 0 reference line
                y0 = ax.transData.transform([[0, 0]])[0, 1]
                hit |= bb.y0 <= y0 <= bb.y1
                continue
            xy = ax.transData.transform(p)
            hit |= bool(((xy[:, 0] >= bb.x0) & (xy[:, 0] <= bb.x1) & (xy[:, 1] >= bb.y0) & (xy[:, 1] <= bb.y1)).any())
        if hit:
            out.append(market)
    return out


def draw(curves, utilisation, name=NAME, u_cases=U_CASES):
    common.apply_rc(S.rc)
    fig, axes = plt.subplots(ROWS, COLS, figsize=FIGSIZE, sharex=True, sharey=True)
    style_of = {case: (label, color, lw) for case, label, color, lw in CASES}
    boxes = {}
    for ax, market in zip(axes.flat, curves):
        ax.axhline(0, **REFERENCE)
        for case in DRAW_ORDER:
            x, y = curves[market][case]
            ax.plot(x, y, color=style_of[case][1], lw=style_of[case][2], solid_joinstyle="miter", zorder=2)
        ax.set_title(market, fontsize=S.panel_size, pad=2.5, loc="left", fontweight="bold")
        ax.set_xlim(0, 100)
        ax.set_ylim(-1.06, 1.06)
        ax.set_xticks([0, 50, 100])
        ax.set_yticks([-1, -0.5, 0, 0.5, 1])
        ax.set_yticklabels(["−1", "", "0", "", "1"])
        ax.tick_params(labelsize=S.tick_size, width=0.45, length=2.0, pad=1.5)
        for side in ("left", "bottom"):
            ax.spines[side].set_linewidth(0.5)
        boxes[(market, ax)] = u_label(ax, utilisation[market], u_cases)
    for ax in axes.flat[len(curves):]:
        ax.set_visible(False)
    for ax in axes[-1]:                  # keep "100" and the next panel's "0" apart
        labels = ax.get_xticklabels()
        labels[0].set_horizontalalignment("left")
        labels[-1].set_horizontalalignment("right")
    fig.subplots_adjust(**ADJUST)
    fig.supxlabel("Share of hours, 2019–2024 (%)", fontsize=S.font_size, y=0.012)
    fig.supylabel("Net exchange / connection capacity (–)\n(+1 full export, −1 full import)", fontsize=S.font_size,
                  x=0.004, linespacing=1.15)
    handles = [Line2D([], [], color=color, lw=1.3, label=label) for _, label, color, _ in CASES]
    fig.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.535, 0.985), ncol=3, frameon=False,
               fontsize=S.font_size, handlelength=1.8, columnspacing=1.6)
    fig.canvas.draw()
    clashes = label_clashes(fig, boxes, curves)
    if clashes:
        print(f"warning: U label touches a curve in {clashes}", file=sys.stderr)
    paths = []
    for out_dir in (common.FIGURES_DIR, common.MANUSCRIPT_DIR):
        out_dir.mkdir(parents=True, exist_ok=True)
        for suffix in (".pdf", ".png"):
            path = out_dir / f"{name}{suffix}"
            fig.savefig(path, dpi=DPI, bbox_inches="tight", pad_inches=0.03)
            paths.append(path)
    plt.close(fig)
    return paths


def main():
    return draw(*load())


if __name__ == "__main__":
    print("\n".join(map(str, main())))
