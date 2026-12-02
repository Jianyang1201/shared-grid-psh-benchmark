"""3.1 Standalone PSH arbitrage: annual net profit pi_PSH, break-even investment BE and price spreads.

Each year is dispatched separately (storage full at the start and end of every year).
Output: results/01_standalone_psh.xlsx (sheets annual, summary, overall).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import cases, cli, config, data, io, metrics   # noqa: E402

STEP = "01_standalone_psh"
COLUMNS = ["market", "year", "pi_psh", "be_psh", "psh_margin", "psh_generation_revenue", "psh_pumping_cost",
           "psh_generation_mwh", "psh_pumping_mwh", "psh_generation_price", "psh_pumping_price",
           "psh_captured_spread", "psh_full_cycles", "mean_price", "daily_spread_max_min", "daily_spread_top4_bottom4"]


def main():
    args = cli.parse(__doc__)
    step = STEP + args.tag
    markets = data.load(args.years)

    def compute(market):
        md = markets[market]
        t, d = cases.standalone(md, threads=args.threads)
        t["daily_spread_top4_bottom4"] = [metrics.daily_spread(p, "top4_bottom4") for p in md.price]
        t = t[COLUMNS]
        summary = metrics.summarize(t)
        summary["be_psh"] = metrics.break_even_meur_per_mw(summary.pi_psh)   # from mean annual profit
        summary["mip_gap_max"], summary["runtime_s"] = d.mip_gap, d.runtime_s
        return {"annual": t, "summary": summary}

    cli.run_markets(step, args, compute, done_table="summary")

    summary = io.collect(step, "summary")
    overall = summary[["pi_psh", "be_psh", "psh_captured_spread", "daily_spread_max_min"]].agg(
        ["mean", "median", "min", "max"]).reset_index(names="statistic")
    io.write_xlsx(config.RESULTS_DIR / f"{step}.xlsx", {
        "annual": io.collect(step, "annual"), "summary": summary, "overall": overall})
    cli.log.info("%d markets: mean pi_PSH %.1f kEUR/yr, BE %.2f MEUR/MW",
                 len(summary), summary.pi_psh.mean() / 1e3, summary.be_psh.mean())


if __name__ == "__main__":
    main()
