"""Independently optimize wind/PV capacities jointly over 2019--2024.

Based on code/Joint6Y_ContCap/Joint6Y_ContCap.py. Only historical CF/price
inputs enter this design problem; no hybrid result or capacity file is read.
Running this file explicitly solves 28 LPs and writes one Excel workbook.
Importing it does not load data, create a solver model, or write results.
"""
from __future__ import annotations

import importlib.util
import sys
import time
import uuid
from datetime import timedelta
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB
import numpy as np
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

from joint6y_inputs import (
    COUNTRY_NAMES,
    CRF,
    average_daily_price_spread,
    build_country_profiles,
    load_inputs,
    safe_div,
)


# Locate shared paths from this script, independent of the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "code"))
from common.paths import PROJECT_ROOT, MODEL_INPUT_FILE


# ===================== 1) INPUT / DATA LOADING =====================
OUT_DIR = Path(__file__).resolve().parent
PAPER3 = PROJECT_ROOT
DATA_FILE = MODEL_INPUT_FILE
HYBRID_SOURCE = PAPER3 / "code" / "Joint6Y_ContCap" / "Joint6Y_ContCap.py"
REFERENCE_SOURCE = (
    PAPER3 / "code" / "wind\u2013PV-only" / "calculate_curtailment_comparison.py"
)
OUTPUT_FILE = OUT_DIR / "wind_pv_only_joint6y_capacity_optimization.xlsx"
TARGET_YEARS = [2019, 2020, 2021, 2022, 2023, 2024]
coun = (1, 28)
dt = 1.0

# Same design domain and solver time allowance as Joint6Y_ContCap.
WIND_CAPACITY_MIN_MW = 0.0
WIND_CAPACITY_MAX_MW = 6.0
PV_CAPACITY_MIN_MW = 0.0
PV_CAPACITY_MAX_MW = 6.0
P_exp_max = 1.0
TIME_LIMIT_SECONDS = 300


# ===================== 2) ECONOMIC PARAMETERS =====================
discount_rate = 0.05
CAPEX_WIND_EUR_PER_MW, FOM_WIND_EUR_PER_MW_YR, LIFE_WIND_YR = 1.17e6, 17188, 27
CAPEX_PV_EUR_PER_MW, FOM_PV_EUR_PER_MW_YR, LIFE_PV_YR = 0.49e6, 10580, 35
ANN_CAPEX_WIND_PER_MW_YR = CAPEX_WIND_EUR_PER_MW * CRF(discount_rate, LIFE_WIND_YR)
ANN_CAPEX_PV_PER_MW_YR = CAPEX_PV_EUR_PER_MW * CRF(discount_rate, LIFE_PV_YR)


def load_reference_dispatch():
    """Reuse the manuscript's >= 0 rule, without calling its file-reading run().

    The original hybrid script cannot be imported safely: it optimizes at
    module scope. The separate reference module has a main guard. Its pure
    reference_dispatch() takes hourly inputs and the NEW design capacities.
    Suppress bytecode while loading it so its source directory stays untouched.
    """
    if not REFERENCE_SOURCE.is_file():
        raise FileNotFoundError(f"Reference implementation not found: {REFERENCE_SOURCE}")
    spec = importlib.util.spec_from_file_location("_joint6y_reference_dispatch", REFERENCE_SOURCE)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load reference implementation: {REFERENCE_SOURCE}")
    module = importlib.util.module_from_spec(spec)
    previous_bytecode_setting = sys.dont_write_bytecode
    try:
        sys.dont_write_bytecode = True
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous_bytecode_setting
    if module.GRID_MW != P_exp_max or module.EXPECTED_YEARS != TARGET_YEARS:
        raise ValueError("Reference grid limit / target years differ from the capacity model.")
    if set(module.COUNTRIES) != set(COUNTRY_NAMES):
        raise ValueError("Reference and capacity model market sets differ.")
    return module.reference_dispatch


