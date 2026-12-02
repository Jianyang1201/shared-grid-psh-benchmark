"""Diagnostics for the Fig. 7 exceptions: markets where wind-PV behind the existing PSH does not beat wind-PV
alone on the same 1 MW connection (BCR_h < BCR_v or dNAB_h < NAB_v; the current list is in key_numbers).
BCR = (benefit + A + FOM) / (A + FOM) throughout (metrics.bcr; A, FOM: wind/PV annualised capex and fixed O&M).
Existing result files are only read; everything is written to new files.
Post-processing only (no optimisation): --steps 1 recomputes steps 1 and 2 tables from the saved parts and keeps
the saved hourly_check sheet.

Step 1  decomposition from existing results (no new runs); six-year means per market:
          pi_PSH^hyb            PSH arbitrage profit inside the hybrid at C_h* (run/03; pumping valued at the
                                hour's price, PSH fixed O&M included, as pi_PSH)
          PSH arbitrage loss    pi_PSH - pi_PSH^hyb
          wind-PV net benefit   dNAB_h - (pi_PSH^hyb - pi_PSH) = NAB_h - pi_PSH^hyb  (column vre_value_in_hybrid;
          in the hybrid (W)     net of wind-PV annualized capex and fixed O&M, comparable with NAB_v)
          cannibalization ratio PSH arbitrage loss / W
          BCR_h without loss    (W + A_h + F_h) / (A_h + F_h),  A_h = A(C_h*), F_h = FOM(C_h*)
          curtailment rate of wind-PV only at C_v* (run/04) and at C_h* (run/05 same-capacity reference)
          capacity ratio        (wind + PV of C_h*) / (wind + PV of C_v*)
        Note: inside the hybrid the split of NAB_h between PSH and wind-PV is not unique (several equally
        optimal dispatches; <= 0.65 kEUR/yr in the checks made); negligible against the losses found here.
        Robustness of the split (from run/03 hourly results, no new runs): pi_PSH^hyb charges all pumping at
        the hour's price, also wind-PV energy that the same-capacity wind-PV-only system would have curtailed
        (attribution as run/05 / Fig. 8c). curtailed_pumping_charge = that charge; the *_net columns value
        this energy at zero instead (loss and W both lower by the same amount).
Step 2  hybrid with PSH at the wind-PV-only design C_v* (fixed capacity, per-year storage as run/03):
          dNAB_h(C_v*) = NAB_h(C_v*) - pi_PSH,  BCR_h(C_v*) = (dNAB_h(C_v*) + A_v + F_v) / (A_v + F_v)
          interaction effect    dNAB_h(C_v*) - NAB_v(C_v*)        (same capacity, with vs without PSH)
          design effect         dNAB_h(C_h*) - dNAB_h(C_v*)       (C_h* vs C_v*, both with PSH)
          and the same split for BCR_h - BCR_v. Parallel over markets, resumable:
          results/diagnostics_bcr_exceptions/parts/hybrid_at_cv/<market>.parquet
Step 3  hourly check (default SE, FI and DE for contrast); within-year top 10 % price hours (876 h per year):
          PSH generation in those hours, standalone vs hybrid at C_h*; share of those hours in which the 1 MW
          export limit binds in the hybrid, and in which wind-PV alone fills it; energy curtailed by the
          wind-PV-only system at C_h* (export min(available, 1 MW) when price >= 0).
          Hybrid: run/03 hourly results. Standalone: run/01 saves no hourly dispatch, so it is re-solved for
          these markets (fixed problem) and checked against the saved pi_PSH; the dispatch is kept in
          results/diagnostics_bcr_exceptions/hourly/<market>.parquet.
Output: results/diagnostics_bcr_exceptions.xlsx (decomposition, exceptions_vs_others, same_capacity,
        hourly_check, key_numbers). Figure: plotting/figS_bcr_exceptions.py.
Usage:  python sensitivity/diagnostics/bcr_exceptions.py [--steps 1 2 3] [--processes N] [--overwrite]
                                                         [--hourly-markets SE FI DE]
"""
import argparse
import logging
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from core import cases, config, data, io, metrics   # noqa: E402

