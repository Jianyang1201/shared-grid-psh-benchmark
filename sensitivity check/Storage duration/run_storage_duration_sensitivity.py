#!/usr/bin/env python
"""PSH storage-duration sensitivity for Fig. 10.

This script is intentionally independent from ``Joint6Y_Sweep`` and
``Joint6Y_ContCap``. It reuses the same data parsing, dispatch formulation, and
PSH arbitrage metric definitions, but writes all outputs into this folder.
"""

from __future__ import annotations

import datetime as _dt
import time
from pathlib import Path

import gurobipy as gp
from gurobipy import GRB
import numpy as np
import pandas as pd
from openpyxl import load_workbook

import sys

# Locate shared paths from this script, independent of the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "code"))
from common.paths import PROJECT_ROOT, MODEL_INPUT_FILE, JOINT6Y_SUMMARY


BASE_DIR = PROJECT_ROOT
DATA_FILE = MODEL_INPUT_FILE
OPTIMIZED_CAPACITY_FILE = JOINT6Y_SUMMARY
OUTPUT_DIR = BASE_DIR / "sensitivity check" / "Storage duration"

TARGET_YEARS = [2019, 2020, 2021, 2022, 2023, 2024]
COUNTRY_RANGE = (1, 28)
STORAGE_DURATIONS_H = list(range(4, 13))
SCENARIOS = ("standalone_PSH", "optimized_wind_PV_configuration")

TIME_LIMIT_SECONDS = 300
MIP_GAP = 0.01
DT_H = 1.0

P_G_MAX_MW = 1.0
P_P_MAX_MW = 1.0
ETA_RT = 0.75
P_EXP_MAX_MW = 1.0
P_IMP_MAX_MW = 1.0

DISCOUNT_RATE = 0.05
CAPEX_WIND_EUR_PER_MW, FOM_WIND_EUR_PER_MW_YR, LIFE_WIND_YR = 1.17e6, 17188, 27
CAPEX_PV_EUR_PER_MW, FOM_PV_EUR_PER_MW_YR, LIFE_PV_YR = 0.49e6, 10580, 35
CAPEX_PSH_EUR_PER_MW, FOM_PSH_EUR_PER_MW_YR, LIFE_PSH_YR = 0.0, 8507, 50

VALUE_METRIC = "Current-case PSH annual net arbitrage profit (EUR/yr)"
STANDALONE_VALUE_METRIC = "Standalone PSH annual net arbitrage profit (EUR/yr)"
FIG10_VALUE_METRIC = "PSH-enabled gross market value uplift (EUR/yr)"
TARGET_YEARS_LABEL = f"{TARGET_YEARS[0]}-{TARGET_YEARS[-1]}"


def crf(i: float, n: int) -> float:
    if i == 0:
        return 1 / n
    return (i * (1 + i) ** n) / ((1 + i) ** n - 1)


ANN_CAPEX_WIND_PER_MW_YR = CAPEX_WIND_EUR_PER_MW * crf(DISCOUNT_RATE, LIFE_WIND_YR)
ANN_CAPEX_PV_PER_MW_YR = CAPEX_PV_EUR_PER_MW * crf(DISCOUNT_RATE, LIFE_PV_YR)
ANN_CAPEX_PSH_PER_MW_YR = CAPEX_PSH_EUR_PER_MW * crf(DISCOUNT_RATE, LIFE_PSH_YR)


def safe_div(numerator: float, denominator: float) -> float:
    if denominator is None or abs(denominator) < 1e-12:
        return np.nan
    return float(numerator) / float(denominator)


def average_daily_price_spread(price_series: np.ndarray) -> float:
    if len(price_series) < 24:
        return np.nan
    full_days = len(price_series) // 24
    daily_price = price_series[: full_days * 24].reshape(full_days, 24)
    return float(np.mean(np.max(daily_price, axis=1) - np.min(daily_price, axis=1)))


def extract_year_sheet_profile(year_df: pd.DataFrame, data_type: str, year: str) -> pd.DataFrame:
    row_prefix = {"wind": "Wind", "pv": "PV", "price": "Price"}[data_type]
    prefix = f"{row_prefix}_"
    labels = year_df.iloc[:, 0].astype(str).str.strip()
    matching_rows = labels.str.lower().str.startswith(prefix.lower())
    profile_df = year_df.loc[matching_rows].copy()
    if profile_df.empty:
        raise ValueError(f"Missing rows with prefix '{prefix}' in Excel sheet '{year}'.")

    normalized_countries = labels.loc[matching_rows].str[len(prefix) :].str.strip()
    if normalized_countries.empty or normalized_countries.eq("").any():
        raise ValueError(f"Invalid country labels with prefix '{prefix}' in Excel sheet '{year}'.")
    if normalized_countries.duplicated().any():
        duplicates = normalized_countries[normalized_countries.duplicated()].tolist()
        raise ValueError(f"Duplicate country labels with prefix '{prefix}' in Excel sheet '{year}': {duplicates}")

    profile_df.iloc[:, 0] = normalized_countries.to_numpy()
    return profile_df.reset_index(drop=True)