# ===================== 3) JOINT 2019--2024 OPTIMIZATION MODEL =====================
def build_joint_model(country, wind_profile, pv_profile, price):
    """Exact LP reduction of the deterministic wind/PV-only capacity problem.

    For given capacities A_t = CF_w,t*C_w + CF_pv,t*C_pv, physical export is
    min(A_t, 1) at p_t >= 0 and zero at p_t < 0. Positive-price export has a
    strictly positive objective coefficient, so its LP upper bounds bind at
    the largest feasible export. Nonpositive-price hours make zero revenue:
    their dispatch is eliminated from the LP and evaluated exactly by the
    shared reference function afterwards, including maximum zero-price export.
    This avoids an epsilon reward, extra optimization, or binary variables.
    """
    m = gp.Model(f"Wind_PV_Only_Joint6Y_ContCap_{country}_LP")
    m.setParam("OutputFlag", 0)
    m.setParam("TimeLimit", TIME_LIMIT_SECONDS)
    # MIPGap is omitted: all remaining variables and constraints form an LP.
    wind_capacity = m.addVar(
        lb=WIND_CAPACITY_MIN_MW, ub=WIND_CAPACITY_MAX_MW,
        vtype=GRB.CONTINUOUS, name="wind_capacity_mw",
    )
    pv_capacity = m.addVar(
        lb=PV_CAPACITY_MIN_MW, ub=PV_CAPACITY_MAX_MW,
        vtype=GRB.CONTINUOUS, name="pv_capacity_mw",
    )

    # ===================== 4) WIND/PV-ONLY OPERATIONAL CONSTRAINTS =====================
    # One common pair of capacities serves every hour of every year.
    # q_t is an auxiliary revenue-bearing export, not an import/storage flow.
    positive_hours = np.flatnonzero(price > 0).tolist()
    export = m.addVars(
        positive_hours, lb=0.0, ub=P_exp_max,
        vtype=GRB.CONTINUOUS, name="positive_price_export_mw",
    )
    m.addConstrs(
        (export[t] <= float(wind_profile[t]) * wind_capacity
         + float(pv_profile[t]) * pv_capacity for t in positive_hours),
        name="renewable_availability",
    )
    # All hours: curtailment = available - physical export >= 0.
    # Negative hours: physical export = 0; all available power is curtailed.
    # Zero-price hours: physical export = min(available, 1), never forced to zero.
    # These eliminated hours are included in all reported energy quantities.

    # ===================== 5) OBJECTIVE =====================
    annualized_investment = (
        ANN_CAPEX_WIND_PER_MW_YR * wind_capacity
        + ANN_CAPEX_PV_PER_MW_YR * pv_capacity
    )
    annual_om = (
        FOM_WIND_EUR_PER_MW_YR * wind_capacity
        + FOM_PV_EUR_PER_MW_YR * pv_capacity
    )
    market_revenue = gp.quicksum(float(price[t]) * export[t] * dt for t in positive_hours)
    # Preserve the original SUM normalization, not an annual mean objective.
    # Annualization uses technology lifetimes, not the six-year data horizon.
    objective = market_revenue - len(TARGET_YEARS) * (annualized_investment + annual_om)
    m.setObjective(objective, GRB.MAXIMIZE)
    return m, wind_capacity, pv_capacity