STEP = "diagnostics_bcr_exceptions"
TOP_SHARE = 0.10            # top 10 % price hours within each year
LIMIT_TOL = 1e-4            # MW; "export limit binds" = grid >= 1 MW - tol
log = logging.getLogger("bcr_exceptions")


def workbook(step, sheet="summary"):
    return pd.read_excel(config.RESULTS_DIR / f"{step}.xlsx", sheet_name=sheet).set_index("market")


# ---------------------------------------------------------------- step 1
def curtailed_pumping_charge(market):
    """Mean annual sum of price x pumping attributed to otherwise-curtailed wind-PV (hybrid at C_h*, EUR/yr)."""
    hy = io.read_hourly("03_hybrid_design", market)
    price, pp, grid, avail = (hy[c].to_numpy() for c in ("price", "pp_mw", "grid_mw", "available_mw"))
    ref_curtailed = avail - np.where(price >= 0, np.minimum(avail, config.GRID_EXPORT_MW), 0.0)
    from_grid = np.minimum(np.maximum(-grid, 0.0), pp)
    curtailed = np.minimum(pp - from_grid, ref_curtailed)
    return float((price * curtailed).sum() * config.DT_H / hy.year.nunique())


def decomposition():
    sa = workbook("01_standalone_psh")
    h = workbook("03_hybrid_design")
    v = workbook("04_vre_only_design")
    ref = workbook("05_mechanism")
    t = pd.DataFrame(index=pd.Index(list(config.MARKETS), name="market"))
    t["wind_h"], t["pv_h"] = h.wind_mw, h.pv_mw
    t["wind_v"], t["pv_v"] = v.wind_mw, v.pv_mw
    t["capacity_h"], t["capacity_v"] = t.wind_h + t.pv_h, t.wind_v + t.pv_v
    t["capacity_ratio"] = t.capacity_h / t.capacity_v
    t["pi_psh"] = sa.pi_psh
    t["pi_psh_hybrid"] = h.psh_arbitrage_profit
    t["psh_arbitrage_loss"] = t.pi_psh - t.pi_psh_hybrid
    t["psh_loss_share_of_pi_psh"] = t.psh_arbitrage_loss / t.pi_psh
    t["nab_h"] = h.nab_hybrid
    t["dnab_h"] = h.dnab_hybrid
    t["vre_value_in_hybrid"] = t.dnab_h - (t.pi_psh_hybrid - t.pi_psh)
    t["cannibalization_ratio"] = t.psh_arbitrage_loss / t.vre_value_in_hybrid
    t["a_h"], t["a_v"] = h.annualized_capex_vre, v.annualized_capex_vre
    t["fom_h"], t["fom_v"] = h.fom_vre, v.fom_vre
    t["bcr_h"] = metrics.bcr(t.dnab_h, t.a_h, t.fom_h)
    t["bcr_h_without_psh_loss"] = metrics.bcr(t.vre_value_in_hybrid, t.a_h, t.fom_h)
    t["nab_v"] = v.nab_vre_only
    t["bcr_v"] = metrics.bcr(t.nab_v, t.a_v, t.fom_v)
    t["dnab_h_minus_nab_v"] = t.dnab_h - t.nab_v
    t["bcr_h_minus_bcr_v"] = t.bcr_h - t.bcr_v
    t["curtailment_rate_vre_only_at_cv"] = v.curtailment_rate
    t["curtailment_rate_vre_only_at_ch"] = ref.curtailment_rate_ref
    t["curtailment_rate_hybrid"] = h.curtailment_rate
    t["pumping_share_otherwise_curtailed"] = ref.share_otherwise_curtailed
    t["pumping_share_grid"] = ref.share_grid
    t["curtailed_pumping_charge"] = [curtailed_pumping_charge(m) for m in t.index]
    t["psh_arbitrage_loss_net"] = t.psh_arbitrage_loss - t.curtailed_pumping_charge
    t["vre_value_in_hybrid_net"] = t.vre_value_in_hybrid - t.curtailed_pumping_charge
    t["cannibalization_ratio_net"] = t.psh_arbitrage_loss_net / t.vre_value_in_hybrid_net
    t["exception"] = (t.bcr_h_minus_bcr_v < 0) | (t.dnab_h_minus_nab_v < 0)
    return t.reset_index()


