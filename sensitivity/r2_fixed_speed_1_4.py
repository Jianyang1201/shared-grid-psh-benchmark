"""1 or 4 identical fixed-speed pumps at the published wind/PV capacities C_h*.

Total pumping power is n/N of the rating, n = 0..N, in both the standalone PSH and the hybrid; generation is
continuous. Continuous pumping is solved with the same settings (MIPGap 0.001) as the control. NAB_v: run/04.
Capacities are not re-optimised: the six-year design with 1 or 4 pumps does not close to a 0.1 % gap (SE after 600 s:
1.9 % and 0.6 %), which is as large as the effect itself.
Output: results/R2_c7_fixed_speed_1_4.xlsx
"""
import numpy as np
import pandas as pd

import r2_common as r2
from core import cases, config

STEP = "R2_c7_fixed_speed_1_4"
CASES = {"continuous": None, "4_fixed_speed_pumps": 4, "1_fixed_speed_pump": 1}
MIP_GAP, TIME_LIMIT_S = 1e-3, 900                            # per market-year model


def compute(md, case, extra, threads):
    n_pumps, wind, pv = extra
    opt = dict(n_pumps=n_pumps, mip_gap=MIP_GAP, time_limit=TIME_LIMIT_S, accept_gap=True, threads=threads)
    s, ds = cases.standalone(md, **opt)
    h, dh = cases.hybrid(md, wind, pv, **opt)
    a = s[["market", "year", "pi_psh"]].copy()
    a.insert(1, "case", case)
    a["nab_hybrid"], a["wind_mw_hybrid"], a["pv_mw_hybrid"] = h.nab_hybrid, dh.wind_mw, dh.pv_mw
    a["curtailment_rate_hybrid"] = h.curtailment_rate
    a["pumping_mwh_standalone"], a["pumping_mwh_hybrid"] = s.psh_pumping_mwh, h.psh_pumping_mwh
    local = np.minimum(dh.pp, np.maximum(dh.pp - np.maximum(-dh.grid, 0.0), 0.0))      # pumping not met by grid import
    a["pumping_from_local_vre_mwh"] = local.sum(axis=1) * config.DT_H
    rows = r2.solver_row(md, case, "standalone", ds, md.years) + r2.solver_row(md, case, "hybrid_fixed_capacity", dh, md.years)
    return {"annual": a, "solver": pd.DataFrame(rows)}


def main():
    args = r2.parse(__doc__)
    design = r2.base("03_hybrid_design", "summary").set_index("market")
    tasks = [(m, c, (n, design.wind_mw[m], design.pv_mw[m])) for m in args.markets for c, n in CASES.items()]
    r2.run(STEP, compute, tasks, args)
    tasks.sort(key=lambda t: list(CASES).index(t[1]))
    published = r2.base_annual()
    annual = r2.collect(STEP, "annual", tasks).merge(
        published[["market", "year", *(c for c in published if c.endswith("vre_only"))]], on=["market", "year"], validate="m:1")
    t = r2.by_market(annual, ["pumping_mwh_standalone", "pumping_mwh_hybrid", "pumping_from_local_vre_mwh"])
    t["local_vre_share_of_pumping"] = t.pumping_from_local_vre_mwh / t.pumping_mwh_hybrid
    control, new = t[t.case == "continuous"].set_index("market"), []
    for c in ("nab_hybrid_keur", "G_keur", "pi_psh_keur", "curtailment_rate_hybrid", "local_vre_share_of_pumping"):
        t[f"change_{c}"] = t[c] - t.market.map(control[c])
        new.append(f"change_{c}")
    t["change_nab_hybrid_percent"] = 100 * t.change_nab_hybrid_keur / t.market.map(control.nab_hybrid_keur)
    summary = r2.summarize(t).merge(t.groupby("case", as_index=False).agg(
        mean_local_vre_share_of_pumping=("local_vre_share_of_pumping", "mean"), **{f"mean_{c}": (c, "mean") for c in new},
        mean_change_nab_hybrid_percent=("change_nab_hybrid_percent", "mean"),
        min_change_nab_hybrid_percent=("change_nab_hybrid_percent", "min"),
        max_change_nab_hybrid_percent=("change_nab_hybrid_percent", "max")), on="case")
    solver = r2.collect(STEP, "solver", tasks)
    solver["target_gap_reached"] = solver.mip_gap <= MIP_GAP * (1 + 1e-9)
    r2.write(STEP, {"summary": summary, "by_market": t, "gap_not_reached": solver[~solver.target_gap_reached],
                    "annual": annual, "solver": solver}, [
        "Money in summary and by_market: kEUR/yr; annual sheet: EUR/yr. Shares and curtailment rates are fractions.",
        "N identical pumps of 1/N MW each; wind/PV capacities fixed at C_h* (03_hybrid_design.xlsx).",
        f"All cases: MIPGap {MIP_GAP}, TimeLimit {TIME_LIMIT_S} s per market-year model.",
        "local_vre_share_of_pumping = 1 - grid import / pumping energy, six-year totals.",
        "NAB_v does not depend on the pumps and is the published 04_vre_only_design.xlsx value."])


if __name__ == "__main__":
    main()