def load_target_year_data(data_file: Path, target_years: list[int]) -> dict[int, dict[str, pd.DataFrame]]:
    xls = pd.ExcelFile(data_file)
    missing_sheets = [str(year) for year in target_years if str(year) not in xls.sheet_names]
    if missing_sheets:
        raise ValueError(f"Missing required Excel sheets: {missing_sheets}")

    year_data: dict[int, dict[str, pd.DataFrame]] = {}
    for year in target_years:
        sheet_name = str(year)
        year_df = pd.read_excel(xls, sheet_name=sheet_name, header=0)
        year_data[year] = {
            "wind": extract_year_sheet_profile(year_df, "wind", sheet_name),
            "pv": extract_year_sheet_profile(year_df, "pv", sheet_name),
            "price": extract_year_sheet_profile(year_df, "price", sheet_name),
        }
    return year_data


def get_country_hourly_series(df: pd.DataFrame, country: str, sheet_name: str) -> np.ndarray:
    country_key = str(country).strip()
    country_col = df.iloc[:, 0].astype(str).str.strip().to_numpy()
    matches = np.flatnonzero(country_col == country_key)
    if len(matches) == 0:
        raise ValueError(f"Country '{country}' is missing in sheet '{sheet_name}'.")
    if len(matches) > 1:
        raise ValueError(f"Country '{country}' appears multiple times in sheet '{sheet_name}'.")
    row = pd.to_numeric(df.iloc[int(matches[0]), 1:], errors="coerce")
    if row.isna().any():
        bad = row.index[row.isna()].astype(str).tolist()[:5]
        raise ValueError(f"Missing/non-numeric hourly data for '{country}' in '{sheet_name}': {bad}")
    return row.astype(float).to_numpy()


