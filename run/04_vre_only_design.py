"""3.3 Same 1 MW connection without PSH: independently optimised wind/PV design C_v* and comparison.

The design maximises the six-year mean NAB_v (an LP); hourly operation then follows the rule
export = min(available, 1 MW) when price >= 0, else zero. The optimisation is independent of
run/03; the comparison sheet pairs each market with the run/03 hybrid design when available:
absolute benefit dNAB_h vs NAB_v and benefit-cost ratio BCR_h vs BCR_v, each at its own design, with
BCR = (benefit + A + FOM) / (A + FOM) (A, FOM: wind/PV annualised capex and fixed O&M; benefit dNAB_h or NAB_v).
G = NAB_h(C_h*) - max(pi_PSH, NAB_v(C_v*)): gain of the hybrid over the best alternative use of the same
connection (existing PSH alone, or wind-PV alone without the PSH); all three are 2019-2024 means per market
before the max. NAB_h nets PSH fixed O&M, pi_PSH too; NAB_v has no PSH O&M (intended).
--export-only recomputes BCR from the saved parts and rewrites the workbook without solving.
Output: results/04_vre_only_design.xlsx (sheets annual, summary, comparison, key_numbers).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd   # noqa: E402

from core import cases, cli, config, data, io, metrics   # noqa: E402

STEP = "04_vre_only_design"
COLUMNS = ["market", "year", "wind_mw", "pv_mw", "nab_vre_only", "annualized_capex_vre", "initial_capex_vre",
           "fom_vre", "market_revenue", "available_vre_mwh", "curtailment_mwh", "curtailment_rate", "export_mwh",
           "gross_export_revenue", "export_capture_price", "mean_price"]
PAIRED = ["wind_mw", "pv_mw", "annualized_capex_vre", "initial_capex_vre"]


def compare(hybrid, vre):
    """Market-by-market comparison of the two independently optimised designs."""
    h = hybrid[["market", "nab_hybrid", "pi_psh", "dnab_hybrid", "bcr_hybrid", "dnab_hybrid_per_initial_capex",
                *PAIRED]]
    v = vre[["market", "nab_vre_only", "bcr_vre_only", "nab_vre_only_per_initial_capex", *PAIRED]]
    c = h.merge(v, on="market", suffixes=("_hybrid", "_vre_only"), validate="1:1")
    c["benefit_difference"] = c.dnab_hybrid - c.nab_vre_only
    c["bcr_difference"] = c.bcr_hybrid - c.bcr_vre_only
    c["best_alternative"] = c[["pi_psh", "nab_vre_only"]].max(axis=1)
    c["best_alternative_case"] = c.pi_psh.ge(c.nab_vre_only).map({True: "pi_PSH", False: "NAB_v"})
    c["gain_vs_best_alternative"] = c.nab_hybrid - c.best_alternative      # G
    g = c.gain_vs_best_alternative
    key = pd.DataFrame({"quantity": [
        "markets compared", "mean dNAB_h (EUR/yr)", "mean NAB_v (EUR/yr)", "markets dNAB_h > NAB_v",
        "mean BCR_h = (dNAB_h + A + FOM) / (A + FOM)", "mean BCR_v = (NAB_v + A + FOM) / (A + FOM)",
        "markets BCR_h > BCR_v", "min BCR_h", "max BCR_h", "markets BCR_h > 1", "min BCR_v", "max BCR_v",
        "markets BCR_v > 1",
        "mean G = NAB_h - max(pi_PSH, NAB_v) (EUR/yr)", "min G (EUR/yr)", "max G (EUR/yr)", "markets G > 0",
        "markets max = pi_PSH", "markets max = NAB_v"], "value": [
        len(c), c.dnab_hybrid.mean(), c.nab_vre_only.mean(), int((c.benefit_difference > 0).sum()),
        c.bcr_hybrid.mean(), c.bcr_vre_only.mean(), int((c.bcr_difference > 0).sum()),
        c.bcr_hybrid.min(), c.bcr_hybrid.max(), int((c.bcr_hybrid > 1).sum()),
        c.bcr_vre_only.min(), c.bcr_vre_only.max(), int((c.bcr_vre_only > 1).sum()),
        g.mean(), g.min(), g.max(), int((g > 0).sum()),
        int((c.best_alternative_case == "pi_PSH").sum()), int((c.best_alternative_case == "NAB_v").sum())]})
    return c, key


def main():
    args = cli.parse(__doc__, lambda p: p.add_argument("--design-step", default="03_hybrid_design",
                                                        help="run/03 result set to compare with"))
    step = STEP + args.tag
    markets = None if args.export_only else data.load(args.years)

    def compute(market):
        t, d = cases.vre_only(markets[market], threads=args.threads)
        t = t[COLUMNS]
        summary = cases.add_bcr(metrics.summarize(t), "nab_vre_only", "bcr_vre_only")
        summary["status"], summary["runtime_s"] = d.status, d.runtime_s
        return {"annual": t, "summary": summary}

    cli.run_markets(step, args, compute, done_table="summary")

    summary = cases.refresh_bcr(step, "nab_vre_only", "bcr_vre_only")
    sheets = {"annual": io.collect(step, "annual"), "summary": summary}
    hybrid = cases.refresh_bcr(args.design_step + args.tag, "dnab_hybrid", "bcr_hybrid")
    if hybrid.empty:
        cli.log.warning("No %s results yet: comparison sheet skipped", args.design_step)
    else:
        sheets["comparison"], sheets["key_numbers"] = compare(hybrid, summary)
        cli.log.info("\n%s", sheets["key_numbers"].to_string(index=False))
    io.write_xlsx(config.RESULTS_DIR / f"{step}.xlsx", sheets)


if __name__ == "__main__":
    main()
