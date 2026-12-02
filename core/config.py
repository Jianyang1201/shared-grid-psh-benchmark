"""Single source of model parameters, market lists and repository paths."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "data.xlsx"
RESULTS_DIR = ROOT / "results"
CACHE_DIR = ROOT / "data" / "cache"
FIGURES_DIR = ROOT / "figures"                  # PDF + PNG figures and Table E1 (plotting/)
EXTERNAL_DIR = ROOT / "data" / "external"       # optional: Fig. 2b schematic (fig2_b.pdf, not distributed)
SHP_FILE = ROOT / "data" / "shp" / "ne_10m_admin_0_countries.shp"   # Natural Earth boundaries

YEARS = (2019, 2020, 2021, 2022, 2023, 2024)
HOURS_PER_YEAR = 8760          # 29 February is already removed in data.xlsx
DT_H = 1.0

MARKETS = ("AT", "BE", "BG", "CH", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU",
           "IE", "IT", "LT", "LU", "LV", "NL", "NO", "PL", "PT", "RO", "SE", "SI", "SK", "UK")
MARKET_NAMES = dict(zip(MARKETS, (
    "Austria", "Belgium", "Bulgaria", "Switzerland", "Czechia", "Germany", "Denmark", "Estonia",
    "Spain", "Finland", "France", "Greece", "Croatia", "Hungary", "Ireland", "Italy", "Lithuania",
    "Luxembourg", "Latvia", "Netherlands", "Norway", "Poland", "Portugal", "Romania", "Sweden",
    "Slovenia", "Slovakia", "United Kingdom")))
# Medoids of k=4 average-linkage clusters of top4-bottom4 daily spreads (Supplementary Fig. S2),
# in the row-major panel order of Fig. 5.
REPRESENTATIVE_MARKETS = ("ES", "CZ", "UK", "IE")

# Existing PSH plant, normalised to 1 MW. Round-trip losses are applied on pumping.
PSH_GEN_MW = 1.0
PSH_PUMP_MW = 1.0
PSH_ETA_RT = 0.75
PSH_DURATION_H = 8.0

# Shared grid connection of the existing plant.
GRID_EXPORT_MW = 1.0
GRID_IMPORT_MW = 1.0

# Economics (EUR, MW, years). PSH capital cost is sunk: only its fixed O&M is counted.
DISCOUNT_RATE = 0.05
CAPEX_WIND = 1.17e6
FOM_WIND = 17188.0
LIFE_WIND = 27
CAPEX_PV = 0.49e6
FOM_PV = 10580.0
LIFE_PV = 35
FOM_PSH = 8507.0
LIFE_PSH = 50

# Wind/PV capacity bounds (MW per 1 MW connection) and the Fig. 5 sweep grid.
CAP_MAX_MW = 6.0
SWEEP_MW = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0)

# Small throughput regularisation on PSH generation and pumping (EUR/MWh).
# It is part of the solver objective only; reported economics exclude it.
THROUGHPUT_PENALTY = 0.01

# Gurobi settings retained from the original programs (Threads was never set).
GUROBI_PARAMS = {"OutputFlag": 0, "MIPGap": 0.01, "TimeLimit": 300}

# Sensitivities.
GRID_USE_CHARGES = (0.0, 2.5, 5.0, 7.5, 10.0, 12.5)   # EUR/MWh on pumping-side purchases
STORAGE_DURATIONS_H = tuple(float(h) for h in range(4, 13))
