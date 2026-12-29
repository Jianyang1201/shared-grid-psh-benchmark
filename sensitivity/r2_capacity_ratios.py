"""Unequal pumping, generation and connection capacities (generation 1 MW, storage 8 MWh).

Standalone PSH, hybrid design and wind-PV-only design are all re-solved; wind/PV capacity bound 12 MW.
Used in this repository as a shared module of r2_capacity_grid.py. Run on its own it writes
results/R2_c6_capacity_ratios.xlsx, which is not distributed.
"""
import pandas as pd

import r2_common as r2
from core import cases

STEP = "R2_c6_capacity_ratios"
CAP_MAX_MW = 12.0
CASES = {"connection_0.8": (1.0, 0.8), "connection_1.25": (1.0, 1.25), "connection_1.5": (1.0, 1.5),
         "pumping_0.8": (0.8, 1.0), "pumping_1.2_connection_1.2": (1.2, 1.2)}      # (pumping, connection) in MW


def compute(md, case, extra, threads):
    pump, connection = extra
    opt = dict(pump_mw=pump, connection_mw=connection, threads=threads)
    s, ds = cases.standalone(md, **opt)
    h, dh = cases.hybrid(md, cap_max_mw=CAP_MAX_MW, **opt)
    v, dv = cases.vre_only(md, cap_max_mw=CAP_MAX_MW, **opt)
    a = s[["market", "year", "pi_psh"]].copy()
    a.insert(1, "case", case)
    a["nab_hybrid"], a["nab_vre_only"] = h.nab_hybrid, v.nab_vre_only
    a["pumping_mw"], a["connection_mw"] = pump, connection
    a["wind_mw_hybrid"], a["pv_mw_hybrid"] = dh.wind_mw, dh.pv_mw
    a["wind_mw_vre_only"], a["pv_mw_vre_only"] = dv.wind_mw, dv.pv_mw
    a["curtailment_rate_hybrid"], a["curtailment_rate_vre_only"] = h.curtailment_rate, v.curtailment_rate
    rows = (r2.solver_row(md, case, "standalone", ds, md.years) + r2.solver_row(md, case, "hybrid_design", dh, md.years)
            + r2.solver_row(md, case, "vre_only_design", dv, md.years))
    return {"annual": a, "solver": pd.DataFrame(rows)}


def main():
    args = r2.parse(__doc__)
    tasks = [(m, c, x) for m in args.markets for c, x in CASES.items()]
    r2.run(STEP, compute, tasks, args)
    tasks.sort(key=lambda t: list(CASES).index(t[1]))
    annual = r2.collect(STEP, "annual", tasks)
    caps = r2.CAPACITIES
    t = r2.by_market(annual, ["pumping_mw", "connection_mw"])
    t["capacity_at_12mw_bound"] = (t[caps] >= CAP_MAX_MW - 1e-4).any(axis=1)
    t["capacity_above_6mw"] = (t[caps] > 6.0 + 1e-6).any(axis=1)
    summary = r2.summarize(t).merge(t.groupby("case", as_index=False).agg(
        markets_at_12mw_bound=("capacity_at_12mw_bound", "sum"), markets_above_6mw=("capacity_above_6mw", "sum")), on="case")
    r2.write(STEP, {"summary": summary, "by_market": t, "annual": annual, "solver": r2.collect(STEP, "solver", tasks)}, [
        "Money in by_market and summary: kEUR/yr; annual sheet: EUR/yr. Capacities in MW.",
        "Generation 1 MW and storage 8 MWh in every case; connection sets both the export and the import limit.",
        "Standalone PSH, hybrid design and wind-PV-only design re-solved in each case with the solver settings of the paper.",
        "PSH fixed O&M is kept at its value per MW of generation in every case."])


if __name__ == "__main__":
    main()