SUMMARY_COLUMNS = [
    "Country", "Country code", "Target years", "Number of years", "Total hours",
    "Grid export limit (MW)", "Optimization type",
    "Wind capacity (MW)", "PV capacity (MW)", "Total renewable capacity (MW)",
    "Wind share", "PV share",
    "Wind initial investment (EUR)", "PV initial investment (EUR)",
    "Total wind + PV initial investment (EUR)",
    "Annualized wind investment (EUR/yr)", "Annualized PV investment (EUR/yr)",
    "Annualized investment (EUR/yr)", "Wind fixed O&M (EUR/yr)",
    "PV fixed O&M (EUR/yr)", "Annualized O&M (EUR/yr)",
    "Total annualized wind/PV cost (EUR/yr)", "Electricity revenue (EUR/yr)",
    "Net annualized benefit (EUR/yr)", "Joint optimization objective value (EUR)",
    "Six-year net benefit at returned capacities (EUR)",
    "Dispatch reevaluation minus solver objective (EUR)",
    "Average annual available VRE energy (MWh/yr)",
    "Average annual export energy (MWh/yr)",
    "Average annual VRE curtailment energy (MWh/yr)", "VRE curtailment rate",
    "Export capture price (EUR/MWh_exported)",
    "Availability-based capture value (EUR/MWh_avail)",
    "Average electricity price (EUR/MWh)", "Average daily price spread (EUR/MWh)",
    "Wind capacity at upper bound", "PV capacity at upper bound",
    "Solve time (s)", "Status code", "Status", "Proven optimal",
]
ANNUAL_COLUMNS = [
    "Country", "Country code", "Year", "Hours in year",
    "Wind capacity (MW)", "PV capacity (MW)",
    "Available wind energy in this year (MWh)", "Available PV energy in this year (MWh)",
    "Available VRE energy in this year (MWh)", "Export energy in this year (MWh)",
    "VRE curtailment energy in this year (MWh)", "VRE curtailment rate in this year",
    "Electricity revenue in this year (EUR)",
    "Annualized wind investment (EUR/yr)", "Annualized PV investment (EUR/yr)",
    "Annualized investment (EUR/yr)", "Wind fixed O&M (EUR/yr)",
    "PV fixed O&M (EUR/yr)", "Annualized O&M (EUR/yr)",
    "Total annualized wind/PV cost (EUR/yr)", "Net annualized benefit in this year (EUR/yr)",
    "Export capture price in this year (EUR/MWh_exported)",
    "Average electricity price in this year (EUR/MWh)",
    "Negative-price hours", "Zero-price hours", "Zero-price export energy (MWh)",
    "Status code", "Status", "Proven optimal",
]


# ===================== 6) RESULT EXTRACTION =====================
def solution_status(m):
    names = {
        GRB.OPTIMAL: "Optimal", GRB.INFEASIBLE: "Infeasible",
        GRB.INF_OR_UNBD: "Infeasible or unbounded", GRB.UNBOUNDED: "Unbounded",
        GRB.TIME_LIMIT: "Time limit", GRB.INTERRUPTED: "Interrupted",
        GRB.NUMERIC: "Numerical difficulty", GRB.SUBOPTIMAL: "Suboptimal",
        GRB.ITERATION_LIMIT: "Iteration limit",
    }
    label = names.get(m.Status, f"Solver status {m.Status}")
    if m.Status != GRB.OPTIMAL:
        label += " (feasible candidate; not proven optimal)" if m.SolCount else " (no solution)"
    return {"Status code": m.Status, "Status": label, "Proven optimal": m.Status == GRB.OPTIMAL}


def annual_costs(wind_mw, pv_mw):
    wind_investment = ANN_CAPEX_WIND_PER_MW_YR * wind_mw
    pv_investment = ANN_CAPEX_PV_PER_MW_YR * pv_mw
    wind_om = FOM_WIND_EUR_PER_MW_YR * wind_mw
    pv_om = FOM_PV_EUR_PER_MW_YR * pv_mw
    return {
        "Annualized wind investment (EUR/yr)": wind_investment,
        "Annualized PV investment (EUR/yr)": pv_investment,
        "Annualized investment (EUR/yr)": wind_investment + pv_investment,
        "Wind fixed O&M (EUR/yr)": wind_om,
        "PV fixed O&M (EUR/yr)": pv_om,
        "Annualized O&M (EUR/yr)": wind_om + pv_om,
        "Total annualized wind/PV cost (EUR/yr)": wind_investment + pv_investment + wind_om + pv_om,
    }


