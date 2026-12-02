"""Rolling-horizon robustness of the PSH and hybrid economics (manuscript Section 3.4.1).

Experiments (names used in code, columns, figure and docs):
  S0  annual perfect foresight: the per-year dispatch of run/01 (standalone) and run/03 (hybrid), reused
  S1  24 h daily rolling: each day solved alone over its 24 h, all 24 h executed; daily cycle with the
      reservoir half full at every midnight (S1_MIDNIGHT_FRACTION): the first day of a year goes from E_max
      to E_max/2, every other day starts and ends at E_max/2, the last day ends at E_max
  S2  48 h rolling: day D solved over D and D+1 (SOC at window end >= SOC at window start), only D executed
  S3  as S2, but decisions use the naive price forecast of Weron (2014); see naive_forecast_source()
Cases: standalone PSH (wind = PV = 0) and the hybrid at C_h* (run/03). Wind/PV output is known; only
prices are uncertain. The executed hourly dispatch is settled at actual prices (penalty excluded).
Each year starts at E_max and its last day ends at E_max (the last S2/S3 window is truncated to that day);
SOC carries from one executed day to the next; years are independent. Gurobi: MIPGap 0.01, Threads 1.

dNAB_h under experiment Sk = NAB_h^Sk - pi_PSH^Sk (standalone and hybrid operated with the same information).
BCR_h = (mean dNAB_h + A(C_h*) + FOM(C_h*)) / (A(C_h*) + FOM(C_h*)) (metrics.bcr, the same function as run/03;
A, FOM: wind/PV annualised capex and fixed O&M). Wind-PV-only (NAB_v, BCR_v) is not affected and is read from
run/04. --aggregate-only re-aggregates the saved parts without solving.

Resumable per market x experiment x case (results/rolling_horizon/parts/<experiment>_<case>/<market>.parquet).
Usage: python sensitivity/rolling_horizon.py [--markets ...] [--experiments ...] [--processes N] [--overwrite]
       [--aggregate-only]   (--overwrite recomputes the selected experiments even if their parts exist)
Output: results/rolling_horizon.xlsx (annual, summary, key_numbers, forecast_fallbacks).
"""
import argparse
import logging
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from core import config, data, io, metrics, model   # noqa: E402

STEP = "rolling_horizon"
EXPERIMENTS = ("S1", "S2", "S3")          # S0 is read from run/01 and run/03
CASES = ("standalone", "hybrid")
DAY = 24
# S1 midnight SOC as a fraction of E_max. 1.0 (full at every midnight, the first overnight run) blocked
# pumping in the cheap night hours at the start of each day; 0.5 was chosen after comparing
# midnight levels of 0, 4 and 8 MWh.
S1_MIDNIGHT_FRACTION = 0.5
ANNUAL_COLUMNS = ["market", "year", "experiment", "case", "wind_mw", "pv_mw", "market_revenue", "nab",
                  "psh_arbitrage_profit", "psh_margin", "psh_generation_mwh", "psh_pumping_mwh", "psh_full_cycles",
                  "curtailment_mwh", "available_vre_mwh", "curtailment_rate", "annualized_capex_vre"]
log = logging.getLogger("rolling_horizon")


# ---------------------------------------------------------------- calendar and naive forecast
def year_dates(year):
    """The 365 calendar dates of a model year (data.xlsx has no 29 February)."""
    days = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    return days[~((days.month == 2) & (days.day == 29))]


def naive_forecast_source(target, latest_known, available):
    """Date whose actual prices forecast `target` (Weron 2014 naive benchmark) and the fallback used.

    target: day to forecast; latest_known: day D - 1 (last day with known prices at decision time).
    Rule: Sat/Sun/Mon -> same weekday one week earlier (target - 7); Tue-Fri -> latest known day.
    Fallbacks: missing date -> one week earlier; still missing -> nearest earlier available day;
    none -> None (caller uses actual prices).
    """
    first = target - pd.Timedelta(days=7) if target.weekday() in (5, 6, 0) else latest_known
    if first in available:
        return first, "rule"
    second = first - pd.Timedelta(days=7)
    if second in available:
        return second, "week_earlier"
    earlier = [d for d in available if d < second]
    if earlier:
        return max(earlier), "nearest_earlier"
    return None, "actual_prices"