def exceptions_vs_others(t):
    cols = ["capacity_ratio", "pi_psh", "pi_psh_hybrid", "psh_arbitrage_loss", "psh_loss_share_of_pi_psh",
            "vre_value_in_hybrid", "dnab_h", "nab_v", "dnab_h_minus_nab_v", "cannibalization_ratio", "bcr_h",
            "bcr_h_without_psh_loss", "bcr_v", "bcr_h_minus_bcr_v", "curtailment_rate_vre_only_at_cv",
            "curtailment_rate_vre_only_at_ch", "pumping_share_otherwise_curtailed", "curtailed_pumping_charge",
            "psh_arbitrage_loss_net", "cannibalization_ratio_net"]
    ex = t[t.exception].set_index("market")[cols]
    others = t[~t.exception][cols]
    rows = [ex, pd.DataFrame([others.median()], index=[f"median of other {len(others)}"]),
            pd.DataFrame([ex.median()], index=[f"median of the {len(ex)} exceptions"])]
    return pd.concat(rows).rename_axis("market").reset_index()


# ---------------------------------------------------------------- step 2
_DATA = {}


def _init_worker():
    global _DATA
    logging.getLogger("gurobipy").setLevel(logging.WARNING)
    _DATA = data.load()


def _hybrid_at_cv(task):
    market, wind, pv = task
    t0 = time.perf_counter()
    annual, d = cases.hybrid(_DATA[market], wind, pv, threads=1)
    annual["mip_gap"] = d.mip_gap
    io.save_part(STEP, market, {"hybrid_at_cv": annual})
    return market, time.perf_counter() - t0


def run_same_capacity(markets, processes, overwrite):
    v = workbook("04_vre_only_design")
    tasks = [(m, float(v.loc[m, "wind_mw"]), float(v.loc[m, "pv_mw"])) for m in markets
             if overwrite or not io.is_done(STEP, "hybrid_at_cv", m)]
    log.info("step 2: %d hybrid runs at C_v* (%d already done), %d processes", len(tasks),
             len(markets) - len(tasks), processes)
    if not tasks:
        return
    t0 = time.perf_counter()
    with mp.Pool(min(processes, len(tasks)), initializer=_init_worker) as pool:
        for i, (m, dt) in enumerate(pool.imap_unordered(_hybrid_at_cv, tasks), 1):
            log.info("[%d/%d] %s done in %.0f s (elapsed %.0f s)", i, len(tasks), m, dt, time.perf_counter() - t0)


def same_capacity(t):
    annual = io.collect(STEP, "hybrid_at_cv")
    if annual.empty:
        return pd.DataFrame()
    pi = io.collect("01_standalone_psh", "annual")[["market", "year", "pi_psh"]]
    annual = annual.merge(pi, on=["market", "year"], how="left", validate="1:1")
    annual["dnab_h_at_cv"] = annual.nab_hybrid - annual.pi_psh
    mip = annual.groupby("market").mip_gap.max()
    s = metrics.summarize(annual.drop(columns="mip_gap")).set_index("market")
    d = t.set_index("market")
    out = pd.DataFrame(index=s.index)
    out["wind_v"], out["pv_v"] = s.wind_mw, s.pv_mw
    out["nab_h_at_cv"] = s.nab_hybrid
    out["pi_psh"] = s.pi_psh
    out["dnab_h_at_cv"] = s.dnab_h_at_cv
    out["pi_psh_hybrid_at_cv"] = s.psh_arbitrage_profit
    out["psh_arbitrage_loss_at_cv"] = out.pi_psh - out.pi_psh_hybrid_at_cv
    out["a_v"], out["fom_v"] = s.annualized_capex_vre, s.fom_vre
    out["bcr_h_at_cv"] = metrics.bcr(out.dnab_h_at_cv, out.a_v, out.fom_v)
    out["nab_v"], out["bcr_v"] = d.nab_v, d.bcr_v
    out["dnab_h"], out["bcr_h"] = d.dnab_h, d.bcr_h
    out["interaction_effect"] = out.dnab_h_at_cv - out.nab_v
    out["design_effect"] = out.dnab_h - out.dnab_h_at_cv
    out["total_dnab_h_minus_nab_v"] = out.dnab_h - out.nab_v
    out["interaction_effect_bcr"] = out.bcr_h_at_cv - out.bcr_v
    out["design_effect_bcr"] = out.bcr_h - out.bcr_h_at_cv
    out["total_bcr_h_minus_bcr_v"] = out.bcr_h - out.bcr_v
    out["dnab_h_at_cv_below_nab_v"] = out.interaction_effect < 0
    out["curtailment_rate_hybrid_at_cv"] = s.curtailment_rate
    out["mip_gap_max"] = mip
    out["exception"] = d.exception
    return out.reindex([m for m in config.MARKETS if m in out.index]).rename_axis("market").reset_index()