def extract_results(country, profiles, m, wind_capacity, pv_capacity, solve_seconds, reference_dispatch):
    wind, pv, price, total_hours, year_slices, yearly_hours = profiles
    status = solution_status(m)
    summary = dict.fromkeys(SUMMARY_COLUMNS, np.nan)
    summary.update({
        "Country": COUNTRY_NAMES[country], "Country code": country,
        "Target years": "2019-2024", "Number of years": len(TARGET_YEARS),
        "Total hours": total_hours, "Grid export limit (MW)": P_exp_max,
        "Optimization type": "Independently optimized wind-PV-only joint continuous-capacity LP",
        "Solve time (s)": solve_seconds, **status,
    })
    annual = []
    for year in TARGET_YEARS:
        row = dict.fromkeys(ANNUAL_COLUMNS, np.nan)
        row.update({
            "Country": COUNTRY_NAMES[country], "Country code": country,
            "Year": year, "Hours in year": yearly_hours[year], **status,
        })
        annual.append(row)
    if not m.SolCount:
        # Keep all 28 market / 168 annual rows; missing results are not zeros.
        return summary, annual

    # Values come only from this market's independent six-year capacity LP.
    wind_mw, pv_mw = float(wind_capacity.X), float(pv_capacity.X)
    feasibility_tol = float(m.Params.FeasibilityTol)
    for label, capacity, lower, upper in (
        ("wind", wind_mw, WIND_CAPACITY_MIN_MW, WIND_CAPACITY_MAX_MW),
        ("PV", pv_mw, PV_CAPACITY_MIN_MW, PV_CAPACITY_MAX_MW),
    ):
        if not np.isfinite(capacity) or capacity < lower - feasibility_tol or capacity > upper + feasibility_tol:
            raise ValueError(f"{country}: invalid returned {label} capacity: {capacity}")
    # Only repair bound violations within solver tolerance, never round MW inputs.
    wind_mw = float(np.clip(wind_mw, WIND_CAPACITY_MIN_MW, WIND_CAPACITY_MAX_MW))
    pv_mw = float(np.clip(pv_mw, PV_CAPACITY_MIN_MW, PV_CAPACITY_MAX_MW))
    available_wind, available_pv, available, export, curtailed = reference_dispatch(
        wind, pv, price, wind_mw, pv_mw,
    )
    costs = annual_costs(wind_mw, pv_mw)
    total_annual_cost = costs["Total annualized wind/PV cost (EUR/yr)"]
    capacity_fields = {"Wind capacity (MW)": wind_mw, "PV capacity (MW)": pv_mw}

    # No annual solves: slice the dispatch at the SAME joint-optimized capacities.
    for row in annual:
        start, end = year_slices[row["Year"]]
        year_price, year_export = price[start:end], export[start:end]
        energy_available = float(np.sum(available[start:end]) * dt)
        energy_export = float(np.sum(year_export) * dt)
        energy_curtailed = float(np.sum(curtailed[start:end]) * dt)
        revenue = float(np.dot(year_price, year_export) * dt)
        row.update({
            **capacity_fields, **costs,
            "Available wind energy in this year (MWh)": float(np.sum(available_wind[start:end]) * dt),
            "Available PV energy in this year (MWh)": float(np.sum(available_pv[start:end]) * dt),
            "Available VRE energy in this year (MWh)": energy_available,
            "Export energy in this year (MWh)": energy_export,
            "VRE curtailment energy in this year (MWh)": energy_curtailed,
            "VRE curtailment rate in this year": safe_div(energy_curtailed, energy_available),
            "Electricity revenue in this year (EUR)": revenue,
            "Net annualized benefit in this year (EUR/yr)": revenue - total_annual_cost,
            "Export capture price in this year (EUR/MWh_exported)": safe_div(revenue, energy_export),
            "Average electricity price in this year (EUR/MWh)": float(np.mean(year_price)),
            "Negative-price hours": int(np.count_nonzero(year_price < 0)),
            "Zero-price hours": int(np.count_nonzero(year_price == 0)),
            "Zero-price export energy (MWh)": float(np.sum(year_export[year_price == 0]) * dt),
        })

    total_benefit = sum(row["Net annualized benefit in this year (EUR/yr)"] for row in annual)
    total_revenue = sum(row["Electricity revenue in this year (EUR)"] for row in annual)
    total_available = float(np.sum(available) * dt)
    total_export = float(np.sum(export) * dt)
    total_curtailed = float(np.sum(curtailed) * dt)
    solver_objective = float(m.ObjVal)
    objective_difference = total_benefit - solver_objective
    # A stopped LP can have slack exports. The deterministic feasible dispatch
    # may then improve its incumbent objective; report both values distinctly.
    # For an optimum they must agree within accumulated solver tolerances.
    objective_tolerance = (
        1e-6 * max(1.0, abs(total_benefit), abs(solver_objective))
        + 3.0 * feasibility_tol * float(np.sum(np.maximum(price, 0.0))) * dt
    )
    if m.Status == GRB.OPTIMAL and abs(objective_difference) > objective_tolerance:
        raise ValueError(f"{country}: reference dispatch and optimal LP objective differ by {objective_difference} EUR")
    total_capacity = wind_mw + pv_mw
    wind_initial = CAPEX_WIND_EUR_PER_MW * wind_mw
    pv_initial = CAPEX_PV_EUR_PER_MW * pv_mw
    summary.update({
        **capacity_fields, **costs,
        "Total renewable capacity (MW)": total_capacity,
        "Wind share": safe_div(wind_mw, total_capacity), "PV share": safe_div(pv_mw, total_capacity),
        "Wind initial investment (EUR)": wind_initial, "PV initial investment (EUR)": pv_initial,
        "Total wind + PV initial investment (EUR)": wind_initial + pv_initial,
        "Electricity revenue (EUR/yr)": total_revenue / len(TARGET_YEARS),
        "Net annualized benefit (EUR/yr)": total_benefit / len(TARGET_YEARS),
        "Joint optimization objective value (EUR)": solver_objective,
        "Six-year net benefit at returned capacities (EUR)": total_benefit,
        "Dispatch reevaluation minus solver objective (EUR)": objective_difference,
        "Average annual available VRE energy (MWh/yr)": total_available / len(TARGET_YEARS),
        "Average annual export energy (MWh/yr)": total_export / len(TARGET_YEARS),
        "Average annual VRE curtailment energy (MWh/yr)": total_curtailed / len(TARGET_YEARS),
        # Match hybrid Summary: ratios use six-year totals, not mean annual ratios.
        "VRE curtailment rate": safe_div(total_curtailed, total_available),
        "Export capture price (EUR/MWh_exported)": safe_div(total_revenue, total_export),
        "Availability-based capture value (EUR/MWh_avail)": safe_div(total_revenue, total_available),
        "Average electricity price (EUR/MWh)": float(np.mean(price)),
        "Average daily price spread (EUR/MWh)": average_daily_price_spread(price, country),
        "Wind capacity at upper bound": abs(wind_mw - WIND_CAPACITY_MAX_MW) <= feasibility_tol,
        "PV capacity at upper bound": abs(pv_mw - PV_CAPACITY_MAX_MW) <= feasibility_tol,
    })
    return summary, annual