def forecast_prices(md):
    """Decision prices for S3: {(year index, day index): (48 h forecast array, [fallback labels])}."""
    actual = {}
    for y, year in enumerate(md.years):
        for k, d in enumerate(year_dates(year)):
            actual[d] = md.price[y, DAY * k:DAY * (k + 1)]
    available = set(actual)
    out = {}
    for y, year in enumerate(md.years):
        dates = year_dates(year)
        for k, d in enumerate(dates):
            latest = d - pd.Timedelta(days=1)
            parts, labels = [], []
            targets = [d] if k == len(dates) - 1 else [d, dates[k + 1]]
            for target in targets:
                source, label = naive_forecast_source(target, latest, available)
                parts.append(actual[source] if source is not None else actual[target])
                labels.append(label)
            out[(y, k)] = (np.concatenate(parts), labels)
    return out


# ---------------------------------------------------------------- one market x experiment x case
def run_task(market, experiment, case, md, wind_mw, pv_mw):
    """Executed dispatch over all years -> annual table (actual-price settlement) and fallback counts."""
    e_max = config.PSH_GEN_MW * config.PSH_DURATION_H
    n_years, hours = md.price.shape
    n_days = hours // DAY
    m24 = model.WindowModel(DAY, wind_mw, pv_mw)
    m48 = model.WindowModel(2 * DAY, wind_mw, pv_mw) if experiment in ("S2", "S3") else None
    forecast = forecast_prices(md) if experiment == "S3" else None
    arrays = {k: np.zeros((n_years, hours)) for k in ("available", "used", "pg", "pp", "soc")}
    fallbacks, gap_max = [], 0.0
    for y in range(n_years):
        soc = e_max
        for k in range(n_days):
            last = k == n_days - 1
            length = DAY if (experiment == "S1" or last) else 2 * DAY
            sl = slice(DAY * k, DAY * k + length)
            price = md.price[y, sl]
            if experiment == "S3":
                price, labels = forecast[(y, k)]
                fallbacks += [(md.years[y], k, i, lab) for i, lab in enumerate(labels) if lab != "rule"]
            if experiment == "S1":
                out = m24.solve(price, md.wind[y, sl], md.pv[y, sl], soc,
                                e_end=e_max if last else S1_MIDNIGHT_FRACTION * e_max)
            elif last:
                out = m24.solve(price, md.wind[y, sl], md.pv[y, sl], soc, e_end=e_max)
            else:
                out = m48.solve(price, md.wind[y, sl], md.pv[y, sl], soc, e_end_min=soc)
            available, used, pg, pp, soc_path, gap, _ = out
            ex = slice(DAY * k, DAY * (k + 1))
            for name, values in (("available", available), ("used", used), ("pg", pg), ("pp", pp), ("soc", soc_path[:-1])):
                arrays[name][y, ex] = values[:DAY]
            soc = float(soc_path[DAY])
            gap_max = max(gap_max, gap)
        if abs(soc - e_max) > 1e-5:
            raise RuntimeError(f"{market} {experiment} {case} {md.years[y]}: year ends at {soc:.6f} MWh, not E_max")
    m24.dispose()
    if m48 is not None:
        m48.dispose()
    d = model.Dispatch(wind_mw, pv_mw, True, config.PSH_DURATION_H, arrays["available"], arrays["used"],
                       arrays["pg"], arrays["pp"], arrays["soc"])
    model.check_dispatch(d, md.price)
    t = metrics.annual_table(d, md.price, md.years)          # settled at actual prices
    t.insert(0, "market", market)
    t["experiment"], t["case"] = experiment, case
    t = t[ANNUAL_COLUMNS].copy()
    t["mip_gap_max"] = gap_max
    fb = pd.DataFrame(fallbacks, columns=["year", "day_index", "window_day", "fallback"])
    t["forecast_fallbacks"] = t.year.map(fb.groupby("year").size()).fillna(0).astype(int)
    t["forecast_actual_price_fallbacks"] = t.year.map(
        fb[fb.fallback == "actual_prices"].groupby("year").size()).fillna(0).astype(int)
    return t


_DATA, _DESIGN = {}, None


def _init_worker():
    global _DATA, _DESIGN
    logging.getLogger("gurobipy").setLevel(logging.WARNING)
    _DATA = data.load()
    _DESIGN = io.collect("03_hybrid_design", "summary").set_index("market")[["wind_mw", "pv_mw"]]


def _worker(task):
    market, experiment, case = task
    t0 = time.perf_counter()
    w, s = (0.0, 0.0) if case == "standalone" else map(float, _DESIGN.loc[market, ["wind_mw", "pv_mw"]])
    table = run_task(market, experiment, case, _DATA[market], w, s)
    io.save_part(STEP, market, {f"{experiment}_{case}": table})
    return task, time.perf_counter() - t0


