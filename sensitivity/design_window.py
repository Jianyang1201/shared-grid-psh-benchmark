"""SM: design window. Single-year optimal capacities against the six-year joint design C_h*.

For each market:
  1. design on one year only: C_y = argmax NAB_h,y (one model per year, as the old Joint1Y_6_ContCap);
  2. historical evaluation: every design (each C_y, the mean of the six C_y, and the joint C_h*)
     is operated at fixed capacity in all six years, giving its six-year mean NAB_h and dNAB_h.
     regret = mean NAB_h(C_h*) - mean NAB_h(design) (>= 0 up to the MIP gap, since C_h* maximises it).
The joint design is re-evaluated in the same way, so all designs are compared on equal terms.
Needs run/01 (pi_PSH) and run/03 (C_h*).
BCR_h = (dNAB_h + A + FOM) / (A + FOM) per design (A, FOM: wind/PV annualised capex and fixed O&M).
--export-only recomputes BCR_h from the saved parts and rewrites the workbook without solving.
Output: results/sensitivity_design_window.xlsx (designs, evaluation, by_design).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd   # noqa: E402

from core import cases, cli, config, data, io, metrics   # noqa: E402

STEP = "sensitivity_design_window"
EVAL_COLUMNS = ["market", "design", "year", "wind_mw", "pv_mw", "nab_hybrid", "pi_psh", "dnab_hybrid",
                "annualized_capex_vre", "initial_capex_vre", "fom_vre", "market_revenue", "available_vre_mwh",
                "curtailment_mwh", "curtailment_rate", "psh_arbitrage_profit"]


def main():
    args = cli.parse(__doc__, lambda p: p.add_argument("--design-step", default="03_hybrid_design"))
    design_step = args.design_step + args.tag
    step = STEP + args.design_step.removeprefix("03_hybrid_design") + args.tag
    markets = None if args.export_only else data.load(args.years)
    joint = io.collect(design_step, "summary").set_index("market")
    pi_psh = io.collect("01_standalone_psh" + args.tag, "annual")

    def compute(market):
        md = markets[market]
        designs = []
        for y in md.years:
            t, d = cases.hybrid(md.select_years([y]), threads=args.threads)
            designs.append({"design": str(y), "wind_mw": d.wind_mw, "pv_mw": d.pv_mw,
                            "nab_in_sample": t.nab_hybrid[0], "design_status": d.status, "design_mip_gap": d.mip_gap})
        single = pd.DataFrame(designs)
        designs.append({"design": "mean_1y", "wind_mw": single.wind_mw.mean(), "pv_mw": single.pv_mw.mean()})
        designs.append({"design": "joint", "wind_mw": joint.loc[market, "wind_mw"], "pv_mw": joint.loc[market, "pv_mw"]})
        designs = pd.DataFrame(designs)
        designs.insert(0, "market", market)

        evaluation, gaps = [], []
        for row in designs.itertuples():
            t, d = cases.hybrid(md, row.wind_mw, row.pv_mw, threads=args.threads)
            t.insert(1, "design", row.design)
            evaluation.append(cases.add_incremental(t, pi_psh)[EVAL_COLUMNS])
            gaps.append(d.mip_gap)
        evaluation = pd.concat(evaluation, ignore_index=True)

        mean = metrics.summarize(evaluation, by=["market", "design"])
        mean = cases.add_bcr(mean, "dnab_hybrid", "bcr_hybrid")
        out = designs.merge(mean[["design", "nab_hybrid", "dnab_hybrid", "bcr_hybrid", "annualized_capex_vre"]],
                            on="design", validate="1:1")
        out = out.rename(columns={"nab_hybrid": "nab_hybrid_mean", "dnab_hybrid": "dnab_hybrid_mean"})
        joint_nab = out.loc[out.design == "joint", "nab_hybrid_mean"].item()
        out["regret_vs_joint"] = joint_nab - out.nab_hybrid_mean
        out["evaluation_mip_gap_max"] = gaps
        return {"designs": out, "evaluation": evaluation}

    cli.run_markets(step, args, compute, done_table="designs")

    def refresh(t):   # FOM from the capacities (older evaluation parts lack fom_vre)
        t["bcr_hybrid"] = metrics.bcr(t.dnab_hybrid_mean, t.annualized_capex_vre, metrics.fom_vre(t.wind_mw, t.pv_mw))
        return t
    designs = io.update_parts(step, "designs", refresh)
    joint_dnab = designs[designs.design == "joint"].set_index("market").dnab_hybrid_mean
    designs["regret_share_of_joint_dnab"] = metrics.ratio(designs.regret_vs_joint, designs.market.map(joint_dnab))
    by_design = designs.groupby("design", sort=False).agg(
        markets=("market", "size"), wind_mw_mean=("wind_mw", "mean"), pv_mw_mean=("pv_mw", "mean"),
        nab_hybrid_mean=("nab_hybrid_mean", "mean"), dnab_hybrid_mean=("dnab_hybrid_mean", "mean"),
        bcr_hybrid_mean=("bcr_hybrid", "mean"), regret_mean=("regret_vs_joint", "mean"),
        regret_median=("regret_vs_joint", "median"), regret_max=("regret_vs_joint", "max"),
        regret_share_median=("regret_share_of_joint_dnab", "median")).reset_index()
    io.write_xlsx(config.RESULTS_DIR / f"{step}.xlsx", {
        "designs": designs, "evaluation": io.collect(step, "evaluation"), "by_design": by_design})
    cli.log.info("\n%s", by_design.to_string(index=False))


if __name__ == "__main__":
    main()
