"""Break-even cost of a new separate grid connection when wind and PV are re-optimised for that connection
instead of keeping the hybrid capacities C_h*.

Shared   : NAB_h(C_h*), published hybrid design on the existing 1 MW connection (results/03, unchanged).
Separate : pi_PSH + NAB_v(P_w, P_pv, K) - x * CRF_con * K, wind-PV without PSH on a new connection of K MW,
           export = min(available, K) when price >= 0, else 0. PSH keeps the existing connection.
Break-even x* : connection cost (EUR/MW) at which the best separate design equals the shared one.

Cases (what the separate plant must have in common with C_h*):
  fixed_mix          same P_w and P_pv, only K optimised (reference case, mean 751)
  same_capacity      same P_w + P_pv; mix and K optimised (= last column of Table S9, mean 1,082)
  same_vre_invest    same wind + PV investment; the connection is paid on top; mix, size and K optimised
  same_total_invest  same total investment, wind + PV + new connection; mix, size and K optimised
A limit is needed: NAB_v is homogeneous of degree 1 in (P_w, P_pv, K), so for x < NAB_v(C_v*) / CRF_con an
unconstrained separate plant has no finite optimum.

With u = P_w/K, v = P_pv/K, f(u,v) = NAB_v(u, v, 1), D = NAB_h - pi_PSH, T = P_w + P_pv and I = investment of C_h*:
  same_capacity      x* = max_{u,v} [f - (D/T)(u + v)] / CRF
  same_vre_invest    x* = max_{u,v} [f - (D/I)(c_w u + c_pv v)] / CRF
  same_total_invest  x* = max_{u,v} [I f - D (c_w u + c_pv v)] / (D + CRF I)
Each is a concave problem in two variables; no Gurobi is needed.
Output: results/R2_c4_separate_reoptimized.xlsx (summary, by_market, first_mw, hours, checks, notes).
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np                       # noqa: E402
import pandas as pd                      # noqa: E402
from scipy.optimize import minimize      # noqa: E402

from core import config, data, metrics   # noqa: E402

RES = config.RESULTS_DIR
CRF = metrics.crf(0.05, 30)
CW, CP = config.CAPEX_WIND, config.CAPEX_PV
AW, AP = metrics.ANN_WIND + config.FOM_WIND, metrics.ANN_PV + config.FOM_PV
NY = len(config.YEARS)


class Market:
    def __init__(self, md):
        self.w, self.p = md.wind.ravel(), md.pv.ravel()
        self.q = np.where(md.price.ravel() >= 0, md.price.ravel(), 0.0) / NY

    def nab(self, w, p, k=1.0):
        """Six-year mean NAB_v (EUR/yr) without connection cost."""
        return float(self.q @ np.minimum(w * self.w + p * self.p, k)) - AW * w - AP * p

    def best(self, lw, lp, free=(True, True)):
        """max_{u,v >= 0} f(u, v) - lw*u - lp*v on a 1 MW connection; returns value, u, v."""
        cw, cp = AW + lw, AP + lp

        def neg(z):
            a = z[0] * self.w + z[1] * self.p
            m = self.q * (a < 1.0)
            val = self.q @ np.minimum(a, 1.0) - cw * z[0] - cp * z[1]
            return -val / 1e5, -np.array([m @ self.w - cw, m @ self.p - cp]) / 1e5

        bounds = [(0, 60) if f else (0, 0) for f in free]
        runs = []
        for s in ((1, 1), (2, 2), (3, .5), (.5, 4), (1.2, 0), (0, 2)):
            s = [a if f else 0 for a, f in zip(s, free)]
            r = minimize(neg, s, jac=True, bounds=bounds, method="L-BFGS-B", options={"ftol": 1e-14, "gtol": 1e-10})
            r = minimize(lambda z: neg(np.maximum(z * np.array(free), 0))[0], r.x, method="Nelder-Mead",
                         options={"xatol": 1e-6, "fatol": 1e-11})
            runs.append((-r.fun * 1e5, *np.maximum(r.x * np.array(free), 0)))
        return max(runs)


def main():
    h = pd.read_excel(RES / "03_hybrid_design.xlsx", sheet_name="summary").set_index("market")
    v = pd.read_excel(RES / "04_vre_only_design.xlsx", sheet_name="summary").set_index("market")
    old = pd.read_excel(RES / "R2_c4_separate_connection.xlsx", sheet_name="by_market").set_index("market")
    sweep = pd.read_excel(RES / "02_hybrid_sweep.xlsx", sheet_name="points")
    rows, first, hours, checks = [], [], [], []
    for name, md in data.load().items():
        m, r = Market(md), h.loc[name]
        w, p = r.wind_mw, r.pv_mw
        T, I, D = w + p, CW * w + CP * p, r.nab_hybrid - r.pi_psh

        # fixed mix: one free variable, the size of the plant per MW of connection
        ks = np.unique(np.append(np.arange(0.05, T, 0.01), T))
        xs = [(m.nab(w, p, k) - D) / (CRF * k) for k in ks]
        i = int(np.argmax(xs))
        out = {"fixed_mix": (xs[i], w, p, ks[i])}
        val, a, b = m.best(D / T, D / T)
        out["same_capacity"] = (val / CRF, *(np.array([a, b, 1]) * T / (a + b)))
        val, a, b = m.best(D / I * CW, D / I * CP)
        out["same_vre_invest"] = (val / CRF, *(np.array([a, b, 1]) * I / (CW * a + CP * b)))
        x = I * val / (D + CRF * I)                         # same optimal (u, v), other scaling
        out["same_total_invest"] = (x, *(np.array([a, b, 1]) * I / (CW * a + CP * b + x)))
        for case, (x, pw, pp, k) in out.items():
            resid = r.pi_psh + m.nab(pw, pp, k) - x * CRF * k - r.nab_hybrid      # must be 0 at the break-even
            rows.append(dict(market=name, case=case, break_even_keur_per_mw=x / 1e3, connection_mw=k, wind_mw=pw,
                             pv_mw=pp, total_mw=pw + pp, wind_share=pw / (pw + pp),
                             vre_invest_ratio=(CW * pw + CP * pp) / I,
                             total_invest_ratio=(CW * pw + CP * pp + x * k) / I, residual_eur=resid))

        s = sweep[sweep.market == name].set_index(["wind_mw", "pv_mw"]).dnab_hybrid
        d1 = {"wind": s[(1, 0)], "pv": s[(0, 1)]}
        tech = max(d1, key=d1.get)
        same = {t: m.best(d1[t], d1[t], (t == "wind", t == "pv"))[0] / CRF for t in d1}
        cross = max(m.best(d1[tech], d1[tech], f)[0] for f in ((True, False), (False, True))) / CRF
        mix = m.best(d1[tech], d1[tech])[0] / CRF
        first.append(dict(market=name, shared_technology=tech, dnab_wind_keur=d1["wind"] / 1e3,
                          dnab_pv_keur=d1["pv"] / 1e3, same_technology=same[tech] / 1e3,
                          best_single_technology=cross / 1e3, any_mix=mix / 1e3))

        av = w * md.wind + p * md.pv
        hours.append(dict(market=name, hours_available_above_1mw=(av > 1).mean(),
                          hours_above_1mw_and_price_nonnegative=((av > 1) & (md.price >= 0)).mean(),
                          mean_available_mw=av.mean(), surplus_above_1mw_mwh=np.maximum(av - 1, 0).sum() / NY,
                          curtailment_without_psh_mwh=(av - np.where(md.price >= 0, np.minimum(av, 1), 0)).sum() / NY))
        f0, a, b = m.best(0, 0)
        checks.append(dict(market=name, nab_v_reproduced=m.nab(v.wind_mw[name], v.pv_mw[name]) - v.nab_vre_only[name],
                           nab_v_reoptimised_minus_published=f0 - v.nab_vre_only[name],
                           fixed_mix_minus_table_s9=out["fixed_mix"][0] / 1e3 - old.break_even_keur_per_mw[name],
                           unconstrained_limit_keur_per_mw=v.nab_vre_only[name] / CRF / 1e3))

    by = pd.DataFrame(rows)
    order = ["fixed_mix", "same_capacity", "same_vre_invest", "same_total_invest"]
    s = []
    for c in order:
        g = by[by.case == c].set_index("market"); x = g.break_even_keur_per_mw
        s.append(dict(case=c, mean=x.mean(), median=x.median(), min=x.min(), min_market=x.idxmin(), max=x.max(),
                      max_market=x.idxmax(), **{f"sharing_better_at_{c0}": int((x < c0).sum()) for c0 in (100, 200, 300, 500, 1000)},
                      connection_mw=g.connection_mw.mean(), wind_mw=g.wind_mw.mean(), pv_mw=g.pv_mw.mean(),
                      wind_share=g.wind_mw.sum() / g.total_mw.sum(), vre_invest_ratio=g.vre_invest_ratio.mean()))
    notes = pd.DataFrame({"note": [
        "Break-even costs in kEUR per MW of new connection capacity; sharing is better where the new connection costs more.",
        "Connection annuity: CRF 0.065051 (5 %, 30 yr). Shared case = published hybrid design C_h* (results/03), not re-solved.",
        "first_mw: 1 MW of wind or PV behind the existing connection (results/02) against 1 MW on a new connection of optimal size."]})
    path = RES / "R2_c4_separate_reoptimized.xlsx"
    sheets = {"summary": pd.DataFrame(s), "by_market": by, "first_mw": pd.DataFrame(first),
              "hours": pd.DataFrame(hours), "checks": pd.DataFrame(checks), "notes": notes}
    with pd.ExcelWriter(path) as xw:
        for k, t in sheets.items():
            t.to_excel(xw, sheet_name=k, index=False)
    pd.set_option("display.width", 250, "display.max_columns", 40)
    print(sheets["summary"].round(2).T.to_string())
    print(by.pivot(index="market", columns="case", values="break_even_keur_per_mw")[order].round(0).to_string())
    print(sheets["first_mw"].describe().round(1).to_string()); print(sheets["hours"].describe().round(3).to_string())
    print(sheets["checks"].describe().round(4).to_string()); print("max |residual| EUR/yr", by.residual_eur.abs().max())


if __name__ == "__main__":
    main()
