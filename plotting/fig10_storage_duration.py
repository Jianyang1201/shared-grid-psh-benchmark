"""Fig. 10: storage-duration sensitivity, 4-12 h, wind/PV fixed at the 8 h design C_h*.
Curves count the markets whose revenue reaches 80 % / 90 % of its 12 h revenue:
a standalone PSH arbitrage revenue (generation revenue - pumping cost), column m_psh;
b revenue added by PSH (hybrid market revenue - same-capacity wind-PV-only revenue at fixed C_h*), column v_hybrid.

Data: results/sensitivity_storage_duration.xlsx, sheet thresholds.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
from matplotlib.lines import Line2D   # noqa: E402

from plotting import common, style   # noqa: E402

S = style.FIG10
NAME = "fig10_storage_duration"
PANELS = [("m_psh", "a", "Standalone PSH: arbitrage revenue"),
          ("v_hybrid", "b", "Hybrid: revenue added by PSH")]


def load():
    return common.read_result("sensitivity_storage_duration", "thresholds")


def draw(df, out_dir=None, name=NAME, panels=PANELS):
    common.apply_rc(S.rc)
    fig, axes = plt.subplots(1, 2, figsize=S.FIGSIZE, sharey=True)
    for ax, (panel, letter, title) in zip(axes, panels):
        rows = df[df.panel == panel].sort_values("duration_h")
        x = rows.duration_h.to_numpy()
        ax.axvline(S.BENCHMARK_DURATION_H, color="#9E9E9E", lw=0.65, ls=(0, (3, 2)), zorder=0)
        ax.annotate("8 h benchmark", xy=(S.BENCHMARK_DURATION_H, 0.16), xycoords=ax.get_xaxis_transform(),
                    xytext=(3, 0), textcoords="offset points", ha="left", va="center", fontsize=6.3, color="#666666")
        for col, label, color, marker in S.LINE_CONFIG:
            ax.plot(x, rows[col].to_numpy(), color=color, lw=1.25, marker=marker, ms=3.4, markerfacecolor="white",
                    markeredgewidth=0.8, label=label, zorder=2)
        ax.text(0.0, 1.025, letter, transform=ax.transAxes, ha="left", va="bottom", fontsize=7.2, fontweight="bold",
                clip_on=False)
        ax.annotate(title, xy=(0.0, 1.025), xycoords="axes fraction", xytext=(10, 0), textcoords="offset points",
                    ha="left", va="bottom", fontsize=7.2, fontweight="normal", annotation_clip=False)
        ax.set_xlabel("PSH storage duration (h)")
        ax.set_xlim(3.75, 12.25)
        ax.set_xticks(S.DURATIONS)
        ax.set_ylim(-0.5, 29)
        ax.set_yticks([0, 5, 10, 15, 20, 25, 28])   # top tick at the 28 markets
        ax.grid(axis="y", color="#D9D9D9", lw=0.45, alpha=0.8)
        ax.tick_params(axis="both", labelsize=6.8)
    axes[0].set_ylabel("Number of markets")
    handles = [Line2D([0], [0], color=color, lw=1.25, marker=marker, ms=3.4, markerfacecolor="white",
                      markeredgewidth=0.8, label=label) for _, label, color, marker in S.LINE_CONFIG]
    fig.legend(handles=handles, **S.LEGEND)
    fig.subplots_adjust(**S.ADJUST)
    return common.save(fig, name, out_dir, **S.savefig)


def main():
    draw(load())


if __name__ == "__main__":
    main()
