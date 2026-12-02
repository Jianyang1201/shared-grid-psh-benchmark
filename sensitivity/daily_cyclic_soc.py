"""Daily-cyclic storage (reviewer comment R3-2): perfect foresight with a daily storage cycle (S0-D) vs the annual
cycle of the main results (S0).

S0    annual perfect foresight per year, E[0] = E[8760] = E_max, no daily constraint (run/01, run/03).
S0-D  annual perfect foresight per year with a pure daily cycle: the storage level at every day boundary
      (00:00 of days 1..365 and 24:00 of day 365, i.e. hours 0, 24, ..., 8760) equals one level L, and L is a
      free decision variable of each market-year (0 <= L <= E_max). The year start and end are NOT fixed at
      E_max (decision of 2026-11-25). Everything else is identical to S0 (core.model._solve_blocks: same
      variables, binaries, grid limits, throughput penalty and Gurobi settings).
      Because the year boundary changes from E_max to L, S0-D is not a strict restriction of S0; S0-D can exceed
      S0 in a market-year only through the free year boundary (or the 1 % MIP gap), and such cases are reported.
Cases: standalone PSH (wind = PV = 0) -> pi_PSH; hybrid at C_h* fixed (run/03 summary, as the rolling-horizon
runs) -> NAB_h. Wind-PV only (NAB_v at C_v*, run/04) has no storage and is unchanged.
G = NAB_h(C_h*) - max(pi_PSH, NAB_v(C_v*)), six-year means, for S0 and S0-D.
S1 (rolling_horizon.py: daily cycle with the level FIXED at E_max/2, year start and end at E_max) is read from
results/rolling_horizon.xlsx for comparison of the retention ratios.
Spot check: one market-year re-solved with MIPGap 0 for S0 (fixed capacity) and S0-D.

Resumable per market (results/daily_cyclic_soc/parts/<table>/<market>.parquet). Existing result files are only read.
Usage:  python sensitivity/daily_cyclic_soc.py [--markets ...] [--processes N] [--overwrite]
        [--spot-check MARKET YEAR CASE] [--aggregate-only]
Output: results/daily_cyclic_soc.xlsx (market_year, summary, key_numbers, s0d_above_s0, spot_check).
"""
import argparse
import logging
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gurobipy as gp   # noqa: E402
import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402
from gurobipy import GRB   # noqa: E402

from core import config, data, io, metrics, model   # noqa: E402

STEP = "daily_cyclic_soc"
DAY = 24
CASES = ("standalone", "hybrid")
log = logging.getLogger(STEP)


def solve_daily_cyclic(wind_cf, pv_cf, price, wind_mw, pv_mw, *, duration_h=config.PSH_DURATION_H, params=None,
                       threads=1):
    """One year (1-D arrays of length T, T a multiple of 24) with fixed capacities and a daily storage cycle.

    Same formulation as core.model._solve_blocks (fixed capacity, with_psh=True), except the storage boundary:
    soc[24 k] == L for k = 0..T/24 with L a variable in [0, E_max]. Returns (Dispatch with arrays of shape
    (1, T), L in MWh).
    """
    dt, hours = config.DT_H, len(price)
    if hours % DAY:
        raise ValueError("window length must be a multiple of 24 h")
    e_max = config.PSH_GEN_MW * duration_h
    m = gp.Model()
    for key, value in {**config.GUROBI_PARAMS, **(params or {})}.items():
        m.setParam(key, value)
    m.setParam("Threads", threads)
    available = wind_mw * wind_cf + pv_mw * pv_cf
    used = m.addMVar(hours, ub=available)
    pg = m.addMVar(hours, ub=config.PSH_GEN_MW)
    pp = m.addMVar(hours, ub=config.PSH_PUMP_MW)
    z = m.addMVar(hours, vtype=GRB.BINARY)            # 1 = generating, 0 = pumping
    soc = m.addMVar(hours + 1, ub=e_max)
    level = m.addVar(ub=e_max, name="L")
    m.addConstr(pg <= config.PSH_GEN_MW * z)
    m.addConstr(pp <= config.PSH_PUMP_MW * (1 - z))
    m.addConstr(soc[1:] == soc[:-1] + config.PSH_ETA_RT * dt * pp - dt * pg)
    for k in range(0, hours + 1, DAY):
        m.addConstr(soc[k] == level)
    grid = used + pg - pp
    m.addConstr(grid >= -config.GRID_IMPORT_MW)
    m.addConstr(grid <= config.GRID_EXPORT_MW)
    penalty = (config.THROUGHPUT_PENALTY * dt) * (pg.sum() + pp.sum())
    m.setObjective((dt * price * grid).sum() - penalty, GRB.MAXIMIZE)
    t0 = time.perf_counter()
    m.optimize()
    runtime = time.perf_counter() - t0
    gap = m.MIPGap if m.SolCount else np.inf
    mip_gap_limit = {**config.GUROBI_PARAMS, **(params or {})}["MIPGap"]
    if m.SolCount == 0 or (m.Status != GRB.OPTIMAL and gap > mip_gap_limit):
        raise RuntimeError(f"Gurobi status {m.Status}, solutions {m.SolCount}, gap {gap:.4g}")
    row = lambda a: np.asarray(a)[None, :]   # noqa: E731
    d = model.Dispatch(wind_mw=wind_mw, pv_mw=pv_mw, with_psh=True, duration_h=duration_h,
                       available=row(available), vre_used=row(used.X), pg=row(pg.X), pp=row(pp.X),
                       soc=row(soc.X[:-1]), status="Optimal" if m.Status == GRB.OPTIMAL else "Within gap",
                       mip_gap=gap, runtime_s=runtime, objective=m.ObjVal)
    soc_end, lvl = float(soc.X[-1]), float(level.X)
    m.dispose()
    if abs(soc_end - lvl) > 1e-5:
        raise RuntimeError("daily cycle not closed")
    return d, lvl


