"""3.2 Capacity sweep behind the existing PSH connection (Fig. 5 and its 28-market supplement).

For every wind/PV grid point (config.SWEEP_MW squared) each year is dispatched separately.
pi_PSH,y is the (0, 0) grid point, which is exactly the standalone PSH model of run/01.
bcr_hybrid = (dNAB_h + A + FOM) / (A + FOM) (wind/PV annualised capex A and fixed O&M FOM) is reported at
every grid point for plotting only; designs are chosen by NAB (run/03).
--export-only recomputes BCR from the saved parts and rewrites the workbook without solving.
Output: results/02_hybrid_sweep.xlsx (sheets annual, points).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd   # noqa: E402

from core import cases, cli, config, data, io, metrics   # noqa: E402

STEP = "02_hybrid_sweep"
COLUMNS = ["market", "year", "wind_mw", "pv_mw", "nab_hybrid", "pi_psh", "dnab_hybrid", "psh_arbitrage_profit",
           "annualized_capex_vre", "initial_capex_vre", "fom_vre", "market_revenue", "available_vre_mwh",
           "curtailment_mwh", "curtailment_rate", "export_mwh", "gross_export_revenue", "export_capture_price",
           "psh_generation_mwh", "psh_pumping_mwh", "psh_generation_revenue", "psh_pumping_cost", "psh_margin",
           "psh_generation_price", "psh_pumping_price", "psh_captured_spread", "psh_full_cycles"]


def main():
    args = cli.parse(__doc__)
    step = STEP + args.tag
    markets = None if args.export_only else data.load(args.years)

    def compute(market):
        md = markets[market]
        rows, gaps = [], []
        for w in config.SWEEP_MW:
            for s in config.SWEEP_MW:
                t, d = cases.hybrid(md, w, s, threads=args.threads)
                rows.append(t)
                gaps.append({"wind_mw": w, "pv_mw": s, "mip_gap_max": d.mip_gap, "runtime_s": d.runtime_s})
        annual = pd.concat(rows, ignore_index=True)
        base = annual[(annual.wind_mw == 0) & (annual.pv_mw == 0)].rename(columns={"psh_arbitrage_profit": "pi_psh"})
        annual = cases.add_incremental(annual, base)[COLUMNS]
        points = metrics.summarize(annual, by=["market", "wind_mw", "pv_mw"])
        points = cases.add_bcr(points, "dnab_hybrid", "bcr_hybrid").merge(pd.DataFrame(gaps), on=["wind_mw", "pv_mw"])
        return {"annual": annual, "summary": points}

    cli.run_markets(step, args, compute, done_table="summary")
    io.write_xlsx(config.RESULTS_DIR / f"{step}.xlsx",
                  {"annual": io.collect(step, "annual"), "points": cases.refresh_bcr(step, "dnab_hybrid", "bcr_hybrid")})


if __name__ == "__main__":
    main()