# ---------------------------------------------------------------- aggregation
def s0_annual(markets):
    """S0 rows from run/01 (standalone) and run/03 (hybrid), in the rolling-horizon column layout."""
    sa = io.collect("01_standalone_psh", "annual", markets)
    hy = io.collect("03_hybrid_design", "annual", markets)
    a = pd.DataFrame({"market": sa.market, "year": sa.year, "experiment": "S0", "case": "standalone", "wind_mw": 0.0,
                      "pv_mw": 0.0, "market_revenue": sa.psh_margin, "nab": sa.pi_psh, "psh_arbitrage_profit": sa.pi_psh,
                      "psh_margin": sa.psh_margin, "psh_generation_mwh": sa.psh_generation_mwh,
                      "psh_pumping_mwh": sa.psh_pumping_mwh, "psh_full_cycles": sa.psh_full_cycles,
                      "curtailment_mwh": 0.0, "available_vre_mwh": 0.0, "curtailment_rate": np.nan,
                      "annualized_capex_vre": 0.0})
    b = hy.assign(experiment="S0", case="hybrid", nab=hy.nab_hybrid)
    return pd.concat([a, b[[c for c in ANNUAL_COLUMNS]]], ignore_index=True)


def aggregate(markets):
    parts = [io.collect(STEP, f"{e}_{c}", markets) for e in EXPERIMENTS for c in CASES]
    parts = [p for p in parts if not p.empty]
    annual = pd.concat([s0_annual(markets)] + parts, ignore_index=True)
    annual["fom_vre"] = metrics.fom_vre(annual.wind_mw, annual.pv_mw)   # parts store A only; FOM follows from C
    order = {e: i for i, e in enumerate(("S0",) + EXPERIMENTS)}
    annual = annual.sort_values(["market", "experiment", "case", "year"],
                                key=lambda s: s.map(order) if s.name == "experiment" else s).reset_index(drop=True)

    # Per market-year: pi_PSH^Sk next to NAB_h^Sk; dNAB_h^Sk = NAB_h^Sk - pi_PSH^Sk.
    sa = annual[annual.case == "standalone"].set_index(["market", "year", "experiment"])
    hy = annual[annual.case == "hybrid"].set_index(["market", "year", "experiment"])
    pair = pd.DataFrame({"pi_psh": sa.psh_arbitrage_profit}).join(
        hy[["nab", "psh_arbitrage_profit", "curtailment_mwh", "available_vre_mwh", "annualized_capex_vre",
            "fom_vre"]]
        .rename(columns={"nab": "nab_hybrid", "psh_arbitrage_profit": "psh_arbitrage_profit_hybrid"}), how="inner")
    pair["dnab_hybrid"] = pair.nab_hybrid - pair.pi_psh
    pair = pair.reset_index()

    s = pair.drop(columns="year").groupby(["market", "experiment"], sort=False).mean().reset_index()
    s["curtailment_rate_hybrid"] = metrics.ratio(s.curtailment_mwh, s.available_vre_mwh)
    s["bcr_hybrid"] = metrics.bcr(s.dnab_hybrid, s.annualized_capex_vre, s.fom_vre)
    s0 = s[s.experiment == "S0"].set_index("market")
    s["retention_pi_psh"] = metrics.ratio(s.pi_psh, s.market.map(s0.pi_psh))
    s["retention_dnab_hybrid"] = metrics.ratio(s.dnab_hybrid, s.market.map(s0.dnab_hybrid))
    s["retention_nab_hybrid"] = metrics.ratio(s.nab_hybrid, s.market.map(s0.nab_hybrid))
    # Auxiliary: incremental benefit against the perfect-foresight standalone PSH (fixed S0 baseline).
    s["dnab_hybrid_vs_s0_standalone"] = s.nab_hybrid - s.market.map(s0.pi_psh)
    s["retention_dnab_hybrid_vs_s0_standalone"] = metrics.ratio(s.dnab_hybrid_vs_s0_standalone,
                                                                s.market.map(s0.dnab_hybrid))
    v = io.collect("04_vre_only_design", "summary", markets).set_index("market")
    s["nab_vre_only"], s["bcr_vre_only"] = s.market.map(v.nab_vre_only), s.market.map(v.bcr_vre_only)
    s = s.drop(columns=["curtailment_mwh", "available_vre_mwh"])

    key = []
    for e, g in s.groupby("experiment", sort=False):
        row = {"experiment": e, "markets": len(g)}
        for col in ("retention_pi_psh", "retention_dnab_hybrid", "retention_nab_hybrid",
                    "retention_dnab_hybrid_vs_s0_standalone"):
            row[f"{col}_median"], row[f"{col}_min"], row[f"{col}_max"] = g[col].median(), g[col].min(), g[col].max()
            row[f"{col}_market_min"] = g.market[g[col].idxmin()]
        row["markets_dnab_gt_nab_v"] = int((g.dnab_hybrid > g.nab_vre_only).sum())
        row["markets_bcr_h_gt_1"] = int((g.bcr_hybrid > 1).sum())
        row["markets_bcr_h_gt_bcr_v"] = int((g.bcr_hybrid > g.bcr_vre_only).sum())
        row["pi_psh_mean"], row["dnab_hybrid_mean"] = g.pi_psh.mean(), g.dnab_hybrid.mean()
        row["nab_hybrid_mean"] = g.nab_hybrid.mean()
        row["bcr_hybrid_mean"] = g.bcr_hybrid.mean()
        key.append(row)
    key = pd.DataFrame(key)

    fb = annual[annual.experiment == "S3"].groupby(["market", "case"], as_index=False)[
        ["forecast_fallbacks", "forecast_actual_price_fallbacks"]].sum() if "forecast_fallbacks" in annual else pd.DataFrame()
    io.write_xlsx(config.RESULTS_DIR / f"{STEP}.xlsx", {"annual": annual, "market_year": pair, "summary": s,
                                                        "key_numbers": key, "forecast_fallbacks": fb})
    return s, key