def run_market(md, wind_mw, pv_mw, case):
    """Annual table of S0-D for one market and case (one model per year, as S0 with fixed capacity)."""
    e_max = config.PSH_GEN_MW * config.PSH_DURATION_H
    rows = []
    for y, year in enumerate(md.years):
        d, lvl = solve_daily_cyclic(md.wind[y], md.pv[y], md.price[y], wind_mw, pv_mw)
        model.check_dispatch(d, md.price[[y]])
        mid = d.soc[0, ::DAY]
        if np.abs(mid - lvl).max() > 1e-5:
            raise RuntimeError("day-boundary storage level differs from L")
        t = metrics.annual_table(d, md.price[[y]], [year])
        t["level_mwh"], t["level_frac"] = lvl, lvl / e_max
        t["objective"], t["mip_gap"], t["runtime_s"] = d.objective, d.mip_gap, d.runtime_s
        rows.append(t)
    t = pd.concat(rows, ignore_index=True)
    t.insert(0, "market", md.market)
    t.insert(2, "case", case)
    return t


# ---------------------------------------------------------------- workers
_DATA, _DESIGN = {}, None


def _init_worker():
    global _DATA, _DESIGN
    logging.getLogger("gurobipy").setLevel(logging.WARNING)
    _DATA = data.load()
    _DESIGN = io.collect("03_hybrid_design", "summary").set_index("market")[["wind_mw", "pv_mw"]]


def _worker(market):
    t0 = time.perf_counter()
    tables = {}
    for case in CASES:
        w, s = (0.0, 0.0) if case == "standalone" else map(float, _DESIGN.loc[market, ["wind_mw", "pv_mw"]])
        tables[case] = run_market(_DATA[market], w, s, case)
    io.save_part(STEP, market, tables)   # "hybrid" is written last and marks the market as done
    return market, time.perf_counter() - t0