# ===================== 7) EXCEL EXPORT =====================
def model_parameter_rows():
    """Record assumptions and the operational convention alongside the results."""
    rows = [
        ("Design", "Independent wind/PV-only capacities, jointly optimized across 2019-2024"),
        ("Historical input", str(DATA_FILE)),
        ("Hybrid code used for assumptions (not imported)", str(HYBRID_SOURCE)),
        ("Shared operational function", str(REFERENCE_SOURCE) + " :: reference_dispatch"),
        ("Market count", len(COUNTRY_NAMES)), ("Years", "2019-2024"),
        ("Time step (h)", dt), ("Source hours per year", 8760),
        ("Leap-day handling", "Preserve source columns; February 29 is already omitted; no resampling"),
        ("Grid export limit (MW)", P_exp_max),
        ("Capacity unit", "MW per shared 1 MW grid connection"),
        ("Wind capacity minimum (MW)", WIND_CAPACITY_MIN_MW),
        ("Wind capacity maximum (MW)", WIND_CAPACITY_MAX_MW),
        ("PV capacity minimum (MW)", PV_CAPACITY_MIN_MW),
        ("PV capacity maximum (MW)", PV_CAPACITY_MAX_MW),
        ("Wind CAPEX (EUR/MW)", CAPEX_WIND_EUR_PER_MW),
        ("PV CAPEX (EUR/MW)", CAPEX_PV_EUR_PER_MW),
        ("Wind fixed O&M (EUR/MW/yr)", FOM_WIND_EUR_PER_MW_YR),
        ("PV fixed O&M (EUR/MW/yr)", FOM_PV_EUR_PER_MW_YR),
        ("Wind lifetime (yr)", LIFE_WIND_YR), ("PV lifetime (yr)", LIFE_PV_YR),
        ("Discount rate", discount_rate),
        ("Wind CRF", CRF(discount_rate, LIFE_WIND_YR)), ("PV CRF", CRF(discount_rate, LIFE_PV_YR)),
        ("Annualized wind CAPEX (EUR/MW/yr)", ANN_CAPEX_WIND_PER_MW_YR),
        ("Annualized PV CAPEX (EUR/MW/yr)", ANN_CAPEX_PV_PER_MW_YR),
        ("Joint objective", "Sum of six annual export revenues minus 6*(annualized wind/PV CAPEX + fixed O&M)"),
        ("Annual NAB", "Annual export revenue minus annualized wind/PV CAPEX minus fixed O&M"),
        ("Mean annual NAB", "Arithmetic mean of six annual NAB values; optimal joint objective / 6 within solver tolerance"),
        ("Annual cost treatment", "Same annual cost deducted once in each year; no additional year discounting or hour weighting"),
        ("Physical export rule", "Price >= 0: min(available wind + PV, 1 MW); price < 0: zero export"),
        ("Zero-price hours in the LP", "Eliminated from revenue optimization; maximum feasible export evaluated by the shared reference function"),
        ("Curtailment", "Available renewable generation minus physical export, including all negative-price generation"),
        ("Storage and grid imports", "None; no related variables, constraints, costs, revenues, or regularization"),
        ("Reference convention difference", "Hybrid internal legacy reference uses price > 0; manuscript external reference and this model use price >= 0"),
        ("Summary ratios", "Six-year totals are divided, not yearly ratios averaged"),
        ("Zero denominators", "Undefined shares, curtailment rates, and capture prices are blank (NaN), not zero"),
        ("Country identifiers", "Country is the English name; Country code matches the original hybrid Country field"),
        ("Solver", "Gurobi continuous LP; OutputFlag=0; default LP tolerances; no MIPGap or secondary objective"),
        ("Time limit per market (s)", TIME_LIMIT_SECONDS),
        ("Solver objective column", "Actual Gurobi ObjVal; may differ from feasible dispatch reevaluation if stopped before optimality"),
        ("Proven optimal", "True only for Gurobi OPTIMAL; other feasible rows are candidates, missing solutions remain blank"),
    ]
    return pd.DataFrame(rows, columns=["Parameter", "Value / definition"])


