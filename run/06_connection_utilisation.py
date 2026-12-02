"""Use of the shared 1 MW grid connection by the three cases (S0, perfect foresight), 2019-2024.

Hourly net exchange at the connection, grid exchange = wind/PV used + PSH generation - PSH pumping
(MW, export > 0, import < 0; with the 1 MW connection this is also per unit), for
  standalone  existing PSH alone, re-solved year by year as in run/01 (MIPGap 0.01); run/01 saves no hourly dispatch
  hybrid      wind-PV behind the existing PSH at C_h*: the saved run/03 hourly dispatch (column grid_mw)
  vre_only    wind-PV alone at C_v* (results/04_vre_only_design.xlsx), no solver: export min(available, 1 MW)
              when price >= 0, else 0 (curtailed); no imports (model.vre_only_dispatch, as run/04)
Annual indicators (denominator 8760 h): export / import hour share (exchange > 1e-6 / < -1e-6 MW),
export / import utilisation (annual export / import energy / (1 MW x 8760 h)), export_at_limit_share
(exchange >= 0.999 MW) and export_full_load_hours (annual export energy / 1 MW).
Checks per market-year: re-solved standalone profit vs run/01 pi_psh; wind-PV-only export and curtailment
rate vs run/04; hybrid export energy vs run/03.
Needs run/01, run/03 and run/04. Existing result files are only read.
Output: results/06_connection_utilisation/hourly/{market}.parquet (year, hour, case, net_exchange_mw) and
results/06_connection_utilisation.xlsx (sheets annual, by_market, summary, checks, notes).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from core import cases, cli, config, data, io, metrics, model   # noqa: E402

STEP = "06_connection_utilisation"
CASES = ("standalone", "hybrid", "vre_only")
ACTIVE_MW = 1e-6          # exchange above / below +-ACTIVE_MW counts as an export / import hour
AT_LIMIT_MW = 0.999       # export at the connection limit
INDICATORS = ["export_hour_share", "import_hour_share", "export_utilisation", "import_utilisation",
              "export_at_limit_share", "export_full_load_hours"]
NOTES = [
    "S0 perfect foresight, 2019-2024, 28 markets; all three cases share the same 1 MW grid connection.",
    "Net exchange = wind/PV used + PSH generation - PSH pumping (MW, export > 0, import < 0); "
    "1 MW connection, so MW = per unit.",
    "standalone: existing 1 MW / 8 h PSH alone, re-solved per year with the run/01 settings (MIPGap 0.01), "
    "because run/01 saves no hourly dispatch.",
    "hybrid: wind-PV behind the existing PSH at C_h* (joint 2019-2024 design, per-year storage); "
    "saved run/03 hourly dispatch (grid_mw).",
    "vre_only: wind-PV without PSH at C_v* (results/04_vre_only_design.xlsx, the same capacities in every year); "
    "export = min(K_w CF_w + K_pv CF_pv, 1 MW) when price >= 0, else 0 (curtailed); no imports. No solver.",
    f"export_hour_share / import_hour_share: hours with exchange > {ACTIVE_MW:g} / < -{ACTIVE_MW:g} MW, / 8760.",
    "export_utilisation / import_utilisation: annual export / import energy / (1 MW x 8760 h).",
    f"export_at_limit_share: hours with exchange >= {AT_LIMIT_MW} MW, / 8760. "
    "export_full_load_hours: annual export energy (MWh) / 1 MW.",
    "by_market: mean of the six annual values per market and case. summary: mean, median, min and max "
    "across the 28 market means (with the market at the min and max), per case and indicator.",
    "checks: standalone_profit_rel_diff = re-solved pi_PSH / run/01 pi_psh - 1; vre_only export and "
    "curtailment rate vs run/04; hybrid export energy from the hourly file vs run/03.",
    "Hourly files: results/06_connection_utilisation/hourly/{market}.parquet, columns year, hour, case, "
    "net_exchange_mw (3 x 52,560 rows per market).",
]


def indicators(grid, years):
    """Annual connection-use indicators of an hourly exchange array (n_years, 8760) in MW."""
    hours = grid.shape[1]
    export_mwh = np.maximum(grid, 0.0).sum(axis=1) * config.DT_H
    import_mwh = np.maximum(-grid, 0.0).sum(axis=1) * config.DT_H
    return pd.DataFrame({
        "year": list(years),
        "export_hour_share": (grid > ACTIVE_MW).sum(axis=1) / hours,
        "import_hour_share": (grid < -ACTIVE_MW).sum(axis=1) / hours,
        "export_utilisation": export_mwh / (config.GRID_EXPORT_MW * hours * config.DT_H),
        "import_utilisation": import_mwh / (config.GRID_IMPORT_MW * hours * config.DT_H),
        "export_at_limit_share": (grid >= AT_LIMIT_MW).sum(axis=1) / hours,
        "export_full_load_hours": export_mwh / config.GRID_EXPORT_MW,
    })


def vre_only_capacities(step="04_vre_only_design"):
    """C_v* per market from run/04; the design is joint over 2019-2024, so one capacity pair per market."""
    annual = pd.read_excel(config.RESULTS_DIR / f"{step}.xlsx", sheet_name="annual")
    spread = annual.groupby("market")[["wind_mw", "pv_mw"]].agg(lambda s: s.max() - s.min()).max().max()
    if spread > 1e-9:
        raise ValueError(f"{step}: C_v* differs between years (max spread {spread:.3g} MW)")
    return annual.groupby("market")[["wind_mw", "pv_mw"]].first(), annual


def main():
    args = cli.parse(__doc__)
    step = STEP + args.tag
    markets = None if args.export_only else data.load(args.years)
    pi_psh = io.collect("01_standalone_psh" + args.tag, "annual").set_index(["market", "year"]).pi_psh
    hybrid_annual = io.collect("03_hybrid_design" + args.tag, "annual").set_index(["market", "year"])
    cap_v, vre_annual = vre_only_capacities("04_vre_only_design" + args.tag)
    vre_annual = vre_annual.set_index(["market", "year"])

    def compute(market):
        md = markets[market]
        n_years, hours = md.price.shape

        t_s, d_s = cases.standalone(md, threads=args.threads)            # run/01 settings
        h = io.read_hourly("03_hybrid_design" + args.tag, market).sort_values(["year", "hour"])
        if tuple(h.year.unique()) != tuple(md.years) or len(h) != n_years * hours:
            raise ValueError(f"{market}: run/03 hourly file does not cover {md.years}")
        grid_h = h.grid_mw.to_numpy().reshape(n_years, hours)
        w, s = cap_v.loc[market, ["wind_mw", "pv_mw"]]
        d_v = model.solve(md, wind_mw=float(w), pv_mw=float(s), with_psh=False)   # rule only, no solver
        model.check_dispatch(d_v, md.price)
        t_v = metrics.annual_table(d_v, md.price, md.years)
        grids = {"standalone": d_s.grid, "hybrid": grid_h, "vre_only": d_v.grid}

        hourly = pd.concat([pd.DataFrame({"year": np.repeat(md.years, hours),
                                          "hour": np.tile(np.arange(1, hours + 1), n_years),
                                          "case": case, "net_exchange_mw": g.ravel()})
                            for case, g in grids.items()], ignore_index=True)
        hourly["case"] = pd.Categorical(hourly.case, categories=CASES)
        io.save_hourly(step, market, hourly)

        annual = pd.concat([indicators(g, md.years).assign(case=case) for case, g in grids.items()],
                           ignore_index=True)
        annual.insert(0, "market", market)
        annual = annual[["market", "case", "year", *INDICATORS]]

        keys = [(market, y) for y in md.years]
        ref_v = vre_annual.loc[keys]
        check = pd.DataFrame({
            "market": market, "year": list(md.years),
            "standalone_pi_psh_resolved": t_s.pi_psh.to_numpy(),
            "standalone_pi_psh_run01": pi_psh.loc[keys].to_numpy(),
            "standalone_mip_gap": d_s.mip_gap,
            "vre_only_wind_mw": float(w), "vre_only_pv_mw": float(s),
            "vre_only_export_mwh": t_v.export_mwh.to_numpy(),
            "vre_only_export_mwh_run04": ref_v.export_mwh.to_numpy(),
            "vre_only_curtailment_rate": t_v.curtailment_rate.to_numpy(),
            "vre_only_curtailment_rate_run04": ref_v.curtailment_rate.to_numpy(),
            "hybrid_export_mwh": np.maximum(grid_h, 0.0).sum(axis=1) * config.DT_H,
            "hybrid_export_mwh_run03": hybrid_annual.loc[keys].export_mwh.to_numpy(),
        })
        check["standalone_profit_rel_diff"] = check.standalone_pi_psh_resolved / check.standalone_pi_psh_run01 - 1
        check["vre_only_export_abs_diff_mwh"] = check.vre_only_export_mwh - check.vre_only_export_mwh_run04
        check["vre_only_curtailment_abs_diff"] = (check.vre_only_curtailment_rate
                                                  - check.vre_only_curtailment_rate_run04)
        check["hybrid_export_abs_diff_mwh"] = check.hybrid_export_mwh - check.hybrid_export_mwh_run03
        cli.log.info("%s: standalone max |rel. profit diff| %.2e, MIP gap %.2e", market,
                     check.standalone_profit_rel_diff.abs().max(), d_s.mip_gap)
        return {"annual": annual, "checks": check}

    cli.run_markets(step, args, compute, done_table="checks")

    annual = io.collect(step, "annual")
    annual["case"] = pd.Categorical(annual.case, categories=CASES)
    by_market = annual.groupby(["case", "market"], observed=True)[INDICATORS].mean().reset_index()
    by_market = by_market[["market", "case", *INDICATORS]]
    rows = []
    for case, g in by_market.groupby("case", observed=True):
        g = g.set_index("market")
        for ind in INDICATORS:
            v = g[ind]
            rows.append({"case": case, "indicator": ind, "mean": v.mean(), "median": v.median(),
                         "min": v.min(), "min_market": v.idxmin(), "max": v.max(), "max_market": v.idxmax()})
    summary = pd.DataFrame(rows)
    checks = io.collect(step, "checks")
    io.write_xlsx(config.RESULTS_DIR / f"{step}.xlsx", {
        "annual": annual, "by_market": by_market, "summary": summary, "checks": checks,
        "notes": pd.DataFrame({"note": NOTES})})
    for case in CASES:
        s = summary[summary.case == case].set_index("indicator")["mean"]
        cli.log.info("%-10s mean over %d markets: export hours %.1f %%, full-load hours %.0f h, import hours %.1f %%",
                     case, by_market.market.nunique(), 100 * s.export_hour_share, s.export_full_load_hours,
                     100 * s.import_hour_share)


if __name__ == "__main__":
    main()