# ---------------------------------------------------------------- aggregation
def aggregate(markets):
    sa = io.collect(STEP, "standalone", markets)
    hy = io.collect(STEP, "hybrid", markets)
    s0_sa = io.collect("01_standalone_psh", "annual", markets)[["market", "year", "pi_psh"]]
    s0_hy = io.collect("03_hybrid_design", "annual", markets)[["market", "year", "nab_hybrid", "wind_mw", "pv_mw"]]
    my = (s0_sa.rename(columns={"pi_psh": "pi_psh_s0"})
          .merge(s0_hy.rename(columns={"nab_hybrid": "nab_hybrid_s0"}), on=["market", "year"])
          .merge(sa[["market", "year", "psh_arbitrage_profit", "level_frac", "mip_gap"]]
                 .rename(columns={"psh_arbitrage_profit": "pi_psh_s0d", "level_frac": "level_frac_standalone",
                                  "mip_gap": "mip_gap_standalone"}), on=["market", "year"])
          .merge(hy[["market", "year", "nab", "level_frac", "mip_gap", "psh_full_cycles"]]
                 .rename(columns={"nab": "nab_hybrid_s0d", "level_frac": "level_frac_hybrid",
                                  "mip_gap": "mip_gap_hybrid", "psh_full_cycles": "psh_full_cycles_hybrid_s0d"}),
                 on=["market", "year"]))
    my = my.merge(sa[["market", "year", "psh_full_cycles"]].rename(columns={"psh_full_cycles":
                                                                           "psh_full_cycles_standalone_s0d"}),
                  on=["market", "year"])
    my["pi_psh_diff"] = my.pi_psh_s0d - my.pi_psh_s0
    my["nab_hybrid_diff"] = my.nab_hybrid_s0d - my.nab_hybrid_s0

    s = my.drop(columns="year").groupby("market", sort=False).mean().reset_index()
    v = io.collect("04_vre_only_design", "summary", markets).set_index("market")
    s["nab_vre_only"] = s.market.map(v.nab_vre_only)
    s["retention_pi_psh"] = metrics.ratio(s.pi_psh_s0d, s.pi_psh_s0)
    s["retention_nab_hybrid"] = metrics.ratio(s.nab_hybrid_s0d, s.nab_hybrid_s0)
    for tag in ("s0", "s0d"):
        best = np.maximum(s[f"pi_psh_{tag}"], s.nab_vre_only)
        s[f"best_alternative_{tag}"] = best
        s[f"best_alternative_case_{tag}"] = np.where(s[f"pi_psh_{tag}"] > s.nab_vre_only, "pi_PSH", "NAB_v")
        s[f"g_{tag}"] = s[f"nab_hybrid_{tag}"] - best
    s["dnab_hybrid_s0"] = s.nab_hybrid_s0 - s.pi_psh_s0
    s["dnab_hybrid_s0d"] = s.nab_hybrid_s0d - s.pi_psh_s0d
    rh = pd.read_excel(config.RESULTS_DIR / "rolling_horizon.xlsx", sheet_name="summary")
    s1 = rh[rh.experiment == "S1"].set_index("market")
    s["retention_pi_psh_s1"] = s.market.map(s1.retention_pi_psh)
    s["retention_nab_hybrid_s1"] = s.market.map(s1.retention_nab_hybrid)
    s["retention_pi_psh_s0d_minus_s1"] = s.retention_pi_psh - s.retention_pi_psh_s1
    s["retention_nab_hybrid_s0d_minus_s1"] = s.retention_nab_hybrid - s.retention_nab_hybrid_s1
    s["g_s1"] = s.market.map(s1.nab_hybrid - np.maximum(s1.pi_psh, s1.nab_vre_only))
    s["level_frac_standalone_min"] = s.market.map(my.groupby("market").level_frac_standalone.min())
    s["level_frac_standalone_max"] = s.market.map(my.groupby("market").level_frac_standalone.max())
    s["level_frac_hybrid_min"] = s.market.map(my.groupby("market").level_frac_hybrid.min())
    s["level_frac_hybrid_max"] = s.market.map(my.groupby("market").level_frac_hybrid.max())

    key = []
    stat_cols = ["pi_psh_s0", "pi_psh_s0d", "retention_pi_psh", "retention_pi_psh_s1", "retention_pi_psh_s0d_minus_s1",
                 "nab_hybrid_s0", "nab_hybrid_s0d", "retention_nab_hybrid", "retention_nab_hybrid_s1",
                 "retention_nab_hybrid_s0d_minus_s1", "g_s0", "g_s0d", "g_s1", "dnab_hybrid_s0", "dnab_hybrid_s0d"]
    for c in stat_cols:
        key.append({"quantity": c, "markets": int(s[c].notna().sum()), "mean": s[c].mean(), "median": s[c].median(),
                    "min": s[c].min(), "market_min": s.market[s[c].idxmin()], "max": s[c].max(),
                    "market_max": s.market[s[c].idxmax()]})
    for c in ("level_frac_standalone", "level_frac_hybrid"):   # over market-years
        key.append({"quantity": f"{c} (market-years)", "markets": my.market.nunique(), "mean": my[c].mean(),
                    "median": my[c].median(), "min": my[c].min(),
                    "market_min": f"{my.market[my[c].idxmin()]} {my.year[my[c].idxmin()]}", "max": my[c].max(),
                    "market_max": f"{my.market[my[c].idxmax()]} {my.year[my[c].idxmax()]}"})
    counts = {"markets G_s0 > 0": int((s.g_s0 > 0).sum()), "markets G_s0d > 0": int((s.g_s0d > 0).sum()),
              "markets G_s1 > 0": int((s.g_s1 > 0).sum()),
              "markets best alternative pi_PSH (S0)": ",".join(s.market[s.best_alternative_case_s0 == "pi_PSH"]),
              "markets best alternative pi_PSH (S0-D)": ",".join(s.market[s.best_alternative_case_s0d == "pi_PSH"]),
              "markets dNAB_h > NAB_v (S0)": int((s.dnab_hybrid_s0 > s.nab_vre_only).sum()),
              "markets dNAB_h > NAB_v (S0-D)": int((s.dnab_hybrid_s0d > s.nab_vre_only).sum()),
              "market-years pi_PSH S0-D > S0": int((my.pi_psh_diff > 0).sum()),
              "market-years NAB_h S0-D > S0": int((my.nab_hybrid_diff > 0).sum()),
              "max mip_gap S0-D": float(max(my.mip_gap_standalone.max(), my.mip_gap_hybrid.max()))}
    key.append({"quantity": "counts", **{k: v for k, v in counts.items()}})
    key = pd.DataFrame(key)
    above = my[(my.pi_psh_diff > 0) | (my.nab_hybrid_diff > 0)]
    return my, s, key, above, counts