# ---------------------------------------------------------------- step 3
def standalone_hourly(market):
    if io.hourly_path(STEP, market).exists():
        return io.read_hourly(STEP, market), np.nan
    md = data.load()[market]
    annual, d = cases.standalone(md, threads=1)
    saved = io.collect("01_standalone_psh", "annual", [market]).set_index("year").pi_psh
    check = float((annual.set_index("year").pi_psh - saved).abs().max())
    n_years, hours = md.price.shape
    df = pd.DataFrame({"year": np.repeat(md.years, hours), "hour": np.tile(np.arange(1, hours + 1), n_years),
                       "price": md.price.ravel(), "pg_mw": d.pg.ravel(), "pp_mw": d.pp.ravel(),
                       "grid_mw": d.grid.ravel()})
    io.save_hourly(STEP, market, df)
    log.info("step 3: %s standalone re-solved; max |pi_PSH - saved| = %.3f EUR/yr", market, check)
    return df, check


def top_hours(price, years):
    """Boolean mask of the within-year top TOP_SHARE price hours (exactly 10 % of each year's hours)."""
    mask = np.zeros(price.size, dtype=bool)
    for y in np.unique(years):
        idx = np.flatnonzero(years == y)
        k = int(round(TOP_SHARE * idx.size))
        mask[idx[np.argsort(-price[idx], kind="stable")[:k]]] = True
    return mask


def hourly_check(market):
    hy = io.read_hourly("03_hybrid_design", market)
    sa, check = standalone_hourly(market)
    if not (np.array_equal(hy.price.to_numpy(), sa.price.to_numpy()) and np.array_equal(hy.year, sa.year)):
        raise RuntimeError(f"{market}: hourly price series of run/03 and the standalone re-solve differ")
    price, years = hy.price.to_numpy(), hy.year.to_numpy()
    n_years = len(np.unique(years))
    top = top_hours(price, years)
    per_year = lambda a: float(a.sum()) / n_years   # noqa: E731  MWh/yr (1 h steps)
    pg_sa, pg_hy = sa.pg_mw.to_numpy(), hy.pg_mw.to_numpy()
    grid, used, avail = hy.grid_mw.to_numpy(), hy.vre_used_mw.to_numpy(), hy.available_mw.to_numpy()
    binds = grid >= config.GRID_EXPORT_MW - LIMIT_TOL
    vre_fills = used >= config.GRID_EXPORT_MW - LIMIT_TOL
    ref_export = np.where(price >= 0, np.minimum(avail, config.GRID_EXPORT_MW), 0.0)
    ref_curtailed = avail - ref_export
    displaced = np.maximum(pg_sa - pg_hy, 0.0)
    return {
        "market": market, "top_hours_per_year": int(top.sum() / n_years),
        "mean_price": price.mean(), "mean_price_top_hours": price[top].mean(),
        "standalone_gen_top_mwh_yr": per_year(pg_sa[top]), "standalone_gen_total_mwh_yr": per_year(pg_sa),
        "hybrid_gen_top_mwh_yr": per_year(pg_hy[top]), "hybrid_gen_total_mwh_yr": per_year(pg_hy),
        "hybrid_over_standalone_gen_top": per_year(pg_hy[top]) / per_year(pg_sa[top]),
        "standalone_gen_revenue_top_keur_yr": per_year(price[top] * pg_sa[top]) / 1e3,
        "hybrid_gen_revenue_top_keur_yr": per_year(price[top] * pg_hy[top]) / 1e3,
        "share_top_hours_standalone_generates": float((pg_sa[top] > 1e-3).mean()),
        "share_top_hours_hybrid_generates": float((pg_hy[top] > 1e-3).mean()),
        "share_top_hours_export_limit_binds": float(binds[top].mean()),
        "share_top_hours_vre_alone_fills_limit": float(vre_fills[top].mean()),
        "mean_vre_available_top_mw": avail[top].mean(), "mean_vre_used_top_mw": used[top].mean(),
        "standalone_gen_displaced_top_binding_mwh_yr": per_year(displaced[top & binds]),
        "standalone_gen_displaced_top_mwh_yr": per_year(displaced[top]),
        "vre_only_at_ch_curtailed_mwh_yr": per_year(ref_curtailed),
        "vre_only_at_ch_curtailment_rate": ref_curtailed.sum() / avail.sum(),
        "hybrid_curtailed_mwh_yr": per_year(hy.curtailment_mw.to_numpy()),
        "available_vre_mwh_yr": per_year(avail),
        "standalone_resolve_max_abs_diff_eur_yr": check,
    }


