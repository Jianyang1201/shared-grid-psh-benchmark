"""Fig. 8c pumping sources with the renewable part split into wind and PV (accounting split, not a flow trace).

Same attribution as run/05 (metrics.pumping_sources) at the hybrid design C_h*, against the
same-capacity wind-PV-only reference (C_h* without PSH: export min(available, 1 MW) when price >= 0, else 0):
  grid                 = min(max(-grid exchange, 0), pumping)
  renewable            = pumping - grid
  otherwise curtailed  = min(renewable, reference curtailment)        (same hour)
  otherwise exportable = renewable - otherwise curtailed
Both renewable parts are split in every hour by the shares of available wind and PV output,
  wind share_h = K_w CF_w,h / (K_w CF_w,h + K_pv CF_pv,h),  PV share_h = 1 - wind share_h,
as the wind/PV export split of Fig. S3. Hours without available output carry no renewable pumping
(checked; any such hour is logged and counted in the checks sheet).
Shares are of annual pumping energy; by_market is the mean of the six annual shares (as Fig. 8c).
Needs run/03 (summary and hourly dispatch). results/05_mechanism.xlsx is only read, for the checks.
Output: results/07_pumping_sources_windpv.xlsx (annual, by_market, summary, checks, notes).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from core import cli, config, io, model   # noqa: E402

STEP = "07_pumping_sources_windpv"
DESIGN = "03_hybrid_design"
PARTS = ["grid", "otherwise_curtailed_wind", "otherwise_curtailed_pv", "otherwise_exportable_wind",
         "otherwise_exportable_pv"]
SHARES = [f"share_{p}" for p in PARTS]
DERIVED = ["share_otherwise_curtailed", "share_otherwise_exportable", "share_renewable", "share_wind", "share_pv",
           "wind_share_of_renewable"]
NO_OUTPUT_TOL_MW = 1e-9   # renewable pumping above this in an hour without available output is reported
NOTES = [
    "Hybrid design C_h* (run/03 hourly dispatch, S0 perfect foresight, 2019-2024). Reference: the same C_h* "
    "without PSH, export min(available, 1 MW) when price >= 0, else 0 (as run/05).",
    "grid = min(max(-grid exchange, 0), pumping); renewable = pumping - grid; otherwise curtailed = "
    "min(renewable, reference curtailment) in the same hour; otherwise exportable = renewable - otherwise curtailed "
    "(metrics.pumping_sources, as run/05 and Fig. 8c).",
    "Wind/PV split: in every hour both renewable parts are divided by the shares of available output, "
    "wind share = K_w CF_w / (K_w CF_w + K_pv CF_pv) (as the wind/PV export split of Fig. S3). "
    "This is an accounting split, not a physical flow trace.",
    "share_*: share of annual PSH pumping energy; *_mwh: annual energy. share_wind / share_pv: sums over the "
    "curtailed and exportable parts; wind_share_of_renewable = wind / (wind + PV) renewable pumping.",
    "by_market: mean of the six annual values (shares as in Fig. 8c; wind_share_of_renewable is also the mean "
    "of annual ratios). summary: mean, median, min and max across the 28 market means, with the market; rows "
    "'all markets (energy-weighted)' give total MWh over all 168 market-years divided by total pumping or total "
    "renewable pumping.",
    "checks: wind + PV against share_otherwise_curtailed and share_otherwise_exportable of "
    "results/05_mechanism.xlsx (annual and summary), sum of the five shares, hours with renewable pumping "
    "but no available output.",
]


def split(h, wind_mw, pv_mw):
    """Annual MWh of the five parts from one market's run/03 hourly frame (one row per year-hour)."""
    available = h.available_mw.to_numpy()
    wind_av = wind_mw * h.wind_cf.to_numpy()
    if np.abs(wind_av + pv_mw * h.pv_cf.to_numpy() - available).max() > 1e-6:
        raise ValueError("available_mw differs from K_w CF_w + K_pv CF_pv")
    pp, exchange = h.pp_mw.to_numpy(), h.grid_mw.to_numpy()
    reference_curtailment = available - model.vre_only_dispatch(available, h.price.to_numpy())
    grid = np.minimum(np.maximum(-exchange, 0.0), pp)
    renewable = pp - grid
    curtailed = np.minimum(renewable, reference_curtailment)
    exportable = renewable - curtailed
    has_output = available > 0
    wind_share = np.divide(wind_av, available, out=np.zeros_like(available), where=has_output)
    orphan = ~has_output & (renewable > NO_OUTPUT_TOL_MW)
    hourly = pd.DataFrame({
        "year": h.year.to_numpy(), "pumping": pp, "grid": grid,
        "otherwise_curtailed_wind": curtailed * wind_share, "otherwise_curtailed_pv": curtailed * (1 - wind_share),
        "otherwise_exportable_wind": exportable * wind_share, "otherwise_exportable_pv": exportable * (1 - wind_share),
        "orphan_hours": orphan.astype(int), "orphan_mwh": np.where(orphan, renewable, 0.0)})
    return hourly.groupby("year").sum() * config.DT_H, int(orphan.sum())


