"""Diagnostic (Fig. S5 of the first revision, not in the current paper): average daily price spread vs annual standalone PSH net arbitrage profit, one panel per
year, points coloured by PSH generation hours (= generation MWh at 1 MW), with OLS fit and 95 % CI.

The spread definition follows Fig. 4 (SPREAD parameter).
adjustText is used for label repelling only if it is installed.
Data: results/01_standalone_psh.xlsx, sheet annual.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
from matplotlib import colors as mcolors   # noqa: E402
from matplotlib import patheffects as path_effects   # noqa: E402
from matplotlib.ticker import FormatStrFormatter, MultipleLocator   # noqa: E402
from scipy import stats   # noqa: E402

from core import config   # noqa: E402
from plotting import common, style   # noqa: E402
from plotting.colorbrewer import blend_cmap   # noqa: E402
from plotting.fig04_standalone_psh import SPREAD   # noqa: E402

try:
    from adjustText import adjust_text
except ImportError:
    adjust_text = None

S = style.FIGS05
NAME = "figS05_spread_vs_profit"


def load(spread=SPREAD):
    t = common.read_result("01_standalone_psh", "annual")
    return t.rename(columns={"market": "Country", "year": "Year", f"daily_spread_{spread}": "Price_spread",
                             "pi_psh": "PSH_arbitrage_profit", "psh_generation_mwh": "PSH_generation_hours"})[
        ["Country", "Year", "Price_spread", "PSH_arbitrage_profit", "PSH_generation_hours"]]


def nice_tick(data_range):
    if not np.isfinite(data_range) or data_range <= 0:
        return 1.0
    rough = data_range / 5
    mag = 10 ** np.floor(np.log10(rough))
    residual = rough / mag
    return mag if residual <= 1.5 else 2 * mag if residual <= 3.5 else 5 * mag if residual <= 7.5 else 10 * mag


def add_country_labels(ax, x, y, labels, slope, intercept):
    texts = []
    for i, lab in enumerate(labels):
        dx = 4 if x[i] < np.median(x) else 3
        dy = 4 if y[i] <= (slope * x[i] + intercept) else 1
        txt = ax.annotate(lab, xy=(x[i], y[i]), xytext=(dx, dy), textcoords="offset points", fontsize=5.5,
                          color=S.LABEL_COLOR, ha="left", va="bottom", zorder=4,
                          bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.70))
        txt.set_path_effects([path_effects.withStroke(linewidth=0.8, foreground="white", alpha=0.85),
                              path_effects.Normal()])
        texts.append(txt)
    if adjust_text is not None:
        adjust_text(texts, ax=ax, x=x, y=y, expand_points=(1.08, 1.15), expand_text=(1.06, 1.12), force_points=0.18,
                    force_text=0.22, lim=300, arrowprops=dict(arrowstyle="-", color="#8A8A8A", lw=0.35, alpha=0.55))


def plot_one_panel(ax, panel, panel_label, row, col, cmap, norm):
    ax.set_facecolor("white")
    x = panel["Price_spread"].to_numpy(dtype=float)
    y = panel["PSH_arbitrage_profit"].to_numpy(dtype=float) / 1000.0
    hours = panel["PSH_generation_hours"].to_numpy(dtype=float)
    slope, intercept, r_value, p_value, _ = stats.linregress(x, y)
    n = len(x)
    x_fit = np.linspace(x.min() - 5, x.max() + 5, 300)
    y_fit = slope * x_fit + intercept
    s_err = np.sqrt(np.sum((y - (slope * x + intercept)) ** 2) / (n - 2))
    se_fit = s_err * np.sqrt(1 / n + (x_fit - x.mean()) ** 2 / np.sum((x - x.mean()) ** 2))
    t_crit = stats.t.ppf(0.975, df=n - 2)
    ax.fill_between(x_fit, y_fit - t_crit * se_fit, y_fit + t_crit * se_fit, color=S.LINE_COLOR, alpha=0.12,
                    linewidth=0, zorder=1)
    ax.plot(x_fit, y_fit, linestyle="--", linewidth=1.4, color=S.LINE_COLOR, zorder=2, label="Linear fit")
    ax.scatter(x, y, s=40, c=hours, cmap=cmap, norm=norm, alpha=0.92, edgecolors="white", linewidth=0.6, zorder=3)
    add_country_labels(ax, x, y, panel["Country"].astype(str).to_numpy(), slope, intercept)

    x_pad, y_pad = (x.max() - x.min()) * 0.15, (y.max() - y.min()) * 0.18
    x_lo, x_hi, y_lo, y_hi = x.min() - x_pad, x.max() + x_pad, y.min() - y_pad, y.max() + y_pad
    ax.set_xlim(x_lo, x_hi)
    ax.set_ylim(y_lo, y_hi)
    ax.xaxis.set_major_locator(MultipleLocator(nice_tick(x_hi - x_lo)))
    ax.yaxis.set_major_locator(MultipleLocator(nice_tick(y_hi - y_lo)))
    ax.xaxis.set_major_formatter(FormatStrFormatter("%.0f"))
    ax.yaxis.set_major_formatter(FormatStrFormatter("%.0f"))
    ax.grid(which="major", axis="both", linestyle="--", linewidth=0.5, color=S.GRID_COLOR, alpha=0.85)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_linewidth(0.8)
    ax.spines["bottom"].set_linewidth(0.8)
    ax.text(0.0, 1.025, panel_label[0], transform=ax.transAxes, ha="left", va="bottom", fontsize=9.5,
            fontweight="bold", clip_on=False)
    ax.annotate(panel_label[2:], xy=(0.0, 1.025), xycoords="axes fraction", xytext=(12, 0),
                textcoords="offset points", ha="left", va="bottom", fontsize=9.5, fontweight="normal",
                annotation_clip=False)
    ax.set_xlabel("Average daily spread (EUR/MWh)" if row == S.NROWS - 1 else "", labelpad=5)
    ax.set_ylabel("PSH arbitrage profit (10^3 EUR/yr)" if col == 0 else "", labelpad=5)
    leg = ax.legend(loc="upper left", frameon=True, framealpha=1.0, facecolor="white", edgecolor="#C8C8C8",
                    fontsize=7, borderpad=0.4, handlelength=2.0)
    leg.get_frame().set_linewidth(0.6)
    p_text = r"$p < 0.001$" if p_value < 0.001 else rf"$p = {p_value:.3f}$"
    eq_text = (rf"$y = {slope:.2f}x {intercept:+.1f}$" + "\n" + rf"$R^2 = {r_value ** 2:.3f}$, " + p_text + "\n"
               + rf"$n = {n}$")
    ax.text(0.97, 0.05, eq_text, transform=ax.transAxes, ha="right", va="bottom", fontsize=6.5, color="#2F2F2F",
            bbox=dict(boxstyle="round,pad=0.22", facecolor="white", edgecolor="#D0D0D0", linewidth=0.6,
                      alpha=0.95))


def draw(df, out_dir=None, name=NAME):
    common.apply_rc(S.rc)
    cmap = blend_cmap(S.GENERATION_COLORS, name="YlGnBu_9_from3")
    norm = mcolors.Normalize(vmin=float(df.PSH_generation_hours.min()), vmax=float(df.PSH_generation_hours.max()))
    order = {m: i for i, m in enumerate(config.MARKETS)}
    fig, axes = plt.subplots(S.NROWS, S.NCOLS, figsize=S.FIGSIZE)
    fig.patch.set_facecolor("white")
    labels = ["a 2019", "b 2020", "c 2021", "d 2022", "e 2023", "f 2024"]
    for idx, (year, label) in enumerate(zip(config.YEARS, labels)):
        row, col = divmod(idx, S.NCOLS)
        panel = df[df.Year == year].sort_values("Country", key=lambda s: s.map(order))
        plot_one_panel(axes[row, col], panel, label, row, col, cmap, norm)
    fig.subplots_adjust(**S.ADJUST)
    mappable = plt.cm.ScalarMappable(norm=norm, cmap=cmap)
    mappable.set_array([])
    cbar = fig.colorbar(mappable, cax=fig.add_axes(S.CBAR_AX))
    cbar.set_label("PSH generation hours (h yr$^{-1}$)", labelpad=8)
    cbar.ax.tick_params(labelsize=7.5, width=0.7, length=3)
    cbar.outline.set_linewidth(0.6)
    return common.save(fig, name, out_dir, **S.savefig)


def main(spread=SPREAD):
    draw(load(spread))


if __name__ == "__main__":
    main()
