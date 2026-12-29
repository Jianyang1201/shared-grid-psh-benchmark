"""Portugal at the real wind-to-PSH proportions of the Tamega complex, with the national profiles.

Wind only: 0.24 MW per MW of PSH (274 MW wind / 1158 MW generation) and 0.31 MW (274 / 880 MW pumping), behind the
1 MW connection of the paper; prices, wind profile, costs and PSH parameters are the Portuguese baseline (data.xlsx).
Capacities are given, not optimised. The wind-only reference has the same capacity and no PSH, so the difference
  gain_vs_same_capacity = NAB_h - max(pi_PSH, NAB of the same wind capacity)
is not the G of the paper, whose NAB_v is an optimised design. The published optimum is listed for comparison.
Output: results/R2_c3_tamega_ratio.xlsx
"""
import pandas as pd

import r2_common as r2
from core import cases, config, data, metrics

STEP, MARKET = "R2_c3_tamega_ratio", "PT"
WIND_MW = {"wind_0.24_mw": 0.24, "wind_0.31_mw": 0.31}
OPTIMUM = "paper_optimum"
ENERGY = ["wind_mw", "pv_mw", "available_vre_mwh", "curtailment_mwh", "export_mwh", "annualized_capex_vre", "fom_vre"]


def pair(pi, hybrid, vre, case):
    """One row per year: pi_PSH, the hybrid and the wind-PV-only plant."""
    a = pd.DataFrame({"case": case, "year": pi.index, "pi_psh": pi.to_numpy()})
    for name, t, value in (("hybrid", hybrid, "nab_hybrid"), ("vre_only", vre, "nab_vre_only")):
        t = t.set_index("year").loc[pi.index]
        a[f"nab_{name}"] = t[value].to_numpy()
        for c in ENERGY:
            a[f"{c}_{name}"] = t[c].to_numpy()
    return a


def indicators(t):
    """Reported quantities; ratios from the energy and money amounts of the row (yearly or six-year mean)."""
    out = t[["case", *(["year"] if "year" in t else [])]].copy()
    for c in r2.CAPACITIES:
        out[c] = t[c]
    out["pi_psh_keur"], out["nab_hybrid_keur"] = t.pi_psh / 1e3, t.nab_hybrid / 1e3
    out["dnab_hybrid_keur"] = out.nab_hybrid_keur - out.pi_psh_keur
    out["bcr_hybrid"] = metrics.bcr(t.nab_hybrid - t.pi_psh, t.annualized_capex_vre_hybrid, t.fom_vre_hybrid)
    out["curtailment_rate_hybrid"] = metrics.ratio(t.curtailment_mwh_hybrid, t.available_vre_mwh_hybrid)
    out["export_utilisation_hybrid"] = t.export_mwh_hybrid / (config.GRID_EXPORT_MW * config.HOURS_PER_YEAR)
    out["nab_vre_only_keur"] = t.nab_vre_only / 1e3
    out["bcr_vre_only"] = metrics.bcr(t.nab_vre_only, t.annualized_capex_vre_vre_only, t.fom_vre_vre_only)
    out["curtailment_rate_vre_only"] = metrics.ratio(t.curtailment_mwh_vre_only, t.available_vre_mwh_vre_only)
    out["export_utilisation_vre_only"] = t.export_mwh_vre_only / (config.GRID_EXPORT_MW * config.HOURS_PER_YEAR)
    gain = out.nab_hybrid_keur - out[["pi_psh_keur", "nab_vre_only_keur"]].max(axis=1)
    optimum = out.case == OPTIMUM
    out["gain_vs_same_capacity_keur"], out["G_paper_keur"] = gain.where(~optimum), gain.where(optimum)
    return out


def main():
    r2.parse(__doc__)
    md = data.load()[MARKET]
    published = {s: r2.base(s, "annual").query("market == @MARKET") for s in ("01_standalone_psh", "03_hybrid_design", "04_vre_only_design")}
    pi = published["01_standalone_psh"].set_index("year").pi_psh
    parts, solver = [], []
    for case, wind in WIND_MW.items():
        h, dh = cases.hybrid(md, wind, 0.0)
        v, dv = cases.vre_only(md, wind, 0.0)                # operating rule, no solver
        parts.append(pair(pi, h, v, case))
        solver += r2.solver_row(md, case, "hybrid_fixed_capacity", dh, md.years) + r2.solver_row(md, case, "wind_only_rule", dv, md.years)
    parts.append(pair(pi, published["03_hybrid_design"], published["04_vre_only_design"], OPTIMUM))
    design = r2.base("03_hybrid_design", "summary").set_index("market").loc[MARKET]
    solver.append({"market": MARKET, "case": OPTIMUM, "problem": "hybrid_design (published run/03)", "years": "2019-2024",
                   "status": design.status, "mip_gap": design.mip_gap, "solve_runtime_s": design.runtime_s})
    raw = pd.concat(parts, ignore_index=True)
    summary = indicators(raw.groupby("case", sort=False).mean().drop(columns="year").reset_index())
    path = config.RESULTS_DIR / f"{STEP}.xlsx"
    r2.io.write_xlsx(path, {"summary": summary, "annual": indicators(raw), "solver": pd.DataFrame(solver), "notes": pd.DataFrame({"note": [
        "Money: kEUR/yr per 1 MW PSH and 1 MW connection; capacities in MW; rates, utilisation and mip_gap are fractions.",
        "National Portuguese wind profile and prices of data.xlsx, not a local Tamega profile; only the capacity proportions are Tamega's.",
        "wind 0.24 = 274 MW / 1158 MW generation; wind 0.31 = 274 MW / 880 MW pumping; no PV; capacities not optimised.",
        "vre_only is the same wind capacity without PSH in the two wind cases and the optimised C_v* in paper_optimum.",
        "gain_vs_same_capacity = NAB_h - max(pi_PSH, NAB of the same wind capacity); it is not the G of the paper.",
        "BCR = (benefit + A + FOM) / (A + FOM), benefit dNAB_h or NAB without PSH. export_utilisation = export / (1 MW x 8760 h).",
        "Six-year ratios use six-year totals. paper_optimum: published run/01, 03 and 04 results, not re-solved."]})})
    r2.log.info("wrote %s\n%s", path, summary.set_index("case").T.round(3).to_string())


if __name__ == "__main__":
    main()