def write_excel(summary_rows, annual_rows):
    # Same pandas/openpyxl export engine as the original, with requested row layout.
    frames = {
        "Summary": pd.DataFrame(summary_rows, columns=SUMMARY_COLUMNS),
        "Annual_results": pd.DataFrame(annual_rows, columns=ANNUAL_COLUMNS),
        "Model_parameters": model_parameter_rows(),
    }
    # Stage in the output directory, then replace only this program's workbook.
    stage = OUT_DIR / f".wind_pv_only_{uuid.uuid4().hex}.xlsx"
    try:
        with pd.ExcelWriter(stage, engine="openpyxl", mode="w") as writer:
            for name, frame in frames.items():
                frame.to_excel(writer, sheet_name=name, index=False, na_rep="")
                sheet = writer.sheets[name]
                sheet.freeze_panes = "C2" if name != "Model_parameters" else "B2"
                sheet.auto_filter.ref = sheet.dimensions
                sheet.sheet_view.showGridLines = False
                sheet.row_dimensions[1].height = 62
                for column in sheet.iter_cols():
                    header = str(column[0].value)
                    width = 24 if name != "Model_parameters" else (54 if column[0].column == 1 else 110)
                    sheet.column_dimensions[column[0].column_letter].width = width
                    column[0].font = Font(bold=True, color="FFFFFF")
                    column[0].fill = PatternFill("solid", fgColor="294454")
                    column[0].alignment = Alignment(wrap_text=True, vertical="center")
                    for cell in column[1:]:
                        cell.alignment = Alignment(vertical="top", wrap_text=isinstance(cell.value, str))
                        if isinstance(cell.value, (float, int)) and not isinstance(cell.value, bool):
                            if "share" in header.lower() or "curtailment rate" in header.lower():
                                cell.number_format = "0.00%"
                            elif "capacity" in header.lower() and "(MW)" in header:
                                cell.number_format = "0.000000000"
                            elif header in {"Year", "Number of years", "Total hours", "Hours in year", "Status code", "Negative-price hours", "Zero-price hours"}:
                                cell.number_format = "0"
                            else:
                                cell.number_format = "#,##0.00"
                if name == "Model_parameters":
                    for row in range(2, sheet.max_row + 1):
                        sheet.row_dimensions[row].height = 34
        stage.replace(OUTPUT_FILE)
    finally:
        if stage.exists():
            stage.unlink()


