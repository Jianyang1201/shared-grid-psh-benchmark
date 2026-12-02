"""3.2 Hybrid design: wind/PV capacities C_h* maximising the six-year mean NAB behind the existing PSH.

One model per market over all years with shared continuous capacities (0-6 MW). Storage
restarts every year by default; --soc-link continuous reproduces the legacy Joint6Y_ContCap
trajectory and writes to a separate *_continuous result set.
Needs run/01 (pi_PSH,y for dNAB_h). Hourly dispatch is saved for run/05.
BCR_h = (dNAB_h + A + FOM) / (A + FOM) at C_h* (A, FOM: wind/PV annualised capex and fixed O&M).
--export-only recomputes BCR from the saved parts and rewrites the workbook without solving.
Output: results/03_hybrid_design[_continuous].xlsx (sheets annual, summary, overall) and hourly parquet.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from core import cases, cli, config, data, io, metrics   # noqa: E402

STEP = "03_hybrid_design"
COLUMNS = ["market", "year", "wind_mw", "pv_mw", "nab_hybrid", "pi_psh", "dnab_hybrid", "psh_arbitrage_profit",
           "annualized_capex_vre", "initial_capex_vre", "fom_vre", "market_revenue", "available_vre_mwh",
           "curtailment_mwh", "curtailment_rate", "export_mwh", "import_mwh", "gross_export_revenue",
           "export_capture_price", "psh_generation_mwh", "psh_pumping_mwh", "psh_generation_revenue",
           "psh_pumping_cost", "psh_margin", "psh_generation_price", "psh_pumping_price", "psh_captured_spread",
           "psh_full_cycles", "mean_price", "daily_spread_max_min"]


def hourly_frame(md, d):
    """Long hourly table (one row per year-hour) of a hybrid Dispatch."""
    n_years, hours = md.price.shape
    cols = {"year": np.repeat(md.years, hours), "hour": np.tile(np.arange(1, hours + 1), n_years),
            "price": md.price, "wind_cf": md.wind, "pv_cf": md.pv, "available_mw": d.available,
            "vre_used_mw": d.vre_used, "curtailment_mw": d.curtailment, "pg_mw": d.pg, "pp_mw": d.pp,
            "soc_mwh": d.soc, "grid_mw": d.grid}
    return pd.DataFrame({k: np.ravel(v) for k, v in cols.items()})


def main():
    args = cli.parse(__doc__, lambda p: p.add_argument("--soc-link", choices=("per_year", "continuous"),
                                                        default="per_year"))
    step = STEP + ("_continuous" if args.soc_link == "continuous" else "") + args.tag
    markets = None if args.export_only else data.load(args.years)
    pi_psh = io.collect("01_standalone_psh" + args.tag, "annual")

    def compute(market):
        md = markets[market]
        t, d = cases.hybrid(md, soc_link=args.soc_link, threads=args.threads)
        t = cases.add_incremental(t, pi_psh)[COLUMNS]
        io.save_hourly(step, market, hourly_frame(md, d))
        summary = cases.add_bcr(metrics.summarize(t), "dnab_hybrid", "bcr_hybrid")
        summary["wind_at_upper_bound"] = d.wind_mw >= config.CAP_MAX_MW - 1e-6
        summary["pv_at_upper_bound"] = d.pv_mw >= config.CAP_MAX_MW - 1e-6
        summary["soc_link"], summary["status"] = args.soc_link, d.status
        summary["mip_gap"], summary["runtime_s"] = d.mip_gap, d.runtime_s
        cli.log.info("%s: wind %.3f MW, PV %.3f MW, NAB %.1f, dNAB %.1f kEUR/yr, BCR_h (A+FOM basis) %.3f",
                     market, d.wind_mw, d.pv_mw, summary.nab_hybrid[0] / 1e3, summary.dnab_hybrid[0] / 1e3,
                     summary.bcr_hybrid[0])
        return {"annual": t, "summary": summary}

    cli.run_markets(step, args, compute, done_table="summary")

    summary = cases.refresh_bcr(step, "dnab_hybrid", "bcr_hybrid")
    cols = ["wind_mw", "pv_mw", "nab_hybrid", "pi_psh", "dnab_hybrid", "psh_arbitrage_profit",
            "annualized_capex_vre", "initial_capex_vre", "bcr_hybrid", "dnab_hybrid_per_initial_capex"]
    overall = summary[cols].agg(["mean", "median", "min", "max"]).reset_index(names="statistic")
    key = pd.DataFrame({"quantity": [
        "markets", "mean dNAB_h = NAB_h - pi_PSH (EUR/yr)",
        "mean change in PSH arbitrage profit vs standalone (EUR/yr)", "mean BCR_h = (dNAB_h + A + FOM) / (A + FOM)"], "value": [
        len(summary), summary.dnab_hybrid.mean(),
        (summary.psh_arbitrage_profit - summary.pi_psh).mean(), summary.bcr_hybrid.mean()]})
    io.write_xlsx(config.RESULTS_DIR / f"{step}.xlsx", {
        "annual": io.collect(step, "annual"), "summary": summary, "overall": overall, "key_numbers": key})
    cli.log.info("\n%s", key.to_string(index=False))


if __name__ == "__main__":
    main()