def check(summary, tol=0.011):
    """Sanity checks on pi_PSH and NAB_h: S0 highest per market and S2 >= S1 (allowing the MIP gap).

    dNAB_h is not checked: it is a difference of two values that both fall under imperfect
    foresight, so dNAB_h^Sk can exceed dNAB_h^S0 when the standalone PSH loses more than the hybrid.
    """
    rows = []
    for market, g in summary.groupby("market"):
        g = g.set_index("experiment")
        for col in ("pi_psh", "nab_hybrid"):
            if "S0" not in g.index:
                continue
            ref = abs(g.loc["S0", col])
            for e in g.index.drop("S0"):
                if g.loc[e, col] > g.loc["S0", col] + tol * ref:
                    rows.append((market, col, f"{e} > S0", g.loc[e, col], g.loc["S0", col]))
            if {"S1", "S2"} <= set(g.index) and g.loc["S2", col] < g.loc["S1", col] - tol * ref:
                rows.append((market, col, "S2 < S1", g.loc["S2", col], g.loc["S1", col]))
    return pd.DataFrame(rows, columns=["market", "quantity", "violation", "value", "reference"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--markets", nargs="+", default=list(config.MARKETS))
    p.add_argument("--experiments", nargs="+", default=list(EXPERIMENTS), choices=EXPERIMENTS)
    p.add_argument("--processes", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    p.add_argument("--overwrite", action="store_true", help="recompute the selected experiments even if done")
    p.add_argument("--aggregate-only", action="store_true")
    args = p.parse_args()
    if args.markets == ["rep"]:
        args.markets = list(config.REPRESENTATIVE_MARKETS)
    markets = [m for m in config.MARKETS if m in args.markets]
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    if not args.aggregate_only:
        tasks = [(m, e, c) for m in markets for e in args.experiments for c in CASES
                 if args.overwrite or not io.is_done(STEP, f"{e}_{c}", m)]
        log.info("%d tasks to run (%d already done), %d processes", len(tasks),
                 len(markets) * len(args.experiments) * len(CASES) - len(tasks), args.processes)
        t0 = time.perf_counter()
        with mp.Pool(args.processes, initializer=_init_worker) as pool:
            for i, ((m, e, c), dt) in enumerate(pool.imap_unordered(_worker, tasks), 1):
                log.info("[%d/%d] %s %s %s done in %.0f s (elapsed %.0f s)", i, len(tasks), m, e, c, dt,
                         time.perf_counter() - t0)
    done = [m for m in markets if all(io.is_done(STEP, f"{e}_{c}", m) for e in EXPERIMENTS for c in CASES)]
    if not done:
        log.info("no market complete yet; nothing aggregated")
        return
    summary, key = aggregate(done)
    log.info("aggregated %d complete markets\n%s", len(done), key.T.to_string())
    violations = check(summary)
    log.info("sanity check: %d violation(s)\n%s", len(violations), violations.to_string(index=False))


if __name__ == "__main__":
    main()
