"""Break-even investment and extra connection cost per MW of wind and PV.

Break-even: dNAB_h / CRF and G / CRF (5 %, 30 yr) from the published results, MEUR per 1 MW connection.
Extra cost: the investment is annualised with the discount rate and asset lives of the paper and charged to the
hybrid and to the wind-PV-only design, once at the published capacities and once with re-optimised capacities.
Output: results/R2_c5_connection_cost.xlsx
"""
import pandas as pd

import r2_common as r2
from core import cases, config, metrics

STEP = "R2_c5_connection_cost"
FIXED_KEUR_PER_MW = (0, 50, 100, 200, 300)
REOPTIMISED_KEUR_PER_MW = (100, 200, 300)
BREAK_EVEN_LIFE = 30
ANNUITY = (metrics.crf(config.DISCOUNT_RATE, config.LIFE_WIND), metrics.crf(config.DISCOUNT_RATE, config.LIFE_PV))


def charge(annual, extra):
    """Subtract the annualised extra investment (kEUR/MW) from NAB_h and NAB_v."""
    a = annual.copy()
    for name, col in (("hybrid", "nab_hybrid"), ("vre_only", "nab_vre_only")):
        cost = extra * 1e3 * (ANNUITY[0] * a[f"wind_mw_{name}"] + ANNUITY[1] * a[f"pv_mw_{name}"])
        a[col] -= cost
        a[f"extra_annual_cost_{name}_keur"] = cost / 1e3
    return a


def compute(md, case, extra, threads):
    opt = dict(extra_vre_cost=tuple(extra * 1e3 * x for x in ANNUITY), threads=threads)
    h, dh = cases.hybrid(md, **opt)
    v, dv = cases.vre_only(md, **opt)
    a = h[["market", "year", "nab_hybrid"]].copy()
    a.insert(1, "case", case)
    a["nab_vre_only"] = v.nab_vre_only
    a["wind_mw_hybrid"], a["pv_mw_hybrid"] = dh.wind_mw, dh.pv_mw
    a["wind_mw_vre_only"], a["pv_mw_vre_only"] = dv.wind_mw, dv.pv_mw
    a["curtailment_rate_hybrid"], a["curtailment_rate_vre_only"] = h.curtailment_rate, v.curtailment_rate
    rows = r2.solver_row(md, case, "hybrid_design", dh, md.years) + r2.solver_row(md, case, "vre_only_design", dv, md.years)
    return {"annual": charge(a, extra), "solver": pd.DataFrame(rows)}


def main():
    args = r2.parse(__doc__)
    tasks = [(m, f"extra_{x}_reoptimised", x) for m in args.markets for x in REOPTIMISED_KEUR_PER_MW]
    r2.run(STEP, compute, tasks, args)
    published = r2.base_annual()
    published = published[published.market.isin(args.markets)]
    new = r2.collect(STEP, "annual", tasks).merge(published[["market", "year", "pi_psh"]], on=["market", "year"], validate="m:1")
    order = [f"extra_{x}_{k}" for x in FIXED_KEUR_PER_MW for k in ("fixed", "reoptimised")]
    annual = pd.concat([charge(published, x).assign(case=f"extra_{x}_fixed") for x in FIXED_KEUR_PER_MW] + [new], ignore_index=True)
    annual = annual.sort_values("case", key=lambda s: s.map(order.index), kind="stable")
    t = r2.by_market(annual, ["extra_annual_cost_hybrid_keur", "extra_annual_cost_vre_only_keur"])
    t.insert(1, "extra_keur_per_mw", t.case.str.split("_").str[1].astype(int))
    t.insert(2, "capacities", t.case.str.split("_").str[2])
    pairs = t[t.extra_keur_per_mw.isin(REOPTIMISED_KEUR_PER_MW)]
    pairs = pairs.pivot(index=["extra_keur_per_mw", "market"], columns="capacities",
                        values=["nab_hybrid_keur", "nab_vre_only_keur", "dnab_hybrid_keur", "G_keur", *r2.CAPACITIES])
    pairs.columns = [f"{a}_{b}" for a, b in pairs.columns]

    crf = metrics.crf(config.DISCOUNT_RATE, BREAK_EVEN_LIFE)
    base = t[t.case == "extra_0_fixed"].set_index("market")
    be = pd.DataFrame({"dnab_hybrid_keur": base.dnab_hybrid_keur, "G_keur": base.G_keur,
                       "break_even_dnab_meur": base.dnab_hybrid_keur / crf / 1e3, "break_even_G_meur": base.G_keur / crf / 1e3,
                       "wind_plus_pv_mw_hybrid": base.wind_mw_hybrid + base.pv_mw_hybrid})
    be["break_even_G_keur_per_mw_vre"] = 1e3 * be.break_even_G_meur / be.wind_plus_pv_mw_hybrid
    be_summary = be.agg(["mean", "min", "max"]).reset_index(names="statistic")
    r2.write(STEP, {"summary": r2.summarize(t), "by_market": t, "fixed_vs_reoptimised": pairs.reset_index(),
                    "break_even_summary": be_summary, "break_even_by_market": be.reset_index(), "annual": annual,
                    "solver": r2.collect(STEP, "solver", tasks)}, [
        "Money: kEUR/yr unless named otherwise; annual sheet: EUR/yr. Break-even investment: MEUR per 1 MW connection.",
        f"Break-even CRF: {crf:.6f} ({config.DISCOUNT_RATE:.0%}, {BREAK_EVEN_LIFE} yr); published capacities, no extra cost.",
        f"Extra-cost annuity factors: wind {ANNUITY[0]:.6f} ({config.LIFE_WIND} yr), PV {ANNUITY[1]:.6f} ({config.LIFE_PV} yr).",
        "fixed: capacities C_h* and C_v* of the paper; reoptimised: both designs re-optimised with the extra cost."])


if __name__ == "__main__":
    main()