# ---------------------------------------------------------------- main
def key_numbers(t, sc):
    ex = t[t.exception]
    rows = [("exception markets", " ".join(ex.market)),
            ("markets with BCR_h < BCR_v", " ".join(t.market[t.bcr_h_minus_bcr_v < 0])),
            ("markets with dNAB_h < NAB_v", " ".join(t.market[t.dnab_h_minus_nab_v < 0]))]
    if not sc.empty:
        rows += [("markets with dNAB_h(C_v*) < NAB_v(C_v*)", " ".join(sc.market[sc.dnab_h_at_cv_below_nab_v])),
                 ("markets with BCR_h(C_v*) < BCR_v", " ".join(sc.market[sc.interaction_effect_bcr < 0])),
                 ("markets with design effect on BCR < 0", " ".join(sc.market[sc.design_effect_bcr < 0])),
                 ("markets with design effect on dNAB_h < 0", " ".join(sc.market[sc.design_effect < 0]))]
    return pd.DataFrame(rows, columns=["quantity", "value"])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--steps", nargs="+", type=int, default=[1, 2, 3], choices=[1, 2, 3])
    p.add_argument("--processes", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    p.add_argument("--overwrite", action="store_true", help="recompute step 2 runs and step 3 re-solves")
    p.add_argument("--hourly-markets", nargs="+", default=["SE", "FI", "DE"])
    args = p.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")

    t = decomposition()
    if 2 in args.steps:
        run_same_capacity(list(config.MARKETS), args.processes, args.overwrite)
    sc = same_capacity(t)
    hourly = pd.DataFrame()
    if 3 in args.steps:
        if args.overwrite:
            for m in args.hourly_markets:
                io.hourly_path(STEP, m).unlink(missing_ok=True)
        hourly = pd.DataFrame([hourly_check(m) for m in args.hourly_markets])
    elif (config.RESULTS_DIR / f"{STEP}.xlsx").exists():
        old = pd.ExcelFile(config.RESULTS_DIR / f"{STEP}.xlsx")
        if "hourly_check" in old.sheet_names:
            hourly = pd.read_excel(old, "hourly_check")
    sheets = {"decomposition": t, "exceptions_vs_others": exceptions_vs_others(t)}
    if not sc.empty:
        sheets["same_capacity"] = sc
    if not hourly.empty:
        sheets["hourly_check"] = hourly
    sheets["key_numbers"] = key_numbers(t, sc)
    io.write_xlsx(config.RESULTS_DIR / f"{STEP}.xlsx", sheets)
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 60)
    log.info("written %s\n%s", f"results/{STEP}.xlsx", sheets["key_numbers"].to_string(index=False))


if __name__ == "__main__":
    main()