def add_shares(t):
    """Shares of annual pumping from the *_mwh columns, plus the derived totals."""
    for p in PARTS:
        t[f"share_{p}"] = t[f"{p}_mwh"] / t.pumping_mwh
    t["share_otherwise_curtailed"] = t.share_otherwise_curtailed_wind + t.share_otherwise_curtailed_pv
    t["share_otherwise_exportable"] = t.share_otherwise_exportable_wind + t.share_otherwise_exportable_pv
    t["share_renewable"] = t.share_otherwise_curtailed + t.share_otherwise_exportable
    t["share_wind"] = t.share_otherwise_curtailed_wind + t.share_otherwise_exportable_wind
    t["share_pv"] = t.share_otherwise_curtailed_pv + t.share_otherwise_exportable_pv
    t["wind_share_of_renewable"] = t.share_wind / t.share_renewable
    return t


def main():
    args = cli.parse(__doc__)
    step, design = STEP + args.tag, DESIGN + args.tag
    designs = io.collect(design, "summary").set_index("market")

    def compute(market):
        h = io.read_hourly(design, market)
        h = h[h.year.isin(args.years)].sort_values(["year", "hour"])
        w, s = designs.loc[market, ["wind_mw", "pv_mw"]]
        mwh, orphans = split(h, float(w), float(s))
        if orphans:
            cli.log.warning("%s: %d hours with renewable pumping but no available wind/PV output", market, orphans)
        t = mwh.rename(columns={p: f"{p}_mwh" for p in ["pumping", *PARTS]}).reset_index()
        t.insert(0, "market", market)
        t.insert(2, "wind_mw", float(w))
        t.insert(3, "pv_mw", float(s))
        return {"annual": add_shares(t)}

    cli.run_markets(step, args, compute, done_table="annual")

    annual = io.collect(step, "annual")
    mwh_cols = ["pumping_mwh", *[f"{p}_mwh" for p in PARTS]]
    annual = annual[["market", "year", "wind_mw", "pv_mw", *SHARES, *DERIVED, *mwh_cols, "orphan_hours", "orphan_mwh"]]
    by_market = annual.drop(columns="year").groupby("market", sort=False).mean().reset_index()

    rows = []
    for col in [*SHARES, *DERIVED]:
        v = by_market.set_index("market")[col]
        rows.append({"indicator": col, "basis": "mean of 28 market means", "mean": v.mean(), "median": v.median(),
                     "min": v.min(), "min_market": v.idxmin(), "max": v.max(), "max_market": v.idxmax()})
    tot = annual[mwh_cols].sum()
    renewable = tot.drop(["pumping_mwh", "grid_mwh"]).sum()
    wind = tot.otherwise_curtailed_wind_mwh + tot.otherwise_exportable_wind_mwh
    for col, value in [*[(f"share_{p}", tot[f"{p}_mwh"] / tot.pumping_mwh) for p in PARTS],
                       ("share_renewable", renewable / tot.pumping_mwh),
                       ("wind_share_of_renewable", wind / renewable),
                       ("pv_share_of_renewable", 1 - wind / renewable)]:
        rows.append({"indicator": col, "basis": "all markets (energy-weighted)", "mean": value})
    summary = pd.DataFrame(rows)

    ref_annual = pd.read_excel(config.RESULTS_DIR / "05_mechanism.xlsx", sheet_name="annual")
    ref_summary = pd.read_excel(config.RESULTS_DIR / "05_mechanism.xlsx", sheet_name="summary")
    checks = []
    for level, new, ref, keys in (("annual", annual, ref_annual, ["market", "year"]),
                                  ("by_market", by_market, ref_summary, ["market"])):
        m = new.merge(ref[[*keys, "share_grid", "share_otherwise_curtailed", "share_otherwise_exportable"]],
                      on=keys, suffixes=("", "_run05"), validate="1:1")
        for col in ("share_grid", "share_otherwise_curtailed", "share_otherwise_exportable"):
            d = (m[col] - m[f"{col}_run05"]).abs()
            checks.append({"check": f"{level}: |{col} - run/05|", "rows": len(m), "max": d.max(),
                           "at": " ".join(map(str, m.loc[d.idxmax(), keys]))})
        five = new[SHARES].sum(axis=1)
        checks.append({"check": f"{level}: |sum of five shares - 1|", "rows": len(new), "max": (five - 1).abs().max(),
                       "at": ""})
    checks.append({"check": "hours with renewable pumping > 1e-9 MW but no available output", "rows": len(annual),
                   "max": annual.orphan_hours.sum(), "at": f"{annual.orphan_mwh.sum():.3g} MWh"})
    checks = pd.DataFrame(checks)

    io.write_xlsx(config.RESULTS_DIR / f"{step}.xlsx", {
        "annual": annual, "by_market": by_market, "summary": summary, "checks": checks,
        "notes": pd.DataFrame({"note": NOTES})})
    cli.log.info("\n%s", checks.to_string(index=False))


if __name__ == "__main__":
    main()
