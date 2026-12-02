"""3.4 Operating mechanism at the hybrid design C_h*, against the same-capacity wind-PV-only reference.

The reference uses C_h* without PSH (export min(available, 1 MW) when price >= 0, else zero) and is
used only for operating indicators, never for economic differences: curtailment, would-be
curtailment, pumping-source attribution and export capture prices. Also writes the case-level
tables behind Fig. 8: 20 within-year price-percentile bins and would-be-curtailment bins per
market-year, and their equal-weight summaries across market-years (mean, 25 % and 75 % quantiles).
Needs run/03 (summary and hourly dispatch).
Output: results/05_mechanism.xlsx (annual, summary, price_bins, curtailment_bins, price_bins_summary,
curtailment_bins_summary, key_numbers).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd   # noqa: E402

from core import cases, cli, config, data, io, metrics, model   # noqa: E402

STEP = "05_mechanism"
HYBRID = ["curtailment_mwh", "curtailment_rate", "export_mwh", "gross_export_revenue", "export_capture_price",
          "psh_generation_mwh", "psh_pumping_mwh", "psh_generation_revenue", "psh_pumping_cost", "psh_margin",
          "psh_generation_price", "psh_pumping_price", "psh_captured_spread"]
REFERENCE = ["curtailment_mwh", "curtailment_rate", "export_mwh", "gross_export_revenue", "export_capture_price"]
SHARES = ["share_grid", "share_otherwise_curtailed", "share_otherwise_exportable"]


def load_dispatch(design_step, md, wind_mw, pv_mw):
    """Rebuild the run/03 hybrid Dispatch from its hourly parquet."""
    h = io.read_hourly(design_step, md.market)
    if h.year.unique().tolist() != list(md.years):
        raise ValueError(f"{md.market}: hourly years {h.year.unique().tolist()} differ from {list(md.years)}")
    a = lambda col: h[col].to_numpy().reshape(md.price.shape)   # noqa: E731
    return model.Dispatch(wind_mw, pv_mw, True, config.PSH_DURATION_H, a("available_mw"), a("vre_used_mw"),
                          a("pg_mw"), a("pp_mw"), a("soc_mwh"))


def main():
    args = cli.parse(__doc__, lambda p: p.add_argument("--design-step", default="03_hybrid_design"))
    design_step = args.design_step + args.tag
    step = STEP + args.design_step.removeprefix("03_hybrid_design") + args.tag
    markets = data.load(args.years)
    designs = io.collect(design_step, "summary").set_index("market")
    design_annual = io.collect(design_step, "annual")

    def compute(market):
        md = markets[market]
        w, s = designs.loc[market, ["wind_mw", "pv_mw"]]
        d = load_dispatch(design_step, md, w, s)
        model.check_dispatch(d, md.price)
        ref_annual, ref = cases.vre_only(md, w, s)
        hyb = design_annual[design_annual.market == market].reset_index(drop=True)
        t = pd.concat([hyb[["market", "year", "wind_mw", "pv_mw", "available_vre_mwh"]],
                       hyb[HYBRID].add_suffix("_hybrid"), ref_annual[REFERENCE].add_suffix("_ref")], axis=1)
        t["curtailment_reduction_mwh"] = t.curtailment_mwh_ref - t.curtailment_mwh_hybrid
        t = pd.concat([t, metrics.pumping_sources(d, ref.curtailment)[SHARES]], axis=1)

        summary = t.drop(columns="year").groupby("market").mean(numeric_only=True)
        for k in ("hybrid", "ref"):        # weighted ratios; pumping shares stay means of annual shares
            for col, (num, den) in metrics.WEIGHTED_RATIOS.items():
                if f"{col}_{k}" in summary:
                    den = f"{den}_{k}" if f"{den}_{k}" in summary else den
                    summary[f"{col}_{k}"] = metrics.ratio(summary[f"{num}_{k}"], summary[den])

        years = dict(enumerate(md.years))
        price_bins = metrics.price_bin_means(md.price, d.pg, d.pp)
        curt_bins = metrics.curtailment_bin_means(ref.curtailment, d.pp)
        for b in (price_bins, curt_bins):
            b.insert(0, "market", market)
            b.insert(1, "year", b.pop("year_index").map(years))
        return {"annual": t, "price_bins": price_bins, "curtailment_bins": curt_bins, "summary": summary.reset_index()}

    cli.run_markets(step, args, compute, done_table="summary")

    summary = io.collect(step, "summary")
    shares = summary[SHARES].mean()
    key = pd.DataFrame({"quantity": [
        "markets", "pumping from grid (mean share)", "pumping from renewables (mean share)",
        "  of which otherwise curtailed", "  of which otherwise exportable",
        "mean curtailment rate, hybrid", "mean curtailment rate, same-capacity reference"], "value": [
        len(summary), shares.share_grid, 1 - shares.share_grid, shares.share_otherwise_curtailed,
        shares.share_otherwise_exportable, summary.curtailment_rate_hybrid.mean(), summary.curtailment_rate_ref.mean()]})
    price_bins, curtailment_bins = io.collect(step, "price_bins"), io.collect(step, "curtailment_bins")
    io.write_xlsx(config.RESULTS_DIR / f"{step}.xlsx", {
        "annual": io.collect(step, "annual"), "summary": summary, "price_bins": price_bins,
        "curtailment_bins": curtailment_bins, "price_bins_summary": metrics.price_bin_summary(price_bins),
        "curtailment_bins_summary": metrics.curtailment_bin_summary(curtailment_bins), "key_numbers": key})
    cli.log.info("\n%s", key.to_string(index=False))


if __name__ == "__main__":
    main()
