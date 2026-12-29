"""Gain G at storage durations of 4-12 h with wind/PV capacities fixed at C_h* (post-processing, no solver).

G = NAB_h(d) - max(pi_PSH(d), NAB_v), 2019-2024 means per market. NAB_h and pi_PSH at each duration come from
sensitivity/storage_duration.py; NAB_v has no storage and is the run/04 value at every duration.
Input: results/sensitivity_storage_duration.xlsx (summary), results/04_vre_only_design.xlsx (summary).
Output: results/R2_c6_storage_duration_G.xlsx (summary, by_market, notes).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd   # noqa: E402

from core import config, io   # noqa: E402


def main():
    d = pd.read_excel(config.RESULTS_DIR / "sensitivity_storage_duration.xlsx", sheet_name="summary")
    v = pd.read_excel(config.RESULTS_DIR / "04_vre_only_design.xlsx", sheet_name="summary").set_index("market")
    t = d[["market", "duration_h"]].copy()
    t["nab_hybrid_keur"], t["pi_psh_keur"] = d.nab_hybrid / 1e3, d.pi_psh / 1e3
    t["nab_vre_only_keur"] = d.market.map(v.nab_vre_only) / 1e3
    t["G_keur"] = t.nab_hybrid_keur - t[["pi_psh_keur", "nab_vre_only_keur"]].max(axis=1)
    summary = t.groupby("duration_h", as_index=False).agg(
        mean_G_keur=("G_keur", "mean"), min_G_keur=("G_keur", "min"),
        markets_G_positive=("G_keur", lambda x: int((x > 0).sum())))
    notes = pd.DataFrame({"note": [
        "Post-processing of sensitivity_storage_duration.xlsx (summary) and 04_vre_only_design.xlsx (summary); no new optimisation.",
        "Wind/PV capacities fixed at C_h*; G = nab_hybrid - max(pi_psh, nab_vre_only), 2019-2024 means, kEUR/yr."]})
    io.write_xlsx(config.RESULTS_DIR / "R2_c6_storage_duration_G.xlsx", {"summary": summary, "by_market": t, "notes": notes})
    print(summary.round(1).to_string(index=False))


if __name__ == "__main__":
    main()