def spot_check(market, year, case):
    """Re-solve one market-year at MIPGap 0: S0 (fixed capacity, E[0] = E[T] = E_max) and S0-D; objectives incl.
    the throughput penalty, plus the reported economics."""
    md = data.load()[market].select_years([year])
    if case == "standalone":
        w = s = 0.0
    else:
        d3 = io.collect("03_hybrid_design", "summary", [market]).iloc[0]
        w, s = float(d3.wind_mw), float(d3.pv_mw)
    saved = dict(config.GUROBI_PARAMS)
    config.GUROBI_PARAMS.update(MIPGap=0.0, TimeLimit=3600)
    try:
        d0 = model.solve(md, wind_mw=w, pv_mw=s, threads=1)
        d1, lvl = solve_daily_cyclic(md.wind[0], md.pv[0], md.price[0], w, s, threads=1)
    finally:
        config.GUROBI_PARAMS.clear()
        config.GUROBI_PARAMS.update(saved)
    t0, t1 = metrics.annual_table(d0, md.price, md.years), metrics.annual_table(d1, md.price, md.years)
    col = "psh_arbitrage_profit" if case == "standalone" else "nab"
    return pd.DataFrame([{"market": market, "year": year, "case": case, "objective_s0": d0.objective,
                          "objective_s0d": d1.objective, "objective_s0d_minus_s0": d1.objective - d0.objective,
                          "mip_gap_s0": d0.mip_gap, "mip_gap_s0d": d1.mip_gap, f"{col}_s0": t0[col].iloc[0],
                          f"{col}_s0d": t1[col].iloc[0], "level_frac_s0d": lvl / (config.PSH_GEN_MW * config.PSH_DURATION_H)}])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--markets", nargs="+", default=list(config.MARKETS))
    p.add_argument("--processes", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    p.add_argument("--overwrite", action="store_true")
    p.add_argument("--aggregate-only", action="store_true")
    p.add_argument("--spot-check", nargs=3, action="append", metavar=("MARKET", "YEAR", "CASE"),
                   default=None, help="default: DE 2023 standalone and DE 2023 hybrid")
    args = p.parse_args()
    markets = [m for m in config.MARKETS if m in args.markets]
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("gurobipy").setLevel(logging.WARNING)

    if not args.aggregate_only:
        data.load()   # build the cache once before the workers start
        todo = [m for m in markets if args.overwrite or not io.is_done(STEP, "hybrid", m)]
        log.info("%d markets to run, %d processes", len(todo), args.processes)
        t0 = time.perf_counter()
        with mp.Pool(args.processes, initializer=_init_worker) as pool:
            for i, (m, dt) in enumerate(pool.imap_unordered(_worker, todo), 1):
                log.info("[%d/%d] %s done in %.0f s (elapsed %.0f s)", i, len(todo), m, dt, time.perf_counter() - t0)
    done = [m for m in markets if io.is_done(STEP, "hybrid", m)]
    my, s, key, above, counts = aggregate(done)
    checks = args.spot_check or [("DE", "2023", "standalone"), ("DE", "2023", "hybrid")]
    spot = pd.concat([spot_check(m, int(y), c) for m, y, c in checks], ignore_index=True)
    io.write_xlsx(config.RESULTS_DIR / f"{STEP}.xlsx", {"market_year": my, "summary": s, "key_numbers": key,
                                                        "s0d_above_s0": above, "spot_check": spot})
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 20)
    log.info("%d markets\n%s\n%s\nspot check\n%s", len(done), key.drop(columns=[c for c in key.columns
             if c not in ("quantity", "markets", "mean", "median", "min", "market_min", "max", "market_max")])
             .iloc[:-1].round(4).to_string(index=False), counts, spot.T.to_string())


if __name__ == "__main__":
    main()
