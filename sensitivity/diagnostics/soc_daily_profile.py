"""Diagnostic for the robustness check of the storage cycle (annual vs daily storage cycle): how much the S0 dispatch moves water
across days.

S0 = annual perfect foresight with per-year storage, E[0] = E[8760] = E_max and no daily constraint
(core.model.solve, soc_link="per_year").
  Hybrid at C_h*: SOC read from the saved run/03 hourly dispatch (results/03_hybrid_design/hourly).
  Standalone PSH: run/01 saves no hourly dispatch, so it is re-solved with the same call as run/01
  (cases.standalone) and checked against the saved pi_PSH; the hourly SOC is kept in
  results/soc_daily_profile/hourly/<market>.parquet (new files; nothing existing is overwritten).
Per market (all six years pooled), SOC in units of E_max:
  midnight SOC   E_{d,0}/E_max at 00:00 of days 2..365 (day 1 is fixed at E_max): median, P10, P90,
                 share of midnights >= 0.99 and <= 0.01
  daily change   |E_{d+1,0} - E_{d,0}| / E_max for all 365 days (E_{366,0} = E[8760] = E_max): mean, median,
                 share of days with change > 0.05 and > 0.25
Output: results/soc_daily_profile.xlsx (per_market, across_markets).
Usage:  python sensitivity/diagnostics/soc_daily_profile.py [--processes N] [--overwrite]
"""
import argparse
import multiprocessing as mp
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from core import cases, config, data, io   # noqa: E402

STEP = "soc_daily_profile"
DAY = 24


def midnight_soc(soc_start_of_hour, e_max):
    """(n_years, 8760) SOC at the start of each hour -> (n_years, 366) SOC at every midnight incl. year end."""
    n_years, hours = soc_start_of_hour.shape
    mid = soc_start_of_hour[:, ::DAY]
    return np.hstack([mid, np.full((n_years, 1), e_max)]) if mid.shape[1] == hours // DAY else mid


def profile(mid, e_max):
    """Statistics of one market's midnight SOC array (n_years, 366) in MWh."""
    x = mid / e_max
    interior = x[:, 1:-1].ravel()                 # days 2..365, the free midnights
    change = np.abs(np.diff(x, axis=1)).ravel()   # 365 daily net changes per year
    return {"midnight_soc_median": np.median(interior), "midnight_soc_p10": np.percentile(interior, 10),
            "midnight_soc_p90": np.percentile(interior, 90), "midnight_share_full": np.mean(interior >= 0.99),
            "midnight_share_empty": np.mean(interior <= 0.01), "daily_change_mean": change.mean(),
            "daily_change_median": np.median(change), "daily_change_share_gt_0.05": np.mean(change > 0.05),
            "daily_change_share_gt_0.25": np.mean(change > 0.25)}


def standalone_soc(market, overwrite=False):
    path = io.hourly_path(STEP, market)
    if path.exists() and not overwrite:
        h = pd.read_parquet(path)
    else:
        md = data.load()[market]
        t, d = cases.standalone(md, threads=1)
        saved = io.collect("01_standalone_psh", "annual", [market]).set_index("year").pi_psh
        dev = np.abs(t.set_index("year").pi_psh - saved).max()
        n_years, hours = md.price.shape
        h = pd.DataFrame({"year": np.repeat(md.years, hours), "hour": np.tile(np.arange(1, hours + 1), n_years),
                          "price": md.price.ravel(), "pg_mw": d.pg.ravel(), "pp_mw": d.pp.ravel(),
                          "soc_mwh": d.soc.ravel()})
        h["pi_psh_recomputed"] = np.repeat(t.pi_psh.to_numpy(), hours)
        h["pi_psh_saved"] = np.repeat(saved.reindex(md.years).to_numpy(), hours)
        io.save_hourly(STEP, market, h)
        print(f"{market}: standalone re-solved, max |pi_PSH - run/01| = {dev:.2f} EUR/yr", flush=True)
    return h


def task(args):
    market, overwrite = args
    e_max = config.PSH_GEN_MW * config.PSH_DURATION_H
    rows = []
    sa = standalone_soc(market, overwrite)
    hy = io.read_hourly("03_hybrid_design", market)
    for case, h in (("standalone", sa), ("hybrid", hy)):
        soc = h.pivot(index="year", columns="hour", values="soc_mwh").to_numpy()
        row = {"market": market, "case": case, **profile(midnight_soc(soc, e_max), e_max)}
        if case == "standalone":
            pr = h.groupby("year")[["pi_psh_recomputed", "pi_psh_saved"]].first()
            row["pi_psh_recomputed_mean"], row["pi_psh_saved_mean"] = pr.mean()
        rows.append(row)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--processes", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    p.add_argument("--overwrite", action="store_true", help="re-solve the standalone PSH even if saved")
    args = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    data.load()   # build the cache once before the workers start
    with mp.Pool(args.processes) as pool:
        rows = [r for rs in pool.map(task, [(m, args.overwrite) for m in config.MARKETS]) for r in rs]
    per = pd.DataFrame(rows)
    stats = [c for c in per.columns if c.startswith(("midnight", "daily"))]
    across = []
    for case, g in per.groupby("case", sort=False):
        for c in stats:
            across.append({"case": case, "quantity": c, "median": g[c].median(), "mean": g[c].mean(),
                           "min": g[c].min(), "market_min": g.market[g[c].idxmin()],
                           "max": g[c].max(), "market_max": g.market[g[c].idxmax()]})
    across = pd.DataFrame(across)
    io.write_xlsx(config.RESULTS_DIR / f"{STEP}.xlsx", {"per_market": per, "across_markets": across})
    pd.set_option("display.width", 200)
    print(across.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
