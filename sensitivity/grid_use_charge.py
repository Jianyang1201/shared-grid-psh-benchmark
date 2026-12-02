"""SM: grid-use charge on pumping energy for standalone PSH.

Each charge level (config.GRID_USE_CHARGES, EUR/MWh pumped) re-optimises the year-by-year
dispatch; pi_PSH includes the charge cost, BE is computed from the mean annual profit.
Output: results/sensitivity_grid_use_charge.xlsx (sheets annual, summary, by_charge with 10/25/75/90th
percentiles across markets).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd   # noqa: E402

from core import cases, cli, config, data, io, metrics   # noqa: E402

STEP = "sensitivity_grid_use_charge"
COLUMNS = ["market", "grid_use_charge", "year", "pi_psh", "be_psh", "psh_margin", "grid_use_charge_cost",
           "psh_generation_revenue", "psh_pumping_cost", "psh_generation_mwh", "psh_pumping_mwh",
           "psh_generation_price", "psh_pumping_price", "psh_captured_spread", "psh_full_cycles"]


def main():
    args = cli.parse(__doc__)
    step = STEP + args.tag
    markets = data.load(args.years)

    def compute(market):
        annual, gaps = [], {}
        for charge in config.GRID_USE_CHARGES:
            t, d = cases.standalone(markets[market], pump_charge=charge, threads=args.threads)
            t.insert(1, "grid_use_charge", charge)
            annual.append(t[COLUMNS])
            gaps[charge] = (d.mip_gap, d.runtime_s)
        annual = pd.concat(annual, ignore_index=True)
        summary = metrics.summarize(annual, by=["market", "grid_use_charge"])
        summary["be_psh"] = metrics.break_even_meur_per_mw(summary.pi_psh)
        summary["mip_gap_max"] = summary.grid_use_charge.map(lambda c: gaps[c][0])
        summary["runtime_s"] = summary.grid_use_charge.map(lambda c: gaps[c][1])
        return {"annual": annual, "summary": summary}

    cli.run_markets(step, args, compute, done_table="summary")

    summary = io.collect(step, "summary")
    by_charge = summary.groupby("grid_use_charge").agg(
        markets=("market", "size"), pi_psh_mean=("pi_psh", "mean"), pi_psh_median=("pi_psh", "median"),
        be_psh_mean=("be_psh", "mean"), be_psh_median=("be_psh", "median"),
        markets_pi_negative=("pi_psh", lambda s: int((s < 0).sum())),
        psh_pumping_mwh_mean=("psh_pumping_mwh", "mean"), psh_full_cycles_mean=("psh_full_cycles", "mean"),
        **{f"{col}_p{q}": (col, lambda s, q=q: s.quantile(q / 100))   # across markets (Fig. S6 bands)
           for col in ("pi_psh", "be_psh") for q in (10, 25, 75, 90)},
    ).reset_index()
    io.write_xlsx(config.RESULTS_DIR / f"{step}.xlsx", {
        "annual": io.collect(step, "annual"), "summary": summary, "by_charge": by_charge})
    cli.log.info("\n%s", by_charge.to_string(index=False))


if __name__ == "__main__":
    main()