def get_year_data(country: str, year_data: dict[int, dict[str, pd.DataFrame]], year: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    wind_series = get_country_hourly_series(year_data[year]["wind"], country, f"wind{year}")
    solar_series = get_country_hourly_series(year_data[year]["pv"], country, f"pv{year}")
    price_series = get_country_hourly_series(year_data[year]["price"], country, f"price{year}")
    lengths = {f"wind{year}": len(wind_series), f"pv{year}": len(solar_series), f"price{year}": len(price_series)}
    if len(set(lengths.values())) != 1:
        raise ValueError(f"Hourly length mismatch for country '{country}', year {year}: {lengths}")
    return wind_series, solar_series, price_series


def load_countries(year_data: dict[int, dict[str, pd.DataFrame]]) -> list[str]:
    start, end = COUNTRY_RANGE
    base_country_df = year_data[TARGET_YEARS[0]]["wind"]
    if start < 1 or end > len(base_country_df) or start > end:
        raise ValueError(f"Invalid country range {COUNTRY_RANGE}; valid 1-based range is 1 to {len(base_country_df)}.")
    countries = [str(x).strip() for x in base_country_df.iloc[start - 1 : end, 0].tolist()]
    if len(countries) != 28:
        raise ValueError(f"Country-count check failed: expected 28, found {len(countries)}.")
    return countries


def load_optimized_capacities(path: Path, countries: list[str]) -> tuple[pd.DataFrame, list[dict[str, object]]]:
    checks: list[dict[str, object]] = []
    wb = load_workbook(path, read_only=True, data_only=True)
    rows: list[dict[str, object]] = []

    if set(countries).issubset(set(wb.sheetnames)):
        mode = "country_sheets_B5_B6"
        for country in countries:
            ws = wb[country]
            wind = ws["B5"].value
            pv = ws["B6"].value
            metric_b5 = str(ws["A5"].value).strip() if ws["A5"].value is not None else ""
            metric_b6 = str(ws["A6"].value).strip() if ws["A6"].value is not None else ""
            rows.append({
                "country": country,
                "optimized_wind_capacity_MW": float(wind),
                "optimized_PV_capacity_MW": float(pv),
                "source_mode": mode,
                "B5_metric": metric_b5,
                "B6_metric": metric_b6,
            })
    else:
        mode = "summary_table"
        xls = pd.ExcelFile(path)
        candidate_sheets = ["summary", "Summary", xls.sheet_names[0]]
        summary = None
        used_sheet = None
        for sheet in candidate_sheets:
            if sheet in xls.sheet_names:
                df = pd.read_excel(xls, sheet_name=sheet)
                normalized = {str(c).strip().lower(): c for c in df.columns}
                if any(key in normalized for key in ("country", "market")):
                    summary = df
                    used_sheet = sheet
                    break
        if summary is None:
            raise ValueError("Optimized capacity workbook is neither country-sheet B5/B6 format nor a readable summary table.")
        columns_lower = {str(c).strip().lower(): c for c in summary.columns}
        country_col = columns_lower.get("country", columns_lower.get("market"))
        wind_col = next((c for k, c in columns_lower.items() if "wind" in k and "capacity" in k), None)
        pv_col = next((c for k, c in columns_lower.items() if ("pv" in k or "solar" in k) and "capacity" in k), None)
        if not (country_col and wind_col and pv_col):
            raise ValueError(f"Could not identify country/wind/PV columns in optimized-capacity summary sheet '{used_sheet}'.")
        lookup = summary.assign(_country=summary[country_col].astype(str).str.strip()).set_index("_country")
        for country in countries:
            if country not in lookup.index:
                raise ValueError(f"Country '{country}' missing in optimized-capacity summary sheet '{used_sheet}'.")
            rows.append({
                "country": country,
                "optimized_wind_capacity_MW": float(lookup.loc[country, wind_col]),
                "optimized_PV_capacity_MW": float(lookup.loc[country, pv_col]),
                "source_mode": mode,
                "B5_metric": "",
                "B6_metric": "",
            })

    capacity_df = pd.DataFrame(rows)
    checks.append({"check": "optimized_capacity_source_mode", "status": "PASS", "detail": f"mode={mode}"})
    checks.append({"check": "optimized_capacity_country_order", "status": "PASS" if capacity_df["country"].tolist() == countries else "FAIL", "detail": ", ".join(capacity_df["country"].tolist())})
    checks.append({"check": "optimized_capacity_country_count", "status": "PASS" if len(capacity_df) == 28 else "FAIL", "detail": f"found={len(capacity_df)}"})
    for col in ["optimized_wind_capacity_MW", "optimized_PV_capacity_MW"]:
        valid = capacity_df[col].notna().all() and np.isfinite(capacity_df[col].astype(float)).all()
        nonnegative = (capacity_df[col].astype(float) >= 0).all()
        checks.append({"check": f"{col}_read_success", "status": "PASS" if valid and nonnegative else "FAIL", "detail": f"min={capacity_df[col].min()}, max={capacity_df[col].max()}"})
    if any(item["status"] != "PASS" for item in checks):
        failed = [f"{item['check']}: {item['detail']}" for item in checks if item["status"] != "PASS"]
        raise ValueError("Optimized capacity checks failed:\n" + "\n".join(failed))
    return capacity_df, checks


def calculate_metrics_for_one_year(
    country: str,
    year: int,
    scenario: str,
    storage_duration_h: int,
    p_w_cap: float,
    p_s_cap: float,
    price: np.ndarray,
    pw_av: np.ndarray,
    ps_av: np.ndarray,
    v_pw_u: np.ndarray,
    v_ps_u: np.ndarray,
    v_cw: np.ndarray,
    v_cs: np.ndarray,
    v_pgrid: np.ndarray,
    v_pg: np.ndarray,
    v_pp: np.ndarray,
    solve_time_s: float,
    mip_gap: float,
    solve_status: str,
    standalone_psh_annual_net_arbitrage_profit: float,
) -> dict[str, object]:
    total_hours = len(price)
    ann_inv = ANN_CAPEX_WIND_PER_MW_YR * p_w_cap + ANN_CAPEX_PV_PER_MW_YR * p_s_cap
    ann_om = FOM_WIND_EUR_PER_MW_YR * p_w_cap + FOM_PV_EUR_PER_MW_YR * p_s_cap + FOM_PSH_EUR_PER_MW_YR * P_G_MAX_MW

    available_vre = pw_av + ps_av
    export_series = np.maximum(v_pgrid, 0)
    total_avail = float(np.sum(available_vre) * DT_H)
    total_curt = float(np.sum(v_cw + v_cs) * DT_H)
    total_export = float(np.sum(export_series) * DT_H)
    psh_gen = float(np.sum(v_pg) * DT_H)
    psh_pump = float(np.sum(v_pp) * DT_H)

    export_no_psh_series = np.where(price > 0, np.minimum(available_vre, P_EXP_MAX_MW), 0.0)
    curt_no_psh_series = available_vre - export_no_psh_series
    export_no_psh = float(np.sum(export_no_psh_series) * DT_H)
    curt_no_psh = float(np.sum(curt_no_psh_series) * DT_H)
    revenue_no_psh = float(np.sum(price * export_no_psh_series) * DT_H)

    psh_generation_revenue = float(np.sum(price * v_pg) * DT_H)
    psh_pumping_electricity_cost = float(np.sum(price * v_pp) * DT_H)
    gross_export_revenue = float(np.sum(price * export_series) * DT_H)
    elec_rev = float(np.sum(price * v_pgrid) * DT_H)
    net_benefit = elec_rev - ann_inv - ann_om

    current_case_psh_profit = psh_generation_revenue - psh_pumping_electricity_cost - FOM_PSH_EUR_PER_MW_YR * P_G_MAX_MW
    if scenario == "standalone_PSH":
        standalone_psh_annual_net_arbitrage_profit = current_case_psh_profit

    psh_arbitrage_sacrifice = standalone_psh_annual_net_arbitrage_profit - current_case_psh_profit
    hybrid_gross_export_revenue_per_available_vre = safe_div(gross_export_revenue, total_avail)
    avail_capture_no_psh = safe_div(revenue_no_psh, total_avail)
    psh_enabled_uplift = hybrid_gross_export_revenue_per_available_vre - avail_capture_no_psh

    return {
        "country": country,
        "year": year,
        "target_years": TARGET_YEARS_LABEL,
        "storage_duration_h": storage_duration_h,
        "scenario": scenario,
        "wind_capacity_MW": p_w_cap,
        "PV_capacity_MW": p_s_cap,
        "psh_generation_power_MW": P_G_MAX_MW,
        "psh_pumping_power_MW": P_P_MAX_MW,
        "Electricity revenue (EUR)": elec_rev,
        "Annualized investment (EUR/yr)": ann_inv,
        "Annualized O&M (EUR/yr)": ann_om,
        "Net annualized benefit (EUR/yr)": net_benefit,
        "Average electricity price (EUR/MWh)": float(np.mean(price)),
        "Average daily price spread (EUR/MWh)": average_daily_price_spread(price),
        "Total available VRE energy (MWh)": total_avail,
        "Hybrid system total export energy (MWh)": total_export,
        "Hybrid VRE curtailment energy (MWh)": total_curt,
        "Hybrid VRE curtailment rate": safe_div(total_curt, total_avail),
        "Counterfactual VRE export without PSH (MWh)": export_no_psh,
        "Counterfactual VRE curtailment without PSH (MWh)": curt_no_psh,
        "Counterfactual VRE curtailment rate without PSH": safe_div(curt_no_psh, total_avail),
        "Counterfactual VRE revenue without PSH (EUR)": revenue_no_psh,
        "Counterfactual VRE availability-based capture value without PSH (EUR/MWh_avail)": avail_capture_no_psh,
        "Hybrid system gross export revenue per available VRE (EUR/MWh_avail)": hybrid_gross_export_revenue_per_available_vre,
        "Hybrid system net electricity value per available VRE (EUR/MWh_avail)": safe_div(gross_export_revenue - psh_pumping_electricity_cost, total_avail),
        "PSH-enabled system value uplift per available VRE (EUR/MWh_avail)": psh_enabled_uplift,
        "PSH-enabled system value uplift ratio": safe_div(psh_enabled_uplift, avail_capture_no_psh),
        FIG10_VALUE_METRIC: gross_export_revenue - revenue_no_psh,
        STANDALONE_VALUE_METRIC: standalone_psh_annual_net_arbitrage_profit,
        VALUE_METRIC: current_case_psh_profit,
        "PSH arbitrage sacrifice (EUR/yr)": psh_arbitrage_sacrifice,
        "PSH arbitrage sacrifice ratio": safe_div(psh_arbitrage_sacrifice, standalone_psh_annual_net_arbitrage_profit) if standalone_psh_annual_net_arbitrage_profit > 0 else np.nan,
        "PSH total generation (MWh)": psh_gen,
        "PSH total pumping (MWh)": psh_pump,
        "Hybrid PSH generation sold-energy capture price (EUR/MWh_gen)": safe_div(psh_generation_revenue, psh_gen),
        "Hybrid PSH pumping purchase capture price (EUR/MWh_pump)": safe_div(psh_pumping_electricity_cost, psh_pump),
        "Hybrid PSH equivalent full cycles": safe_div(psh_gen, P_G_MAX_MW * storage_duration_h),
        "Hybrid PSH efficiency-adjusted captured spread (EUR/MWh_gen)": safe_div(psh_generation_revenue - psh_pumping_electricity_cost, psh_gen),
        "Solve time (s)": solve_time_s,
        "MIP Gap": mip_gap,
        "Solve status": solve_status,
        "Error message": "",
        "_success": True,
        "_hybrid_export_revenue": gross_export_revenue,
        "_psh_generation_revenue": psh_generation_revenue,
        "_psh_pumping_cost": psh_pumping_electricity_cost,
    }


def failed_metrics(country: str, year: int, scenario: str, storage_duration_h: int, p_w_cap: float, p_s_cap: float, error: str) -> dict[str, object]:
    return {
        "country": country,
        "year": year,
        "target_years": TARGET_YEARS_LABEL,
        "storage_duration_h": storage_duration_h,
        "scenario": scenario,
        "wind_capacity_MW": p_w_cap,
        "PV_capacity_MW": p_s_cap,
        "psh_generation_power_MW": P_G_MAX_MW,
        "psh_pumping_power_MW": P_P_MAX_MW,
        VALUE_METRIC: np.nan,
        STANDALONE_VALUE_METRIC: np.nan,
        FIG10_VALUE_METRIC: np.nan,
        "Solve time (s)": np.nan,
        "MIP Gap": np.nan,
        "Solve status": "Failed",
        "Error message": error,
        "_success": False,
    }


def run_one_year_dispatch(
    country: str,
    year: int,
    scenario: str,
    storage_duration_h: int,
    p_w_cap: float,
    p_s_cap: float,
    year_data: dict[int, dict[str, pd.DataFrame]],
    standalone_psh_annual_net_arbitrage_profit: float,
) -> tuple[dict[str, object], float]:
    wind_pu_raw, solar_pu_raw, price = get_year_data(country, year_data, year)
    total_hours = len(price)
    pw_av = p_w_cap * wind_pu_raw
    ps_av = p_s_cap * solar_pu_raw
    e_max = P_G_MAX_MW * storage_duration_h
    e_init = e_max
    e_end = e_max

    ann_inv = ANN_CAPEX_WIND_PER_MW_YR * p_w_cap + ANN_CAPEX_PV_PER_MW_YR * p_s_cap
    ann_om = FOM_WIND_EUR_PER_MW_YR * p_w_cap + FOM_PV_EUR_PER_MW_YR * p_s_cap + FOM_PSH_EUR_PER_MW_YR * P_G_MAX_MW

    model = None
    try:
        model = gp.Model("WS_PSH_storage_duration_sensitivity")
        model.setParam("OutputFlag", 0)
        model.setParam("MIPGap", MIP_GAP)
        model.setParam("TimeLimit", TIME_LIMIT_SECONDS)

        pw_u = model.addVars(total_hours, lb=0)
        ps_u = model.addVars(total_hours, lb=0)
        cw = model.addVars(total_hours, lb=0)
        cs = model.addVars(total_hours, lb=0)
        pg = model.addVars(total_hours, lb=0)
        pp = model.addVars(total_hours, lb=0)
        e = model.addVars(total_hours + 1, lb=0)
        pgrid = model.addVars(total_hours, lb=-GRB.INFINITY)
        z = model.addVars(total_hours, vtype=GRB.BINARY)

        model.addConstrs((pw_u[t] + cw[t] == pw_av[t] for t in range(total_hours)))
        model.addConstrs((ps_u[t] + cs[t] == ps_av[t] for t in range(total_hours)))
        model.addConstrs((pw_u[t] <= pw_av[t] for t in range(total_hours)))
        model.addConstrs((ps_u[t] <= ps_av[t] for t in range(total_hours)))
        model.addConstrs((pgrid[t] == pw_u[t] + ps_u[t] + pg[t] - pp[t] for t in range(total_hours)))
        model.addConstrs((pgrid[t] <= P_EXP_MAX_MW for t in range(total_hours)))
        model.addConstrs((pgrid[t] >= -P_IMP_MAX_MW for t in range(total_hours)))
        model.addConstrs((pg[t] <= P_G_MAX_MW * z[t] for t in range(total_hours)))
        model.addConstrs((pp[t] <= P_P_MAX_MW * (1 - z[t]) for t in range(total_hours)))
        model.addConstr(e[0] == e_init)
        model.addConstr(e[total_hours] == e_end)
        model.addConstrs((e[t + 1] == e[t] + ETA_RT * pp[t] * DT_H - pg[t] * DT_H for t in range(total_hours)))
        model.addConstrs((e[t] <= e_max for t in range(total_hours + 1)))

        objective = (
            gp.quicksum(price[t] * pgrid[t] * DT_H - 0.01 * (pg[t] + pp[t]) * DT_H for t in range(total_hours))
            - (ann_inv + ann_om)
        )
        model.setObjective(objective, GRB.MAXIMIZE)

        t0 = time.time()
        model.optimize()
        solve_time_s = time.time() - t0
        try:
            mip_gap = model.MIPGap
        except Exception:
            mip_gap = np.nan

        if model.SolCount <= 0:
            return failed_metrics(country, year, scenario, storage_duration_h, p_w_cap, p_s_cap, f"No feasible solution (Gurobi status {model.Status})"), standalone_psh_annual_net_arbitrage_profit

        def x(var_dict) -> np.ndarray:
            return np.array([var_dict[t].X for t in range(total_hours)])

        solve_status = "Optimal" if model.Status == GRB.OPTIMAL else f"Feasible, Gurobi status {model.Status}"
        metrics = calculate_metrics_for_one_year(
            country, year, scenario, storage_duration_h, p_w_cap, p_s_cap, price, pw_av, ps_av,
            x(pw_u), x(ps_u), x(cw), x(cs), x(pgrid), x(pg), x(pp), solve_time_s, mip_gap,
            solve_status, standalone_psh_annual_net_arbitrage_profit,
        )
        if scenario == "standalone_PSH":
            standalone_psh_annual_net_arbitrage_profit = float(metrics[VALUE_METRIC])
        return metrics, standalone_psh_annual_net_arbitrage_profit
    finally:
        if model is not None:
            model.dispose()


def aggregate_results(yearly_df: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    group_cols = ["country", "storage_duration_h", "scenario", "wind_capacity_MW", "PV_capacity_MW"]
    metric_cols_mean = [
        VALUE_METRIC,
        STANDALONE_VALUE_METRIC,
        FIG10_VALUE_METRIC,
        "Net annualized benefit (EUR/yr)",
        "PSH total generation (MWh)",
        "PSH total pumping (MWh)",
        "Hybrid PSH equivalent full cycles",
        "Solve time (s)",
        "MIP Gap",
    ]
    for keys, group in yearly_df.groupby(group_cols, dropna=False, sort=False):
        row = dict(zip(group_cols, keys))
        success = group["_success"].fillna(False).astype(bool)
        row["target_years"] = TARGET_YEARS_LABEL
        row["n_years"] = len(group)
        row["n_success_years"] = int(success.sum())
        row["solve_status"] = "Solved" if success.all() else "Incomplete"
        row["fig10_threshold_value_metric_used"] = FIG10_VALUE_METRIC
        row["net_arbitrage_profit_metric_retained"] = VALUE_METRIC
        for col in metric_cols_mean:
            row[f"mean_annual_{col}"] = pd.to_numeric(group.loc[success, col], errors="coerce").mean()
        row["2019-2024 mean annual value (EUR/yr)"] = row[f"mean_annual_{FIG10_VALUE_METRIC}"]
        row["2019-2024 mean annual current-case PSH net arbitrage profit (EUR/yr)"] = row[f"mean_annual_{VALUE_METRIC}"]
        row["max_annual_value_EUR_per_yr"] = pd.to_numeric(group.loc[success, FIG10_VALUE_METRIC], errors="coerce").max()
        row["min_annual_value_EUR_per_yr"] = pd.to_numeric(group.loc[success, FIG10_VALUE_METRIC], errors="coerce").min()
        rows.append(row)
    return pd.DataFrame(rows)


def build_threshold_summary(average_df: pd.DataFrame) -> pd.DataFrame:
    value_col = "2019-2024 mean annual value (EUR/yr)"
    rows: list[dict[str, object]] = []
    for scenario, scenario_df in average_df.groupby("scenario", sort=False):
        ref = scenario_df.loc[scenario_df["storage_duration_h"] == 12, ["country", value_col]].rename(columns={value_col: "reference_12h_value_EUR_per_yr"})
        if len(ref) != 28:
            raise ValueError(f"12 h reference check failed for {scenario}: expected 28 countries, found {len(ref)}.")
        merged = scenario_df.merge(ref, on="country", how="left")
        if merged["reference_12h_value_EUR_per_yr"].isna().any():
            missing = merged.loc[merged["reference_12h_value_EUR_per_yr"].isna(), "country"].unique().tolist()
            raise ValueError(f"Missing 12 h reference values for {scenario}: {missing}")
        for duration, duration_df in merged.groupby("storage_duration_h", sort=True):
            rows.append({
                "scenario": scenario,
                "storage_duration_h": int(duration),
                "n_markets_ge_80pct_of_12h_value": int((duration_df[value_col] >= 0.8 * duration_df["reference_12h_value_EUR_per_yr"]).sum()),
                "n_markets_ge_90pct_of_12h_value": int((duration_df[value_col] >= 0.9 * duration_df["reference_12h_value_EUR_per_yr"]).sum()),
                "total_markets": int(duration_df["country"].nunique()),
                "threshold_reference_duration_h": 12,
                "threshold_value_metric_used": FIG10_VALUE_METRIC,
            })
    return pd.DataFrame(rows)


def validate_outputs(
    countries: list[str],
    capacity_df: pd.DataFrame,
    yearly_df: pd.DataFrame,
    average_df: pd.DataFrame,
    threshold_df: pd.DataFrame,
    capacity_checks: list[dict[str, object]],
) -> pd.DataFrame:
    checks = list(capacity_checks)

    def add(name: str, status: bool, detail: str) -> None:
        checks.append({"check": name, "status": "PASS" if status else "FAIL", "detail": detail})

    add("country_count", len(countries) == 28, f"found={len(countries)}")
    add("storage_duration_levels", STORAGE_DURATIONS_H == list(range(4, 13)), f"configured={STORAGE_DURATIONS_H}")
    add("scenario_set", set(SCENARIOS) == set(yearly_df["scenario"].dropna().unique()), f"found={sorted(yearly_df['scenario'].dropna().unique())}")
    expected_yearly_rows = 28 * len(STORAGE_DURATIONS_H) * len(SCENARIOS) * len(TARGET_YEARS)
    expected_average_rows = 28 * len(STORAGE_DURATIONS_H) * len(SCENARIOS)
    add("yearly_row_count", len(yearly_df) == expected_yearly_rows, f"found={len(yearly_df)}, expected={expected_yearly_rows}")
    add("average_row_count", len(average_df) == expected_average_rows, f"found={len(average_df)}, expected={expected_average_rows}")
    add("country_order_matches_optimized_capacity", capacity_df["country"].tolist() == countries, ", ".join(capacity_df["country"].tolist()))
    add("solve_success_all_years", bool(yearly_df["_success"].fillna(False).all()), yearly_df["Solve status"].value_counts(dropna=False).to_string())
    add("average_success_all_cases", bool((average_df["n_success_years"] == len(TARGET_YEARS)).all()), average_df["solve_status"].value_counts(dropna=False).to_string())
    add("threshold_summary_row_count", len(threshold_df) == len(STORAGE_DURATIONS_H) * len(SCENARIOS), f"found={len(threshold_df)}")
    add("threshold_total_markets_28", bool((threshold_df["total_markets"] == 28).all()), threshold_df["total_markets"].value_counts(dropna=False).to_string())

    value_col = "2019-2024 mean annual value (EUR/yr)"
    add("no_nan_mean_annual_value", not average_df[value_col].isna().any(), f"nan_count={int(average_df[value_col].isna().sum())}")
    negative_count = int((average_df[value_col] < 0).sum())
    add("negative_mean_annual_fig10_value_check", negative_count == 0, f"negative_count={negative_count}; negative PSH-enabled values should be inspected if nonzero")
    net_arbitrage_col = "2019-2024 mean annual current-case PSH net arbitrage profit (EUR/yr)"
    negative_net_arbitrage_count = int((average_df[net_arbitrage_col] < 0).sum())
    add("negative_current_case_psh_net_arbitrage_profit_check", negative_net_arbitrage_count == 0, f"negative_count={negative_net_arbitrage_count}; retained for diagnostics because optimized VRE can reduce arbitrage margin")
    ref_count = len(average_df.loc[average_df["storage_duration_h"] == 12])
    add("reference_12h_exists", ref_count == 28 * len(SCENARIOS), f"found={ref_count}")

    failed = [item for item in checks if item["status"] != "PASS"]
    if failed:
        print("[Warning] Validation checks with non-PASS status:")
        for item in failed:
            print(f"  - {item['check']}: {item['detail']}")
    return pd.DataFrame(checks)


def write_outputs(
    yearly_df: pd.DataFrame,
    average_df: pd.DataFrame,
    threshold_df: pd.DataFrame,
    capacity_df: pd.DataFrame,
    checks_df: pd.DataFrame,
) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    raw_xlsx = OUTPUT_DIR / "storage_duration_raw_results.xlsx"
    summary_xlsx = OUTPUT_DIR / "storage_duration_threshold_summary.xlsx"

    yearly_public = yearly_df.drop(columns=[c for c in yearly_df.columns if c.startswith("_")], errors="ignore")
    average_public = average_df.drop(columns=[c for c in average_df.columns if c.startswith("_")], errors="ignore")

    with pd.ExcelWriter(raw_xlsx, engine="openpyxl", mode="w") as writer:
        average_public.to_excel(writer, sheet_name="average_annual", index=False)
        yearly_public.to_excel(writer, sheet_name="year_by_year", index=False)
        capacity_df.to_excel(writer, sheet_name="optimized_capacities", index=False)
        checks_df.to_excel(writer, sheet_name="validation_checks", index=False)

    with pd.ExcelWriter(summary_xlsx, engine="openpyxl", mode="w") as writer:
        threshold_df.to_excel(writer, sheet_name="threshold_summary", index=False)
        checks_df.to_excel(writer, sheet_name="validation_checks", index=False)

    average_public.to_csv(OUTPUT_DIR / "storage_duration_average_annual_results.csv", index=False)
    yearly_public.to_csv(OUTPUT_DIR / "storage_duration_year_by_year_results.csv", index=False)
    threshold_df.to_csv(OUTPUT_DIR / "storage_duration_threshold_summary.csv", index=False)
    capacity_df.to_csv(OUTPUT_DIR / "storage_duration_optimized_capacities.csv", index=False)
    checks_df.to_csv(OUTPUT_DIR / "storage_duration_validation_checks.csv", index=False)


def main() -> None:
    started = time.time()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Loading hourly data from: {DATA_FILE}")
    year_data = load_target_year_data(DATA_FILE, TARGET_YEARS)
    countries = load_countries(year_data)
    print(f"Countries ({len(countries)}): {countries}")
    print(f"Storage duration loop: {STORAGE_DURATIONS_H}")

    capacity_df, capacity_checks = load_optimized_capacities(OPTIMIZED_CAPACITY_FILE, countries)
    capacity_lookup = capacity_df.set_index("country")
    print(f"Optimized capacities loaded from: {OPTIMIZED_CAPACITY_FILE}")
    print(f"Capacity source mode: {capacity_df['source_mode'].iloc[0]}")

    yearly_rows: list[dict[str, object]] = []
    total_cases = len(STORAGE_DURATIONS_H) * len(countries) * len(SCENARIOS)
    finished_cases = 0

    for storage_duration_h in STORAGE_DURATIONS_H:
        print(f"\n=== Storage duration {storage_duration_h} h ===")
        for country_idx, country in enumerate(countries, start=1):
            optimized_wind = float(capacity_lookup.loc[country, "optimized_wind_capacity_MW"])
            optimized_pv = float(capacity_lookup.loc[country, "optimized_PV_capacity_MW"])
            standalone_by_year = {year: np.nan for year in TARGET_YEARS}

            scenario_configs = [
                ("standalone_PSH", 0.0, 0.0),
                ("optimized_wind_PV_configuration", optimized_wind, optimized_pv),
            ]
            for scenario, wind_cap, pv_cap in scenario_configs:
                annual_values = []
                print(f"  [{country_idx:02d}/28] {country} | {scenario} | W={wind_cap:.6g} MW, PV={pv_cap:.6g} MW")
                for year in TARGET_YEARS:
                    try:
                        metrics, standalone_profit = run_one_year_dispatch(
                            country, year, scenario, storage_duration_h, wind_cap, pv_cap, year_data,
                            standalone_by_year.get(year, np.nan),
                        )
                        if scenario == "standalone_PSH":
                            standalone_by_year[year] = standalone_profit
                        yearly_rows.append(metrics)
                        annual_values.append(metrics.get(VALUE_METRIC, np.nan))
                    except Exception as exc:
                        failed = failed_metrics(country, year, scenario, storage_duration_h, wind_cap, pv_cap, str(exc))
                        yearly_rows.append(failed)
                        annual_values.append(np.nan)
                        print(f"    [Failed] {country} {year} {scenario}: {exc}")
                finished_cases += 1
                print(f"    mean {VALUE_METRIC}: {np.nanmean(annual_values):.2f} EUR/yr ({finished_cases}/{total_cases} cases)")

            # Incremental CSV checkpoint after each country-duration block.
            checkpoint_df = pd.DataFrame(yearly_rows)
            checkpoint_df.drop(columns=[c for c in checkpoint_df.columns if c.startswith("_")], errors="ignore").to_csv(
                OUTPUT_DIR / "storage_duration_year_by_year_results_checkpoint.csv", index=False
            )

    yearly_df = pd.DataFrame(yearly_rows)
    average_df = aggregate_results(yearly_df)
    threshold_df = build_threshold_summary(average_df)
    checks_df = validate_outputs(countries, capacity_df, yearly_df, average_df, threshold_df, capacity_checks)
    write_outputs(yearly_df, average_df, threshold_df, capacity_df, checks_df)

    elapsed = str(_dt.timedelta(seconds=int(time.time() - started)))
    print("\nCompleted PSH storage-duration sensitivity.")
    print(f"Runtime: {elapsed}")
    print(f"Raw results: {OUTPUT_DIR / 'storage_duration_raw_results.xlsx'}")
    print(f"Threshold summary: {OUTPUT_DIR / 'storage_duration_threshold_summary.xlsx'}")
    print(f"CSV outputs written to: {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
