"""Shared connection against a separate new grid connection for the wind/PV (post-processing, no solver).

Comparison 1: pi_PSH + NAB_v, i.e. the independently optimised wind-PV design on its own free 1 MW connection.
Comparison 2: the hybrid's own wind/PV capacities C_h* on a new connection of K MW (K = 0 ... wind + PV capacity, step
0.05 MW), output min(available, K) at prices >= 0 and zero otherwise, while the PSH runs alone:
  separate(x) = max_K [pi_PSH + NAB(K) - CRF * x * K],  x = connection investment, CRF at 5 % and 30 yr.
The break-even x solves separate(x) = NAB_h. For each K the equality gives x_K = (pi_PSH + NAB(K) - NAB_h) / (CRF * K),
so the break-even is max_K x_K, with no iteration.
Output: results/R2_c4_separate_connection.xlsx
"""
import numpy as np
import pandas as pd

import r2_common as r2
from core import config, data, metrics, model

STEP = "R2_c4_separate_connection"
K_STEP_MW = 0.05
CONNECTION_KEUR_PER_MW = (50, 100, 150, 200, 300)
CRF = metrics.crf(config.DISCOUNT_RATE, 30)


def mean_revenue(md, wind_mw, pv_mw, connection_mw):
    """Mean annual market revenue (EUR/yr) of wind/PV alone behind a connection of connection_mw."""
    out = model.vre_only_dispatch(wind_mw * md.wind + pv_mw * md.pv, md.price, connection_mw)
    return (md.price * out).sum(axis=1).mean() * config.DT_H


def annual_cost(wind_mw, pv_mw):
    return metrics.annualized_capex_vre(wind_mw, pv_mw) + metrics.fom_vre(wind_mw, pv_mw)


def main():
    args = r2.parse(__doc__)
    annual = r2.base_annual()
    annual = annual[annual.market.isin(args.markets)]
    mean = annual.groupby("market", sort=False)[[*r2.TERMS, *r2.CAPACITIES]].mean()
    markets = data.load()

    rows, curves = [], []
    for m, b in mean.iterrows():
        md = markets[m]
        w, s = b.wind_mw_hybrid, b.pv_mw_hybrid
        nab_v = mean_revenue(md, b.wind_mw_vre_only, b.pv_mw_vre_only, config.GRID_EXPORT_MW) - annual_cost(b.wind_mw_vre_only, b.pv_mw_vre_only)
        k = np.append(np.arange(0.0, w + s, K_STEP_MW), w + s)
        nab_k = np.array([mean_revenue(md, w, s, x) for x in k]) - annual_cost(w, s)
        free = b.pi_psh + nab_k                              # separate scheme before the connection cost
        with np.errstate(divide="ignore", invalid="ignore"):
            x_k = np.where(k > 0, (free - b.nab_hybrid) / (CRF * k), -np.inf)
        i = int(np.argmax(x_k))
        x = x_k[i]
        assert abs((free - CRF * x * k).max() - b.nab_hybrid) < 1e-6
        row = {"market": m, "pi_psh_keur": b.pi_psh / 1e3, "nab_hybrid_keur": b.nab_hybrid / 1e3, "nab_vre_only_keur": b.nab_vre_only / 1e3,
               "nab_vre_only_recomputed_keur": nab_v / 1e3, "recomputation_error_keur": (nab_v - b.nab_vre_only) / 1e3,
               "separate_free_1mw_keur": (b.pi_psh + b.nab_vre_only) / 1e3,
               "shared_minus_separate_free_1mw_keur": (b.nab_hybrid - b.pi_psh - b.nab_vre_only) / 1e3,
               "wind_mw_hybrid": w, "pv_mw_hybrid": s, "break_even_keur_per_mw": x / 1e3, "break_even_k_mw": k[i],
               "separate_same_capacity_free_keur": free.max() / 1e3}
        for c in CONNECTION_KEUR_PER_MW:
            value = free - CRF * c * 1e3 * k
            j = int(np.argmax(value))
            row[f"shared_minus_separate_x{c}_keur"], row[f"k_mw_x{c}"] = (b.nab_hybrid - value[j]) / 1e3, k[j]
        rows.append(row)
        curves.append(pd.DataFrame({"market": m, "connection_mw": k, "nab_vre_keur": nab_k / 1e3, "separate_free_keur": free / 1e3,
                                    "break_even_x_keur_per_mw": np.where(k > 0, x_k / 1e3, np.nan)}))
    t = pd.DataFrame(rows)
    error = t.recomputation_error_keur.abs().max()
    if error >= 1e-3:
        raise SystemExit(f"NAB_v of run/04 not reproduced: maximum error {error} kEUR/yr")

    def stats(v, label):
        v = v.set_axis(t.market)
        return {"comparison": label, "markets": len(v), "mean": v.mean(), "min": v.min(), "min_market": v.idxmin(), "max": v.max(),
                "max_market": v.idxmax(), "markets_shared_better": int((v > 0).sum()), "markets_shared_not_better": " ".join(v.index[v <= 0])}
    summary = pd.DataFrame(
        [stats(t.shared_minus_separate_free_1mw_keur, "1: NAB_h - (pi_PSH + NAB_v), free 1 MW connection (kEUR/yr)")]
        + [stats(t[f"shared_minus_separate_x{c}_keur"], f"2: NAB_h - separate, same capacity, x = {c} kEUR/MW (kEUR/yr)")
           for c in CONNECTION_KEUR_PER_MW]
        + [stats(t.break_even_keur_per_mw, "2: break-even connection investment (kEUR/MW)"),
           stats(t.break_even_k_mw, "2: K at the break-even (MW)")])
    summary.loc[summary.index[-1], ["markets_shared_better", "markets_shared_not_better"]] = None
    r2.write(STEP, {"summary": summary, "by_market": t, "connection_curves": pd.concat(curves, ignore_index=True)}, [
        "Money: kEUR/yr as six-year means; connection investment: kEUR/MW. Shared = published hybrid design C_h*.",
        f"Connection annuity: CRF {CRF:.6f} (5 %, 30 yr). K grid step {K_STEP_MW} MW plus the end point wind + PV capacity.",
        "Comparison 2 keeps the hybrid's capacities; a separately optimised wind-PV design would do at least as well.",
        f"NAB_v of 04_vre_only_design.xlsx is reproduced with a maximum error of {error:.2e} kEUR/yr."])


if __name__ == "__main__":
    main()
