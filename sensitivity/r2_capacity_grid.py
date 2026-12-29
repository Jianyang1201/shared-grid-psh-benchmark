"""4 x 4 grid of pumping and connection capacity (generation 1 MW, storage 8 MWh).

Pumping 0.6-1.2 MW, connection (export = import) 0.75-1.5 MW. The base point is the published result; three points
use the resume files of r2_capacity_ratios.py (solved here if missing); the others are solved with the same settings (wind/PV bound 12 MW).
Output: results/R2_c6_capacity_grid.xlsx
"""
import pandas as pd

import r2_capacity_ratios as ratios
import r2_common as r2

STEP = "R2_c6_capacity_grid"
PUMPING, CONNECTION = (0.6, 0.8, 1.0, 1.2), (0.75, 1.0, 1.25, 1.5)
REUSED = {(1.0, 1.25): "connection_1.25", (1.0, 1.5): "connection_1.5", (0.8, 1.0): "pumping_0.8"}


def label(p, c):
    return f"pumping_{p}_connection_{c}"


def main():
    args = r2.parse(__doc__)
    points = [(p, c) for p in PUMPING for c in CONNECTION if (p, c) != (1.0, 1.0)]
    new = [(m, label(*x), x) for m in args.markets for x in points if x not in REUSED]
    old = [(m, REUSED[x], x) for m in args.markets for x in points if x in REUSED]
    r2.run(ratios.STEP, ratios.compute, old, args)           # only what is missing
    r2.run(STEP, ratios.compute, new, args)
    published = r2.base_annual()
    published = published[published.market.isin(args.markets)].assign(pumping_mw=1.0, connection_mw=1.0)
    annual = pd.concat([published, r2.collect(ratios.STEP, "annual", old), r2.collect(STEP, "annual", new)], ignore_index=True)
    annual["case"] = [label(p, c) for p, c in zip(annual.pumping_mw, annual.connection_mw)]
    annual = annual.sort_values(["pumping_mw", "connection_mw"], kind="stable")
    t = r2.by_market(annual, ["pumping_mw", "connection_mw"])
    t["capacity_at_12mw_bound"] = (t[r2.CAPACITIES] >= ratios.CAP_MAX_MW - 1e-4).any(axis=1)
    summary = r2.summarize(t).merge(t.groupby("case", as_index=False).agg(
        pumping_mw=("pumping_mw", "first"), connection_mw=("connection_mw", "first"),
        markets_at_12mw_bound=("capacity_at_12mw_bound", "sum")), on="case")
    grids = {f"grid_{q}": summary.pivot(index="pumping_mw", columns="connection_mw", values=c).reset_index() for q, c in (
        ("G", "mean_G_keur"), ("dNAB_h", "mean_dnab_hybrid_keur"), ("wind_h", "mean_wind_mw_hybrid"), ("pv_h", "mean_pv_mw_hybrid"),
        ("curtailment_h", "mean_curtailment_rate_hybrid"), ("markets_G_above_0.1", "markets_G_above_0.1_keur"))}
    solver = pd.concat([r2.collect(ratios.STEP, "solver", old), r2.collect(STEP, "solver", new)], ignore_index=True)
    r2.write(STEP, {"summary": summary, "by_market": t, **grids, "annual": annual, "solver": solver}, [
        "Money in summary, by_market and grid sheets: kEUR/yr; annual sheet: EUR/yr. grid sheets: rows pumping MW, columns connection MW.",
        "Generation 1 MW and storage 8 MWh at every point; connection sets both the export and the import limit.",
        "pumping 1.0 / connection 1.0 is the published result (wind/PV bound 6 MW, not binding)."])


if __name__ == "__main__":
    main()
