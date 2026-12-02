"""Checks of the pumping price, grid imports and behaviour at negative prices (statements in the Highlights).

Reads only saved results, no solver:
  hybrid      results/03_hybrid_design/hourly/{market}.parquet (price, available, vre_used, curtailment, pg, pp, grid)
  standalone  results/06_connection_utilisation/hourly/{market}.parquet (case == "standalone", net_exchange_mw),
              joined with the hybrid file on (year, hour) for the price
Per market (2019-2024 pooled, energy-weighted):
  neg_hours_share                      share of hours with price < 0
  hybrid pumping price split           all pumping / grid-imported part (= cash price paid) / onsite wind-PV part
  hybrid imports at negative prices    share of import energy bought at price < 0
  negative-price behaviour             hours with price < 0 and export (expect 0), and with import while own
                                       wind/PV is used (expect 0); hours with import and curtailment at once
  standalone                           pumping price and share of import energy at price < 0
The net exchange is one variable per hour (grid = used + pg - pp), so import and export in the same hour
are impossible by construction; exp_and_pump_hours only counts hours in which onsite wind/PV both feeds the
pump and is exported (allowed, behind the connection).
Output: results/08_negative_price_check.xlsx (by_market, summary)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from core import config, io   # noqa: E402

EPS = 1e-6


def wavg(value, weight):
    w = weight.sum()
    return float((value * weight).sum() / w) if w > EPS else np.nan


def market_row(market):
    h = io.read_hourly("03_hybrid_design", market)
    p = h.price.to_numpy()
    pp, used, curt = h.pp_mw.to_numpy(), h.vre_used_mw.to_numpy(), h.curtailment_mw.to_numpy()
    g = h.grid_mw.to_numpy()
    imp, exp = np.maximum(-g, 0.0), np.maximum(g, 0.0)
    onsite = pp - imp                                   # pumping supplied behind the connection
    neg = p < 0
    s = io.read_hourly("06_connection_utilisation", market)
    s = s[s.case == "standalone"].merge(h[["year", "hour", "price"]], on=["year", "hour"], how="left")
    if s.price.isna().any() or len(s) != len(h):
        raise ValueError(f"{market}: standalone hours do not match hybrid hours")
    s_imp = np.maximum(-s.net_exchange_mw.to_numpy(), 0.0)
    sp = s.price.to_numpy()
    return {
        "market": market,
        "neg_hours_share": float(neg.mean()),
        "hyb_pumping_mwh": float(pp.sum()),
        "hyb_import_share_of_pumping": float(imp.sum() / pp.sum()),
        "hyb_pumping_price_all": wavg(p, pp),
        "hyb_pumping_price_grid": wavg(p, imp),
        "hyb_pumping_price_onsite": wavg(p, onsite),
        "hyb_import_share_at_neg": float(imp[neg].sum() / imp.sum()) if imp.sum() > EPS else np.nan,
        "hyb_pumping_share_at_neg": float(pp[neg].sum() / pp.sum()),
        "hyb_neg_hours_with_export": int((neg & (exp > EPS)).sum()),
        "hyb_neg_hours_import_while_using_own": int((neg & (imp > EPS) & (used > EPS)).sum()),
        "hyb_hours_import_and_curtail": int(((imp > EPS) & (curt > EPS)).sum()),
        "hyb_hours_import_and_curtail_neg": int((neg & (imp > EPS) & (curt > EPS)).sum()),
        "hyb_curtailed_mwh_share_at_neg": float(curt[neg].sum() / curt.sum()) if curt.sum() > EPS else np.nan,
        "hyb_exp_and_pump_hours": int(((exp > EPS) & (pp > EPS)).sum()),
        "hyb_export_share_at_neg": float(exp[neg].sum() / exp.sum()),
        "hyb_export_mwh_at_neg": float(exp[neg].sum()),
        "hyb_neg_export_price_mean": wavg(p[neg], exp[neg]),
        "hyb_neg_export_price_min": float(p[neg & (exp > EPS)].min()) if (neg & (exp > EPS)).any() else np.nan,
        "hyb_neg_export_from_pg_mwh": float(np.minimum(h.pg_mw.to_numpy(), exp)[neg].sum()),
        "hyb_neg_export_hours_last_day": int((neg & (exp > EPS) & (h.hour.to_numpy() > 8760 - 24)).sum()),
        "hyb_hours_import_and_curtail_zero": int(((p == 0) & (imp > EPS) & (curt > EPS)).sum()),
        "hyb_hours_import_and_curtail_pos": int(((p > 0) & (imp > EPS) & (curt > EPS)).sum()),
        "sa_pumping_price": wavg(sp, s_imp),
        "sa_import_share_at_neg": float(s_imp[sp < 0].sum() / s_imp.sum()),
    }


def main():
    rows = pd.DataFrame([market_row(m) for m in config.MARKETS])
    num = rows.drop(columns="market")
    summary = pd.DataFrame({"mean_of_markets": num.mean(), "median": num.median(), "min": num.min(),
                            "min_market": [rows.market[num[c].idxmin()] for c in num],
                            "max": num.max(), "max_market": [rows.market[num[c].idxmax()] for c in num]})
    summary.index.name = "indicator"
    out = io.step_dir("08_negative_price_check").with_suffix(".xlsx")
    with pd.ExcelWriter(out) as w:
        rows.to_excel(w, sheet_name="by_market", index=False)
        summary.to_excel(w, sheet_name="summary")
    print(summary.round(3).to_string())
    print("written", out)


if __name__ == "__main__":
    main()
