"""Staleness spot check: recompute one market with the current code and compare with the saved parts.

For each optimisation step a small, representative subset is solved again (no files are written)
and compared column by column with results/<step>/parts. "same" means max relative difference
< 1e-6; "within MIP gap" means < 2 %; anything larger means the saved results are stale.
Usage: python tools/spot_check_results.py [MARKET]   (default AT; about 2 minutes)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from core import cases, config, data, io, metrics, model   # noqa: E402


def compare(label, new, old, keys):
    """Max relative difference over the shared numeric columns of two tables matched on keys."""
    new, old = new.reset_index(drop=True), old.reset_index(drop=True)
    m = new.merge(old, on=keys, suffixes=("_new", "_old"), validate="1:1")
    if len(m) != len(new):
        return label, len(new), np.nan, "rows do not match"
    cols = [c for c in new.columns if c not in keys and c in old.columns and pd.api.types.is_numeric_dtype(new[c])]
    worst, worst_col = 0.0, ""
    for c in cols:
        a, b = m[f"{c}_new"].to_numpy(float), m[f"{c}_old"].to_numpy(float)
        scale = np.maximum(np.abs(b), np.nanmax(np.abs(b)) * 1e-3 + 1e-9)
        rel = np.nanmax(np.abs(a - b) / scale) if len(a) else 0.0
        if rel > worst:
            worst, worst_col = float(rel), c
    verdict = "same" if worst < 1e-6 else "within MIP gap" if worst < 0.02 else "STALE"
    return label, len(cols), worst, f"{verdict} (worst column: {worst_col or '-'})"


def main():
    market = sys.argv[1] if len(sys.argv) > 1 else "AT"
    md = data.load()[market]
    part = lambda step, table: pd.read_parquet(io._part(step, table, market))   # noqa: E731
    rows = []

    t, _ = cases.standalone(md)
    t["daily_spread_top4_bottom4"] = [metrics.daily_spread(p, "top4_bottom4") for p in md.price]
    rows.append(compare("01 standalone (annual)", t, part("01_standalone_psh", "annual"), ["market", "year"]))
    pi = t[["market", "year", "pi_psh"]]

    t, d = cases.hybrid(md)
    t = cases.add_incremental(t, pi)
    rows.append(compare("03 hybrid design (annual)", t, part("03_hybrid_design", "annual"), ["market", "year"]))
    w, s = d.wind_mw, d.pv_mw

    t, _ = cases.vre_only(md)
    rows.append(compare("04 wind-PV-only design (annual)", t, part("04_vre_only_design", "annual"), ["market", "year"]))

    old = part("02_hybrid_sweep", "annual")
    new = []
    for gw, gs in ((0.0, 0.0), (2.0, 3.0)):
        t, _ = cases.hybrid(md, gw, gs)
        new.append(t)
    new = cases.add_incremental(pd.concat(new, ignore_index=True).assign(), pi)
    old = old[old.set_index(["wind_mw", "pv_mw"]).index.isin([(0.0, 0.0), (2.0, 3.0)])]
    rows.append(compare("02 sweep, points (0,0) and (2,3) (annual)", new.drop(columns="pi_psh"),
                        old.drop(columns=["pi_psh", "dnab_hybrid"]), ["market", "year", "wind_mw", "pv_mw"]))

    h = io.read_hourly("03_hybrid_design", market)
    a = lambda col: h[col].to_numpy().reshape(md.price.shape)   # noqa: E731
    disp = model.Dispatch(w, s, True, config.PSH_DURATION_H, a("available_mw"), a("vre_used_mw"), a("pg_mw"), a("pp_mw"),
                          a("soc_mwh"))
    _, ref = cases.vre_only(md, w, s)
    shares = metrics.pumping_sources(disp, ref.curtailment).assign(market=market, year=list(md.years))
    rows.append(compare("05 pumping-source shares (annual)", shares[["market", "year", "share_grid",
                        "share_otherwise_curtailed", "share_otherwise_exportable"]], part("05_mechanism", "annual"),
                        ["market", "year"]))

    t, _ = cases.standalone(md, pump_charge=5.0)
    t.insert(1, "grid_use_charge", 5.0)
    old = part("sensitivity_grid_use_charge", "annual")
    rows.append(compare("grid-use charge 5 EUR/MWh (annual)", t, old[old.grid_use_charge == 5.0],
                        ["market", "grid_use_charge", "year"]))

    sa, _ = cases.standalone(md, duration_h=6)
    old = part("sensitivity_storage_duration", "annual")
    old = old[old.duration_h == 6]
    new = pd.DataFrame({"market": market, "year": list(md.years), "m_psh": sa.psh_margin, "pi_psh": sa.pi_psh})
    rows.append(compare("storage duration 6 h, standalone (annual)", new, old[["market", "year", "m_psh", "pi_psh"]],
                        ["market", "year"]))

    t, d = cases.hybrid(md.select_years([2019]))
    old = part("sensitivity_design_window", "designs")
    old = old[old.design.astype(str) == "2019"]
    new = pd.DataFrame({"market": [market], "wind_mw": [d.wind_mw], "pv_mw": [d.pv_mw], "nab_in_sample": [t.nab_hybrid[0]]})
    rows.append(compare("design window, 2019 design", new, old[["market", "wind_mw", "pv_mw", "nab_in_sample"]], ["market"]))

    out = pd.DataFrame(rows, columns=["check", "columns", "max_rel_diff", "verdict"])
    pd.set_option("display.width", 200)
    print(f"Spot check for {market}\n{out.to_string(index=False)}")


if __name__ == "__main__":
    main()
