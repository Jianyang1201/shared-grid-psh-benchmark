"""Wind and PV costs +20 % (investment and fixed O&M) at the published capacities: gain G per market (Section S4.7)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np    # noqa: E402
import pandas as pd   # noqa: E402

from core import config   # noqa: E402

h = pd.read_excel(config.RESULTS_DIR / "03_hybrid_design.xlsx", sheet_name="summary").set_index("market")
v = pd.read_excel(config.RESULTS_DIR / "04_vre_only_design.xlsx", sheet_name="summary").set_index("market")
nab_h = h.nab_hybrid - 0.2 * (h.annualized_capex_vre + h.fom_vre)
nab_v = v.nab_vre_only - 0.2 * (v.annualized_capex_vre + v.fom_vre)
g = (nab_h - np.maximum(h.pi_psh, nab_v)) / 1e3
print(g.round(1).to_string())
print(f"mean G {g.mean():.1f} kEUR/yr, G > 0 in {(g > 0).sum()} of {len(g)} markets, lowest {g.idxmin()} {g.min():.1f}")