def main():
    started = time.perf_counter()
    reference_dispatch = load_reference_dispatch()
    print(f"Loading unchanged historical input: {DATA_FILE}", flush=True)
    yearly_data, countries = load_inputs(DATA_FILE, TARGET_YEARS, coun)
    summary_rows, annual_rows = [], []
    for index, country in enumerate(countries, 1):
        print(f"\nProcessing market {index}/{len(countries)}: {country}", flush=True)
        profiles = build_country_profiles(country, yearly_data, TARGET_YEARS)
        wind, pv, price, total_hours, _, yearly_hours = profiles
        print(f"  [Data] Joint hours={total_hours}; annual hours={yearly_hours}", flush=True)
        m, wind_capacity, pv_capacity = build_joint_model(country, wind, pv, price)
        try:
            solve_started = time.perf_counter()
            m.optimize()
            solve_seconds = time.perf_counter() - solve_started
            summary, annual = extract_results(
                country, profiles, m, wind_capacity, pv_capacity, solve_seconds, reference_dispatch,
            )
            summary_rows.append(summary)
            annual_rows.extend(annual)
            print(
                f"  {summary['Status']}; Wind={summary['Wind capacity (MW)']:.6f} MW; "
                f"PV={summary['PV capacity (MW)']:.6f} MW; "
                f"mean annual NAB={summary['Net annualized benefit (EUR/yr)']:.2f} EUR/yr",
                flush=True,
            )
        finally:
            m.dispose()
    write_excel(summary_rows, annual_rows)
    optimal_count = sum(bool(row["Proven optimal"]) for row in summary_rows)
    print(f"\nProven optimal: {optimal_count}/{len(countries)} markets.", flush=True)
    print(f"Results saved to: {OUTPUT_FILE}", flush=True)
    print(f"Runtime: {timedelta(seconds=int(time.perf_counter() - started))}", flush=True)


if __name__ == "__main__":
    main()
