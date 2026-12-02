"""Fig. S3: hourly dispatch of the hybrid design C_h* in one 96-hour window per representative market.

Upper strip: curtailment; main axis: wind export, PV export and PSH generation stacked above zero,
PSH pumping below zero, 1 MW export limit; right axis: day-ahead price.
Wind/PV export split: direct VRE export = max(grid, 0) - PSH generation, shared between wind and PV
in proportion to their available output in that hour.
Window: the old scoring rule (PSH throughput 0.40, mode switches 0.25, curtailment 0.20, price
variability 0.10, export variability 0.05, each min-max normalised within a year; windows with
> 2 MWh of both generation and pumping preferred); the best-scoring year wins.

Dates follow the real calendar (the data have no 29 February).
Data: results/03_hybrid_design/hourly/<market>.parquet, results/03_hybrid_design.xlsx (summary).
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import matplotlib.pyplot as plt   # noqa: E402
import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402
from matplotlib import patheffects   # noqa: E402
from matplotlib.lines import Line2D   # noqa: E402
from matplotlib.patches import Patch   # noqa: E402
from matplotlib.ticker import FixedLocator, FuncFormatter, MaxNLocator   # noqa: E402
from matplotlib.transforms import Bbox   # noqa: E402

from core import config   # noqa: E402
from plotting import common, style   # noqa: E402

S = style.FIGS03
NAME = "figS03_dispatch_96h"
WINDOW = 96


def timestamps(year, hour):
    """Calendar time of hour-in-year (1-based) for 8760-hour years without 29 February."""
    days = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    days = days[~((days.month == 2) & (days.day == 29))]
    hour = np.asarray(hour) - 1
    return days[hour // 24] + pd.to_timedelta(hour % 24, unit="h")


def dispatch_frame(market, wind_mw, pv_mw):
    """Hourly columns used by the figure, from the run/03 hourly parquet."""
    h = common.read_hourly(market)
    wind_av, pv_av = wind_mw * h.wind_cf, pv_mw * h.pv_cf
    total = (wind_av + pv_av).to_numpy()
    share_wind = np.divide(wind_av.to_numpy(), total, out=np.zeros(len(h)), where=total > 1e-12)
    direct = np.clip(h.grid_mw.clip(lower=0) - h.pg_mw, 0, None)
    return pd.DataFrame({"year": h.year, "hour_in_year": h.hour, "price_eur_mwh": h.price,
                         "wind_export_mw": direct * share_wind, "pv_export_mw": direct * (1 - share_wind),
                         "psh_generation_mw": h.pg_mw, "psh_pumping_mw": h.pp_mw, "curtailment_mw": h.curtailment_mw,
                         "hybrid_export_mw": h.grid_mw.clip(lower=0)})


def _norm(s):
    if s.notna().sum() <= 1 or s.max() == s.min():
        return pd.Series(0.0, index=s.index)
    return (s - s.min()) / (s.max() - s.min())


def _switches(gen, pump):
    mode = pd.Series(np.where(gen > .05, 1, np.where(pump > .05, -1, 0)))
    return ((mode != mode.shift(1)) & (mode != 0) & (mode.shift(1) != 0)).astype(float)


def select_window(df):
    """Highest-scoring 96-hour window over all years; returns (window rows, info dict)."""
    best = None
    for year, y in df.groupby("year", sort=True):
        y = y.sort_values("hour_in_year").reset_index(drop=True)
        gen, pump = y.psh_generation_mw.fillna(0), y.psh_pumping_mw.fillna(0)
        roll = lambda s: s.rolling(WINDOW)   # noqa: E731
        score = (.40 * _norm(roll(gen + pump).sum()) + .25 * _norm(roll(_switches(gen, pump)).sum())
                 + .20 * _norm(roll(y.curtailment_mw.fillna(0)).sum())
                 + .10 * _norm(roll(y.price_eur_mwh.ffill().bfill()).std().fillna(0))
                 + .05 * _norm(roll(y.hybrid_export_mw.diff().abs().fillna(0)).sum()))
        valid = (roll(gen).sum() > 2.0) & (roll(pump).sum() > 2.0)
        end = score[valid].idxmax() if valid.any() else score.idxmax()
        start = int(end) - WINDOW + 1
        if start >= 0 and (best is None or score[end] > best[0]):
            best = (float(score[end]), int(year), y.iloc[start:int(end) + 1].copy())
    score, year, w = best
    stamps = timestamps(year, w.hour_in_year)
    w["hour_from_window_start"] = np.arange(WINDOW)
    info = {"year": year, "start": stamps[0], "end": stamps[-1], "score": score,
            "switch_count": float(_switches(w.psh_generation_mw.to_numpy(), w.psh_pumping_mw.to_numpy()).sum())}
    return w, info


def load(markets=config.REPRESENTATIVE_MARKETS):
    design = common.read_result("03_hybrid_design", "summary").set_index("market")
    frames, windows = [], []
    for m in markets:
        w, info = select_window(dispatch_frame(m, *design.loc[m, ["wind_mw", "pv_mw"]]))
        frames.append(w.assign(market=m))
        windows.append({"market": m, **info})
    return pd.concat(frames, ignore_index=True), windows


def _hourly(values):
    arr = np.asarray(values, dtype=float)
    return np.r_[arr, arr[-1]]


def _fill(ax, edges, lower, upper, **kwargs):
    return ax.fill_between(edges, lower, upper, step="post", **kwargs)


def _axes_base(ax, last=False):
    ax.set_xlim(0, S.window_hours)
    ax.tick_params(axis="both", labelsize=S.tick_size, width=S.axis_width, length=2.5, pad=3)
    ax.tick_params(axis="x", which="both", labelbottom=last, bottom=last)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["bottom"].set_visible(last)
    ax.set_axisbelow(True)
    for boundary in range(24, S.window_hours, 24):
        ax.axvline(boundary, color=S.reference, lw=0.4, zorder=0)


def _price_axis(ax, edges, prices):
    pax = ax.twinx()
    pax.patch.set_visible(False)
    line, = pax.step(edges, prices, where="post", lw=S.price_width, color=S.price, zorder=10)
    line.set_path_effects([patheffects.Stroke(linewidth=S.price_width + 0.45, foreground="white"), patheffects.Normal()])
    lo, hi = float(np.min(prices)), float(np.max(prices))
    padding = max((hi - lo) * 0.08, 1.0)
    pax.set_ylim(lo - padding, hi + padding)
    pax.yaxis.set_major_locator(MaxNLocator(nbins=4, steps=[1, 2, 2.5, 5, 10]))
    pax.tick_params(axis="y", labelsize=S.tick_size, colors=S.price, width=S.axis_width, length=2.5, pad=3)
    for side in ("top", "left", "bottom"):
        pax.spines[side].set_visible(False)
    pax.spines["right"].set_visible(True)
    pax.spines["right"].set_color(S.price)
    pax.spines["right"].set_linewidth(S.axis_width)
    return pax


def _legend(fig):
    handles = [Patch(facecolor=c, edgecolor="none", label=label) for c, label in
               [(S.wind, "Wind export"), (S.pv, "PV export"), (S.generation, "PSH generation"), (S.pumping, "PSH pumping")]]
    fig.legend(handles=handles, loc="upper center", ncol=4, bbox_to_anchor=(0.5, 0.997), fontsize=S.legend_size,
               handlelength=1.5, handleheight=0.85, columnspacing=1.5, handletextpad=0.5, borderaxespad=0.4)
    lower = [Patch(facecolor=S.curtailment, edgecolor=S.curtailment_edge, linewidth=0.45, label="Curtailment (upper strip)"),
             Line2D([], [], color=S.price, lw=S.price_width, label="Day-ahead price"),
             Line2D([], [], color=S.ink, lw=S.limit_width, ls=(0, (4, 2.5)), label="1 MW export limit")]
    fig.legend(handles=lower, loc="upper center", ncol=3, bbox_to_anchor=(0.5, 0.97), fontsize=S.legend_size,
               handlelength=1.8, columnspacing=1.5, handletextpad=0.5, borderaxespad=0.4)


def _title(ax, index, market, window):
    title_y = 1.27
    ax.text(0, title_y, chr(97 + index), transform=ax.transAxes, ha="left", va="bottom", fontsize=S.panel_size,
            fontweight="bold", clip_on=False)
    ax.annotate(market, xy=(0, title_y), xycoords="axes fraction", xytext=(S.panel_name_offset_pt, 0),
                textcoords="offset points", ha="left", va="bottom", fontsize=S.panel_size, fontweight="normal",
                annotation_clip=False)
    date = f"{window['start']:%d %b %Y %H:%M} – {window['end']:%d %b %Y %H:%M}"
    ax.text(1, title_y, date, transform=ax.transAxes, ha="right", va="bottom", fontsize=S.date_size, color="#4A4A4A",
            clip_on=False)


def draw(plot_df, windows, out_dir=None, name=NAME):
    """plot_df: market, hour_from_window_start, wind/pv_export_mw, psh_generation_mw, psh_pumping_mw,
    curtailment_mw, price_eur_mwh; windows: list of {market, start, end} in panel order."""
    common.apply_rc(S.rc)
    fig = plt.figure(figsize=(S.width_mm / 25.4, S.height_mm / 25.4))
    outer = fig.add_gridspec(4, 1, **S.OUTER)
    curtail_max = max(1.0, math.ceil(float(plot_df.curtailment_mw.max())))
    pumping_max = float(plot_df.psh_pumping_mw.max())
    export_max = max(S.grid_export_limit_mw,
                     float((plot_df.wind_export_mw + plot_df.pv_export_mw + plot_df.psh_generation_mw).max()))
    common_main = (-pumping_max - 0.09, export_max + 0.16)
    all_main, share = [], None
    for index, window in enumerate(windows):
        sub = plot_df[plot_df.market == window["market"]].sort_values("hour_from_window_start")
        x = sub.hour_from_window_start.to_numpy(float)
        edges = np.r_[x, x[-1] + 1]
        wind, pv = _hourly(sub.wind_export_mw), _hourly(sub.pv_export_mw)
        gen, pump = _hourly(sub.psh_generation_mw), _hourly(sub.psh_pumping_mw)
        curt, prices = _hourly(sub.curtailment_mw), _hourly(sub.price_eur_mwh)
        renewable, total = wind + pv, wind + pv + gen
        inner = outer[index].subgridspec(2, 1, height_ratios=[0.21, 0.79], hspace=0.095)
        track = fig.add_subplot(inner[0], sharex=share)
        ax = fig.add_subplot(inner[1], sharex=track)
        _axes_base(track)
        _fill(track, edges, 0, curt, facecolor=S.curtailment, edgecolor="none", zorder=2)
        track.step(edges, curt, where="post", color=S.curtailment_edge, lw=0.5, zorder=3)
        track.set_ylim(0, curtail_max + 0.2)
        track.set_yticks([0, curtail_max])
        track.tick_params(axis="y", labelsize=6.3, length=2, pad=3)
        track.set_ylabel("Curt.\n(MW)", rotation=0, fontsize=6.3, ha="right", va="center", labelpad=8)
        track.axhline(0, color="#AAAAAA", lw=0.35)
        _title(track, index, window["market"], window)
        ax.set_ylim(*common_main)
        ax.set_yticks([-1, -0.5, 0, 0.5, 1])
        for low, high, color in [(0, wind, S.wind), (wind, renewable, S.pv), (renewable, total, S.generation)]:
            _fill(ax, edges, low, high, facecolor=color, edgecolor="white", linewidth=0.25, zorder=3)
        _fill(ax, edges, -pump, 0, facecolor=S.pumping, edgecolor="white", linewidth=0.25, zorder=3)
        share = ax
        _axes_base(ax, last=index == len(windows) - 1)
        ax.set_ylabel("Power (MW)", labelpad=5)
        ax.yaxis.set_major_formatter(FuncFormatter(lambda val, pos: f"{val:g}".replace("-", "−")))
        ax.step(edges, total, where="post", color="#46515A", lw=S.boundary_width, zorder=4)
        ax.axhline(0, color=S.ink, lw=S.baseline_width, zorder=6)
        ax.axhline(S.grid_export_limit_mw, color=S.ink, lw=S.limit_width, ls=(0, (4, 2.5)), zorder=7)
        _price_axis(ax, edges, prices)
        all_main.append(ax)
    bottom = all_main[-1]
    bottom.set_xticks([12, 36, 60, 84], labels=["Day 1", "Day 2", "Day 3", "Day 4"])
    bottom.xaxis.set_minor_locator(FixedLocator([0, 24, 48, 72, 96]))
    bottom.tick_params(axis="x", which="major", length=0, pad=3)
    bottom.tick_params(axis="x", which="minor", length=2.5)
    bottom.set_xlabel("Time within selected 96-hour window", labelpad=3)
    fig.text(0.988, 0.49, "Day-ahead electricity price (EUR MWh$^{-1}$)", rotation=90, ha="right", va="center",
             fontsize=S.font_size, color=S.price)
    _legend(fig)
    # Trim only empty canvas below the x label; width and panel positions are kept.
    fig.canvas.draw()
    content = fig.get_tightbbox(fig.canvas.get_renderer())
    width, height = fig.get_size_inches()
    crop = Bbox.from_extents(0.0, max(0.0, content.y0 - S.bottom_padding_mm / 25.4), width, height)
    return common.save(fig, name, out_dir, bbox_inches=crop, pad_inches=0)


def main():
    plot_df, windows = load()
    for w in windows:
        print(f"{w['market']}: {w['start']:%Y-%m-%d %H:%M} - {w['end']:%Y-%m-%d %H:%M}, score {w['score']:.3f}, "
              f"{w['switch_count']:.0f} mode switches")
    draw(plot_df, windows)


if __name__ == "__main__":
    main()
