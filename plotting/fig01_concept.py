"""Fig. 1: concept of wind-PV added behind an existing PSH grid connection (illustrative profiles).

"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
from matplotlib.patches import Patch   # noqa: E402

from plotting import common, style   # noqa: E402

S = style.FIG01
NAME = "fig01_concept"

# Illustrative profiles (old lines 36-55)
CONNECTION_LIMIT = 1.0
PSH_RATED_POWER = 1.0
NUMERIC_TOL = 1e-9
WIND_BASE = 0.43
WIND_COMPONENTS = ((0.18, 2.0, 2.1), (-0.18, 8.7, 1.8), (0.22, 15.8, 2.3), (-0.035, 20.0, 1.75), (0.18, 24.0, 1.85))
WIND_WIGGLE_AMPLITUDES = (0.012, 0.008)
PV_START, PV_END, PV_PEAK = 6.0, 18.0, 0.94
PUMPING_FRACTION = 0.75
PUMP_START, PUMP_END = 8.0, 16.8
ETA_RT = 0.75
GEN_CENTER, GEN_WIDTH, GEN_START, GEN_END = 20.55, 1.95, 17.5, 23.75


def gaussian(x, amplitude, center, width):
    return amplitude * np.exp(-0.5 * ((x - center) / width) ** 2)


def scale_generation_to_energy(kernel, cap, target_energy, time):
    """Scale the evening generation shape to the target energy without exceeding cap (bisection)."""
    def energy(scale):
        return np.trapezoid(np.minimum(scale * kernel, cap), time)

    low, high = 0.0, 1.0
    while energy(high) < target_energy:
        high *= 2.0
    for _ in range(80):
        mid = (low + high) / 2.0
        low, high = (mid, high) if energy(mid) < target_energy else (low, mid)
    return np.minimum(high * kernel, cap)


def make_profiles():
    time = np.linspace(0, 24, 481)
    wind = np.full_like(time, WIND_BASE, dtype=float)
    for component in WIND_COMPONENTS:
        wind += gaussian(time, *component)
    wind += (WIND_WIGGLE_AMPLITUDES[0] * np.sin(2 * np.pi * time / 3.7)
             + WIND_WIGGLE_AMPLITUDES[1] * np.sin(2 * np.pi * time / 1.45 + 0.65))
    daylight = np.clip((time - PV_START) / (PV_END - PV_START), 0.0, 1.0)
    pv = PV_PEAK * np.sin(np.pi * daylight) ** 1.05
    pv[(time < PV_START) | (time > PV_END)] = 0.0
    vre_available = wind + pv

    surplus = np.maximum(vre_available - CONNECTION_LIMIT, 0.0)
    pump_window = ((time >= PUMP_START) & (time <= PUMP_END)).astype(float)
    window_taper = np.sin(np.pi * np.clip((time - PUMP_START) / (PUMP_END - PUMP_START), 0, 1)) ** 0.08
    pumping = np.minimum(PUMPING_FRACTION * surplus * pump_window * window_taper, PSH_RATED_POWER)
    renewable_export = np.minimum(vre_available, CONNECTION_LIMIT)

    kernel = np.exp(-0.5 * ((time - GEN_CENTER) / GEN_WIDTH) ** 2)
    kernel[(time < GEN_START) | (time > GEN_END)] = 0.0
    cap = np.minimum(np.maximum(CONNECTION_LIMIT - renewable_export, 0.0), PSH_RATED_POWER)
    generation = scale_generation_to_energy(kernel, cap, np.trapezoid(pumping, time) * ETA_RT, time)
    return {"time": time, "wind": wind, "vre_available": vre_available, "pumping": pumping,
            "residual_curtailment": np.maximum(surplus - pumping, 0.0), "renewable_export": renewable_export,
            "generation": generation, "total_grid_export": renewable_export + generation}


def setup_axes(ax, panel_label, panel_title):
    ax.set_xlim(0, 24)
    ax.set_ylim(S.YMIN, S.YMAX)
    ax.set_xticks([0, 6, 12, 18, 24])
    ax.set_xticklabels(["00:00", "06:00", "12:00", "18:00", "24:00"])
    ax.set_yticks([-0.5, 0, 0.5, 1.0, 1.5])
    ax.set_xlabel("Time", fontsize=S.FONT_AXIS, labelpad=5)
    ax.set_ylabel("Power (MW)", fontsize=S.FONT_AXIS, labelpad=6)
    ax.tick_params(axis="both", labelsize=S.FONT_TICK, width=S.AXIS_LW, length=3.7, direction="out")
    ax.spines["left"].set_linewidth(S.AXIS_LW)
    ax.spines["bottom"].set_linewidth(S.AXIS_LW)
    ax.axhline(0, color="black", lw=0.82, zorder=9)
    ax.axhline(CONNECTION_LIMIT, color=S.GRID_COLOR, lw=S.LIMIT_LW, linestyle=(0, (5, 4)), zorder=10)
    ax.text(0.0, 1.045, panel_label, transform=ax.transAxes, ha="left", va="bottom",
            fontsize=S.FONT_PANEL_LABEL, fontweight="bold")
    ax.text(0.087, 1.045, panel_title, transform=ax.transAxes, ha="left", va="bottom",
            fontsize=S.FONT_PANEL_TITLE, fontweight="normal")
    ax.text(*S.ANN["limit"], "1 MW shared\ngrid-connection limit", fontsize=S.FONT_SMALL,
            color=S.GRID_COLOR, ha="left", va="bottom")


def draw_availability_stack(ax, p):
    ax.fill_between(p["time"], 0, p["wind"], facecolor=S.WIND_COLOR, edgecolor=S.WIND_EDGE, lw=S.PROFILE_LW, zorder=2)
    ax.fill_between(p["time"], p["wind"], p["vre_available"], facecolor=S.PV_COLOR, edgecolor=S.PV_EDGE,
                    lw=S.PROFILE_LW, zorder=3)


def draw_curtailment(ax, time, lower, upper):
    ax.fill_between(time, lower, upper, where=upper > lower + NUMERIC_TOL, interpolate=True,
                    facecolor="#FFFCFB", edgecolor=S.CURTAIL_COLOR, hatch="///", linewidth=0.72, zorder=7)


def arrow_text(ax, text, xy, xytext, color=S.TEXT_COLOR, fontsize=S.FONT_ANNOTATION, ha="left"):
    ax.annotate(text, xy=xy, xytext=xytext, fontsize=fontsize, color=color, ha=ha, va="center",
                arrowprops=dict(arrowstyle="->", color=color, lw=S.ARROW_LW, shrinkA=1.5, shrinkB=1.5))


def draw(out_dir=None, name=NAME):
    common.apply_rc(S.rc)
    p = make_profiles()
    t = p["time"]
    fig, (ax_a, ax_b) = plt.subplots(1, 2, figsize=(S.FIG_WIDTH, S.FIG_HEIGHT))
    fig.patch.set_facecolor("white")
    fig.subplots_adjust(left=S.LEFT, right=S.RIGHT, bottom=S.BOTTOM, top=S.TOP, wspace=S.WSPACE)

    setup_axes(ax_a, "a", "Wind–PV-only reference case")
    draw_availability_stack(ax_a, p)
    draw_curtailment(ax_a, t, np.full_like(t, CONNECTION_LIMIT), p["vre_available"])
    arrow_text(ax_a, "Curtailment", *S.ANN["curtail_a"], color=S.CURTAIL_COLOR)

    setup_axes(ax_b, "b", "Wind–PV–PSH system")
    draw_availability_stack(ax_b, p)
    residual_top = CONNECTION_LIMIT + p["residual_curtailment"]
    absorbed = p["pumping"] > NUMERIC_TOL
    ax_b.fill_between(t, residual_top, p["vre_available"], where=absorbed, interpolate=True,
                      facecolor=S.ABSORBED_COLOR, edgecolor=S.ABSORBED_EDGE, linewidth=0.45, alpha=0.58, zorder=6)
    draw_curtailment(ax_b, t, np.full_like(t, CONNECTION_LIMIT), residual_top)
    ax_b.fill_between(t, 0, -p["pumping"], where=absorbed, interpolate=True, facecolor=S.PSH_PUMP_COLOR,
                      edgecolor=S.PSH_PUMP_EDGE, hatch="|||", linewidth=S.PROFILE_LW, zorder=5)
    ax_b.fill_between(t, p["renewable_export"], p["total_grid_export"], where=p["generation"] > NUMERIC_TOL,
                      interpolate=True, facecolor=S.PSH_GEN_COLOR, edgecolor=S.PSH_GEN_EDGE,
                      linewidth=S.PROFILE_LW, zorder=8)
    ax_b.plot(t, p["total_grid_export"], color=S.TOTAL_EXPORT_COLOR, lw=S.TOTAL_EXPORT_LW, zorder=11)
    arrow_text(ax_b, "PSH pumping", *S.ANN["pump"], color=S.PSH_PUMP_EDGE, ha="center")
    arrow_text(ax_b, "Residual\ncurtailment", *S.ANN["curtail_b"], color=S.CURTAIL_COLOR, ha="right")
    arrow_text(ax_b, "PSH generation", *S.ANN["generation"], color=S.PSH_GEN_EDGE, ha="right")
    ax_b.annotate("Stored renewable\nsurplus", xy=(11.5, 1.23), xytext=S.ANN["shift_text"],
                  fontsize=S.FONT_SMALL, color=S.TEXT_COLOR, ha="left", va="center",
                  arrowprops=dict(arrowstyle="->", color=S.TEXT_COLOR, lw=S.ARROW_LW, shrinkA=3.0, shrinkB=2.0,
                                  relpos=(1.0, 0.25), connectionstyle="arc3,rad=0.10"))

    handles = [
        Patch(facecolor=S.WIND_COLOR, edgecolor=S.WIND_EDGE, label="Wind"),
        Patch(facecolor=S.PV_COLOR, edgecolor=S.PV_EDGE, label="PV"),
        Patch(facecolor=S.PSH_PUMP_COLOR, edgecolor=S.PSH_PUMP_EDGE, hatch="|||", label="PSH pumping"),
        Patch(facecolor=S.PSH_GEN_COLOR, edgecolor=S.PSH_GEN_EDGE, label="PSH generation"),
        Patch(facecolor="#FFFCFB", edgecolor=S.CURTAIL_COLOR, hatch="///", label="Curtailment"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=5, frameon=False, fontsize=S.FONT_LEGEND,
               bbox_to_anchor=S.LEGEND_LOC, handlelength=1.55, handletextpad=0.45, columnspacing=1.25)
    return common.save(fig, name, out_dir, **S.savefig)


def main():
    draw()


if __name__ == "__main__":
    main()
