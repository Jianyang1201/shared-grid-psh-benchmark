# @Time : 2026/1/7
# @Author : Jianyang Sun (Modified by AI - TimeLimit & MIPGap)
# @File : optimization_with_timelimit.py

# -*- coding: utf-8 -*-
import pandas as pd
import gurobipy as gp
from gurobipy import GRB
import time
import numpy as np
import datetime

import sys
from pathlib import Path

# Locate shared paths from this script, independent of the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "code"))
from common.paths import MODEL_INPUT_FILE

# ===================== 1) USER PARAMETERS =====================
TARGET_YEARS = [2019, 2020, 2021, 2022, 2023, 2024]
dt = 1.0  # 1 hour
coun = (1, 28)  # Country range: (start, end), e.g. (1,3) processes countries 1-3, (5,8) processes countries 5-8

# --- Capacity Loop Settings (MW) ---
W_min = 0.0
W_max = 6.0
W_step = 1

S_min = 0.0
S_max = 6.0
S_step = 1

# --- Solver Settings ---
# Time limit for solving (seconds). e.g. 600 seconds = 10 minutes
TIME_LIMIT_SECONDS = 300

# PSH parameters
P_g_max = 1
P_p_max = 1
eta_rt = 0.75
storage_duration_h = 8
E_max = P_g_max * storage_duration_h
E_init = E_max
E_end = E_max

# Grid limits
P_exp_max = 1
P_imp_max = 1


discount_rate = 0.05


def CRF(i, n):
    if i == 0: return 1 / n
    return (i * (1 + i) ** n) / ((1 + i) ** n - 1)


def safe_div(numerator, denominator):
    if denominator is None or abs(denominator) < 1e-12:
        return np.nan
    return numerator / denominator

# Costs
CAPEX_WIND_EUR_PER_MW, FOM_WIND_EUR_PER_MW_YR, LIFE_WIND_YR = 1.17e6, 17188, 27
CAPEX_PV_EUR_PER_MW, FOM_PV_EUR_PER_MW_YR, LIFE_PV_YR = 0.49e6, 10580, 35
CAPEX_PSH_EUR_PER_MW, FOM_PSH_EUR_PER_MW_YR, LIFE_PSH_YR = 0, 8507, 50

ANN_CAPEX_WIND_PER_MW_YR = CAPEX_WIND_EUR_PER_MW * CRF(discount_rate, LIFE_WIND_YR)
ANN_CAPEX_PV_PER_MW_YR = CAPEX_PV_EUR_PER_MW * CRF(discount_rate, LIFE_PV_YR)
ANN_CAPEX_PSH_PER_MW_YR = CAPEX_PSH_EUR_PER_MW * CRF(discount_rate, LIFE_PSH_YR)

n_years = len(TARGET_YEARS)
target_years_label = (
    f"{TARGET_YEARS[0]}-{TARGET_YEARS[-1]}"
    if TARGET_YEARS == list(range(TARGET_YEARS[0], TARGET_YEARS[-1] + 1))
    else ",".join(str(year) for year in TARGET_YEARS)
)
single_year_optimization_type = "Single-year dispatch with fixed wind/PV capacity"
average_annual_optimization_type = (
    "Average annual performance from independent yearly dispatch runs with fixed wind/PV capacity"
)

year_by_year_output_file = Path(__file__).resolve().parent / "hybrid_year_by_year_results.xlsx"
average_annual_output_file = Path(__file__).resolve().parent / "hybrid_average_annual_results.xlsx"
program_start_time = time.time()


def average_daily_price_spread(price_series):
    if len(price_series) < 24:
        return np.nan
    full_days = len(price_series) // 24
    daily_price = price_series[:full_days * 24].reshape(full_days, 24)
    return np.mean(np.max(daily_price, axis=1) - np.min(daily_price, axis=1))


def find_country_row(df, country, sheet_name):
    country_key = str(country).strip()
    country_col = df.iloc[:, 0].astype(str).str.strip().to_numpy()
    matches = np.flatnonzero(country_col == country_key)
    if len(matches) == 0:
        raise ValueError(f"Country '{country}' is missing in sheet '{sheet_name}'.")
    if len(matches) > 1:
        raise ValueError(f"Country '{country}' appears multiple times in sheet '{sheet_name}'.")
    return int(matches[0])


def get_country_hourly_series(df, country, sheet_name):
    row_idx = find_country_row(df, country, sheet_name)
    row = pd.to_numeric(df.iloc[row_idx, 1:], errors="coerce")
    if row.empty:
        raise ValueError(f"Sheet '{sheet_name}' has no hourly columns for country '{country}'.")
    if row.isna().any():
        missing_cols = row.index[row.isna()].astype(str).tolist()[:5]
        raise ValueError(
            f"Missing or non-numeric hourly data for country '{country}' in sheet "
            f"'{sheet_name}'. First bad columns: {missing_cols}"
        )
    return row.astype(float).to_numpy()


def extract_year_sheet_profile(year_df, data_type, year):
    row_prefix = {"wind": "Wind", "pv": "PV", "price": "Price"}[data_type]
    prefix = f"{row_prefix}_"
    labels = year_df.iloc[:, 0].astype(str).str.strip()
    matching_rows = labels.str.lower().str.startswith(prefix.lower())
    profile_df = year_df.loc[matching_rows].copy()
    if profile_df.empty:
        raise ValueError(f"Missing rows with prefix '{prefix}' in Excel sheet '{year}'.")

    normalized_countries = labels.loc[matching_rows].str[len(prefix):].str.strip()
    if normalized_countries.empty or normalized_countries.eq("").any():
        raise ValueError(f"Invalid country labels in rows with prefix '{prefix}' in Excel sheet '{year}'.")
    if normalized_countries.duplicated().any():
        duplicates = normalized_countries[normalized_countries.duplicated()].tolist()
        raise ValueError(
            f"Duplicate country labels in rows with prefix '{prefix}' in Excel sheet '{year}': {duplicates}"
        )

    profile_df.iloc[:, 0] = normalized_countries.to_numpy()
    return profile_df.reset_index(drop=True)


def load_target_year_data(data_file, target_years):
    print("Loading data...")
    try:
        xls = pd.ExcelFile(data_file)
    except FileNotFoundError:
        raise FileNotFoundError(f"Error: '{data_file}' file not found.")

    required_sheets = [str(year) for year in target_years]
    missing_sheets = [sheet for sheet in required_sheets if sheet not in xls.sheet_names]
    if missing_sheets:
        raise ValueError(f"Missing required Excel sheets: {missing_sheets}")

    year_data = {}
    for year in target_years:
        year_sheet_name = str(year)
        year_df = pd.read_excel(xls, sheet_name=year_sheet_name, header=0)
        year_data[year] = {
            "wind": extract_year_sheet_profile(year_df, "wind", year_sheet_name),
            "pv": extract_year_sheet_profile(year_df, "pv", year_sheet_name),
            "price": extract_year_sheet_profile(year_df, "price", year_sheet_name),
        }
    return year_data


ORIGINAL_METRICS = [
    "Indicator",
    "Country",
    "Target years",
    "Number of years",
    "Total hours",
    "Optimization type",
    "Case name",
    "Wind capacity (MW)",
    "PV capacity (MW)",
    "Electricity revenue (EUR)",
    "Annualized investment (EUR/yr)",
    "Annualized O&M (EUR/yr)",
    "Net annualized benefit (EUR/yr)",
    "LCOE (EUR/kWh)",
    "Break-even initial investment (MEUR/MW)",
    "Arbitrage-based break-even PSH initial investment (MEUR/MW)",
    "Average electricity price (EUR/MWh)",
    "Average daily price spread (EUR/MWh)",
    "Total available VRE energy (MWh)",
    "Hybrid system total export energy (MWh)",
    "Hybrid VRE curtailment energy (MWh)",
    "Hybrid VRE curtailment rate",
    "Hybrid system export sold-energy capture price (EUR/MWh_exported)",
    "Counterfactual VRE export without PSH (MWh)",
    "Counterfactual VRE curtailment without PSH (MWh)",
    "Counterfactual VRE curtailment rate without PSH",
    "Counterfactual VRE revenue without PSH (EUR)",
    "Counterfactual VRE sold-energy capture price without PSH (EUR/MWh_exported)",
    "Counterfactual VRE availability-based capture value without PSH (EUR/MWh_avail)",
    "Hybrid system gross export revenue per available VRE (EUR/MWh_avail)",
    "Hybrid system net electricity value per available VRE (EUR/MWh_avail)",
    "PSH-enabled system value uplift per available VRE (EUR/MWh_avail)",
    "PSH-enabled system value uplift ratio",
    "Curtailment reduction by PSH (MWh)",
    "Curtailment reduction by PSH ratio",
    "Standalone PSH annual net arbitrage profit (EUR/yr)",
    "Current-case PSH annual net arbitrage profit (EUR/yr)",
    "PSH arbitrage sacrifice (EUR/yr)",
    "PSH arbitrage sacrifice ratio",
    "PSH total generation (MWh)",
    "PSH total pumping (MWh)",
    "Hybrid PSH generation sold-energy capture price (EUR/MWh_gen)",
    "Hybrid PSH pumping purchase capture price (EUR/MWh_pump)",
    "Hybrid PSH equivalent full cycles",
    "Hybrid PSH efficiency-adjusted captured spread (EUR/MWh_gen)",
    "Solve time (s)",
    "MIP Gap",
]

OUTPUT_OMITTED_METRICS = {
    "Indicator",
    "Optimization type",
    "Case name",
}


YEAR_BY_YEAR_METRIC_NAMES = {
    "Indicator": "Indicator",
    "Country": "Country",
    "Target years": "Target years",
    "Number of years": "Number of years",
    "Total hours": "Total hours",
    "Optimization type": "Optimization type",
    "Case name": "Case name",
    "Wind capacity (MW)": "Wind capacity (MW)",
    "PV capacity (MW)": "PV capacity (MW)",
    "Electricity revenue (EUR)": "Annual electricity revenue (EUR/yr)",
    "Annualized investment (EUR/yr)": "Annualized investment cost (EUR/yr)",
    "Annualized O&M (EUR/yr)": "Annualized O&M cost (EUR/yr)",
    "Net annualized benefit (EUR/yr)": "Annual net annualized benefit (EUR/yr)",
    "LCOE (EUR/kWh)": "Annual LCOE (EUR/kWh)",
    "Break-even initial investment (MEUR/MW)": "Break-even initial investment from single-year performance (MEUR/MW)",
    "Arbitrage-based break-even PSH initial investment (MEUR/MW)": "Arbitrage-based break-even PSH initial investment from single-year performance (MEUR/MW)",
    "Average electricity price (EUR/MWh)": "Annual average electricity price (EUR/MWh)",
    "Average daily price spread (EUR/MWh)": "Annual average daily price spread (EUR/MWh)",
    "Total available VRE energy (MWh)": "Annual available VRE energy (MWh/yr)",
    "Hybrid system total export energy (MWh)": "Annual hybrid export energy (MWh/yr)",
    "Hybrid VRE curtailment energy (MWh)": "Annual hybrid VRE curtailment energy (MWh/yr)",
    "Hybrid VRE curtailment rate": "Annual hybrid VRE curtailment rate",
    "Hybrid system export sold-energy capture price (EUR/MWh_exported)": "Annual hybrid export capture price (EUR/MWh_exported)",
    "Counterfactual VRE export without PSH (MWh)": "Annual counterfactual VRE export without PSH (MWh/yr)",
    "Counterfactual VRE curtailment without PSH (MWh)": "Annual counterfactual VRE curtailment without PSH (MWh/yr)",
    "Counterfactual VRE curtailment rate without PSH": "Annual counterfactual VRE curtailment rate without PSH",
    "Counterfactual VRE revenue without PSH (EUR)": "Annual counterfactual VRE revenue without PSH (EUR/yr)",
    "Counterfactual VRE sold-energy capture price without PSH (EUR/MWh_exported)": "Annual counterfactual VRE sold-energy capture price without PSH (EUR/MWh_exported)",
    "Counterfactual VRE availability-based capture value without PSH (EUR/MWh_avail)": "Annual counterfactual VRE availability-based capture value without PSH (EUR/MWh_avail)",
    "Hybrid system gross export revenue per available VRE (EUR/MWh_avail)": "Annual hybrid gross export revenue per available VRE (EUR/MWh_avail)",
    "Hybrid system net electricity value per available VRE (EUR/MWh_avail)": "Annual hybrid net electricity value per available VRE (EUR/MWh_avail)",
    "PSH-enabled system value uplift per available VRE (EUR/MWh_avail)": "Annual PSH-enabled system value uplift per available VRE (EUR/MWh_avail)",
    "PSH-enabled system value uplift ratio": "Annual PSH-enabled system value uplift ratio",
    "Curtailment reduction by PSH (MWh)": "Annual curtailment reduction by PSH (MWh/yr)",
    "Curtailment reduction by PSH ratio": "Annual curtailment reduction by PSH ratio",
    "Standalone PSH annual net arbitrage profit (EUR/yr)": "Annual standalone PSH net arbitrage profit (EUR/yr)",
    "Current-case PSH annual net arbitrage profit (EUR/yr)": "Annual current-case PSH net arbitrage profit (EUR/yr)",
    "PSH arbitrage sacrifice (EUR/yr)": "Annual PSH arbitrage sacrifice (EUR/yr)",
    "PSH arbitrage sacrifice ratio": "Annual PSH arbitrage sacrifice ratio",
    "PSH total generation (MWh)": "Annual PSH generation (MWh/yr)",
    "PSH total pumping (MWh)": "Annual PSH pumping (MWh/yr)",
    "Hybrid PSH generation sold-energy capture price (EUR/MWh_gen)": "Annual hybrid PSH generation capture price (EUR/MWh_gen)",
    "Hybrid PSH pumping purchase capture price (EUR/MWh_pump)": "Annual hybrid PSH pumping purchase price (EUR/MWh_pump)",
    "Hybrid PSH equivalent full cycles": "Annual hybrid PSH equivalent full cycles",
    "Hybrid PSH efficiency-adjusted captured spread (EUR/MWh_gen)": "Annual hybrid PSH efficiency-adjusted captured spread (EUR/MWh_gen)",
    "Solve time (s)": "Solve time (s)",
    "MIP Gap": "MIP Gap",
}


AVERAGE_ANNUAL_METRIC_NAMES = {
    "Indicator": "Indicator",
    "Country": "Country",
    "Target years": "Target years",
    "Number of years": "Number of years",
    "Total hours": "Total hours",
    "Optimization type": "Optimization type",
    "Case name": "Case name",
    "Wind capacity (MW)": "Wind capacity (MW)",
    "PV capacity (MW)": "PV capacity (MW)",
    "Electricity revenue (EUR)": "Average annual electricity revenue (EUR/yr)",
    "Annualized investment (EUR/yr)": "Average annual investment cost (EUR/yr)",
    "Annualized O&M (EUR/yr)": "Average annual O&M cost (EUR/yr)",
    "Net annualized benefit (EUR/yr)": "Average annual net benefit (EUR/yr)",
    "LCOE (EUR/kWh)": "LCOE based on average annual performance (EUR/kWh)",
    "Break-even initial investment (MEUR/MW)": "Break-even initial investment based on average annual performance (MEUR/MW)",
    "Arbitrage-based break-even PSH initial investment (MEUR/MW)": "Arbitrage-based break-even PSH initial investment based on average annual performance (MEUR/MW)",
    "Average electricity price (EUR/MWh)": "Multi-year weighted average electricity price (EUR/MWh)",
    "Average daily price spread (EUR/MWh)": "Multi-year weighted average daily price spread (EUR/MWh)",
    "Total available VRE energy (MWh)": "Average annual available VRE energy (MWh/yr)",
    "Hybrid system total export energy (MWh)": "Average annual hybrid export energy (MWh/yr)",
    "Hybrid VRE curtailment energy (MWh)": "Average annual VRE curtailment energy (MWh/yr)",
    "Hybrid VRE curtailment rate": "Multi-year aggregated hybrid VRE curtailment rate",
    "Hybrid system export sold-energy capture price (EUR/MWh_exported)": "Multi-year weighted hybrid export capture price (EUR/MWh_exported)",
    "Counterfactual VRE export without PSH (MWh)": "Average annual counterfactual VRE export without PSH (MWh/yr)",
    "Counterfactual VRE curtailment without PSH (MWh)": "Average annual counterfactual VRE curtailment without PSH (MWh/yr)",
    "Counterfactual VRE curtailment rate without PSH": "Multi-year aggregated counterfactual VRE curtailment rate without PSH",
    "Counterfactual VRE revenue without PSH (EUR)": "Average annual counterfactual VRE revenue without PSH (EUR/yr)",
    "Counterfactual VRE sold-energy capture price without PSH (EUR/MWh_exported)": "Multi-year weighted counterfactual VRE capture price without PSH (EUR/MWh_exported)",
    "Counterfactual VRE availability-based capture value without PSH (EUR/MWh_avail)": "Multi-year weighted counterfactual VRE availability-based capture value without PSH (EUR/MWh_avail)",
    "Hybrid system gross export revenue per available VRE (EUR/MWh_avail)": "Multi-year weighted hybrid gross export revenue per available VRE (EUR/MWh_avail)",
    "Hybrid system net electricity value per available VRE (EUR/MWh_avail)": "Multi-year weighted hybrid net electricity value per available VRE (EUR/MWh_avail)",
    "PSH-enabled system value uplift per available VRE (EUR/MWh_avail)": "Multi-year weighted PSH-enabled system value uplift per available VRE (EUR/MWh_avail)",
    "PSH-enabled system value uplift ratio": "Multi-year aggregated PSH-enabled system value uplift ratio",
    "Curtailment reduction by PSH (MWh)": "Average annual curtailment reduction by PSH (MWh/yr)",
    "Curtailment reduction by PSH ratio": "Multi-year aggregated curtailment reduction ratio",
    "Standalone PSH annual net arbitrage profit (EUR/yr)": "Average annual standalone PSH net arbitrage profit (EUR/yr)",
    "Current-case PSH annual net arbitrage profit (EUR/yr)": "Average annual current-case PSH net arbitrage profit (EUR/yr)",
    "PSH arbitrage sacrifice (EUR/yr)": "Average annual PSH arbitrage sacrifice (EUR/yr)",
    "PSH arbitrage sacrifice ratio": "Multi-year aggregated PSH arbitrage sacrifice ratio",
    "PSH total generation (MWh)": "Average annual PSH generation (MWh/yr)",
    "PSH total pumping (MWh)": "Average annual PSH pumping (MWh/yr)",
    "Hybrid PSH generation sold-energy capture price (EUR/MWh_gen)": "Multi-year weighted hybrid PSH generation capture price (EUR/MWh_gen)",
    "Hybrid PSH pumping purchase capture price (EUR/MWh_pump)": "Multi-year weighted hybrid PSH pumping purchase price (EUR/MWh_pump)",
    "Hybrid PSH equivalent full cycles": "Average annual hybrid PSH equivalent full cycles",
    "Hybrid PSH efficiency-adjusted captured spread (EUR/MWh_gen)": "Multi-year weighted hybrid PSH efficiency-adjusted captured spread (EUR/MWh_gen)",
    "Solve time (s)": "Cumulative solve time over target years (s)",
    "MIP Gap": "Maximum MIP gap across target years",
}


ANNUAL_EXTRA_METRICS = ["Solve status", "Error message"]
AVERAGE_EXTRA_METRICS = ["Average MIP gap across target years", "Solve status", "Error message"]


SCALE_METRICS = {
    "Electricity revenue (EUR)",
    "Annualized investment (EUR/yr)",
    "Annualized O&M (EUR/yr)",
    "Net annualized benefit (EUR/yr)",
    "Total available VRE energy (MWh)",
    "Hybrid system total export energy (MWh)",
    "Hybrid VRE curtailment energy (MWh)",
    "Counterfactual VRE export without PSH (MWh)",
    "Counterfactual VRE curtailment without PSH (MWh)",
    "Counterfactual VRE revenue without PSH (EUR)",
    "Curtailment reduction by PSH (MWh)",
    "Standalone PSH annual net arbitrage profit (EUR/yr)",
    "Current-case PSH annual net arbitrage profit (EUR/yr)",
    "PSH arbitrage sacrifice (EUR/yr)",
    "PSH total generation (MWh)",
    "PSH total pumping (MWh)",
}


def get_year_data(country, year_data, year):
    wind_series = get_country_hourly_series(year_data[year]["wind"], country, f"wind{year}")
    solar_series = get_country_hourly_series(year_data[year]["pv"], country, f"pv{year}")
    price_series = get_country_hourly_series(year_data[year]["price"], country, f"price{year}")
    lengths = {f"wind{year}": len(wind_series), f"pv{year}": len(solar_series), f"price{year}": len(price_series)}
    if len(set(lengths.values())) != 1:
        raise ValueError(f"Hourly length mismatch for country '{country}' in {year}: {lengths}")
    return wind_series, solar_series, price_series


def format_capacity(value):
    return f"{value:.1f}" if abs(value - round(value, 1)) < 1e-9 else f"{value:.4f}".rstrip("0").rstrip(".")


def make_case_name(year_or_prefix, P_w_cap, P_s_cap):
    return f"{year_or_prefix}_Wind_{format_capacity(P_w_cap)}MW_PV_{format_capacity(P_s_cap)}MW"


def nanmean(values):
    numeric = [value for value in values if pd.notna(value)]
    return float(np.mean(numeric)) if numeric else np.nan


def nansum(values):
    numeric = [value for value in values if pd.notna(value)]
    return float(np.sum(numeric)) if numeric else np.nan


def nanmax(values):
    numeric = [value for value in values if pd.notna(value)]
    return float(np.max(numeric)) if numeric else np.nan


def full_day_count(price_series):
    return len(price_series) // 24


def calculate_metrics_for_one_year(
    country, year, P_w_cap, P_s_cap, price, Pw_av, Ps_av, v_Pw_u, v_Ps_u,
    v_Cw, v_Cs, v_Pgrid, v_Pg, v_Pp, solve_time, mip_gap, solve_status,
    standalone_psh_annual_net_arbitrage_profit
):
    total_hours = len(price)
    ann_inv = ANN_CAPEX_WIND_PER_MW_YR * P_w_cap + ANN_CAPEX_PV_PER_MW_YR * P_s_cap
    ann_om = (
        FOM_WIND_EUR_PER_MW_YR * P_w_cap
        + FOM_PV_EUR_PER_MW_YR * P_s_cap
        + FOM_PSH_EUR_PER_MW_YR * P_g_max
    )

    available_vre = Pw_av + Ps_av
    export_series = np.maximum(v_Pgrid, 0)
    total_avail = np.sum(available_vre) * dt
    total_curt = np.sum(v_Cw + v_Cs) * dt
    curt_rate = total_curt / total_avail if total_avail > 1e-12 else 0.0
    total_export = np.sum(export_series) * dt
    psh_gen = np.sum(v_Pg) * dt
    psh_pump = np.sum(v_Pp) * dt

    export_no_psh_series = np.where(price > 0, np.minimum(available_vre, P_exp_max), 0.0)
    curt_no_psh_series = available_vre - export_no_psh_series
    export_no_psh = np.sum(export_no_psh_series) * dt
    curt_no_psh = np.sum(curt_no_psh_series) * dt
    curt_rate_no_psh = safe_div(curt_no_psh, total_avail)
    revenue_no_psh = np.sum(price * export_no_psh_series) * dt
    sold_capture_no_psh = safe_div(revenue_no_psh, export_no_psh)
    avail_capture_no_psh = safe_div(revenue_no_psh, total_avail)

    no_psh_balance_error = abs((export_no_psh + curt_no_psh) - total_avail)
    if no_psh_balance_error > 1e-6:
        print(f"  [Warning] No-PSH energy balance mismatch: {no_psh_balance_error:.6g} MWh")
    if np.any(export_no_psh_series - P_exp_max > 1e-9):
        print("  [Warning] No-PSH export exceeds export capacity.")
    if not np.isnan(curt_rate_no_psh) and (curt_rate_no_psh < -1e-9 or curt_rate_no_psh > 1 + 1e-9):
        print(f"  [Warning] No-PSH curtailment rate outside [0, 1]: {curt_rate_no_psh:.6g}")

    avg_price = np.mean(price)
    avg_daily_price_spread = average_daily_price_spread(price)
    export_capture_price = safe_div(np.sum(price * export_series) * dt, total_export)
    psh_pumping_electricity_cost = np.sum(price * v_Pp) * dt
    psh_generation_revenue = np.sum(price * v_Pg) * dt
    psh_generation_capture_price = safe_div(psh_generation_revenue, psh_gen)
    psh_pumping_capture_price = safe_div(psh_pumping_electricity_cost, psh_pump)
    psh_deliverable_energy_capacity = P_g_max * storage_duration_h
    psh_equivalent_full_cycles = safe_div(psh_gen, psh_deliverable_energy_capacity)
    psh_captured_spread = safe_div(psh_generation_revenue - psh_pumping_electricity_cost, psh_gen)

    elec_rev = np.sum(price * v_Pgrid) * dt
    gross_export_revenue = np.sum(price * export_series) * dt
    lcoe = safe_div(ann_inv + ann_om, total_export * 1000.0) if total_export > 1e-9 else np.nan
    net_benefit = elec_rev - ann_inv - ann_om

    current_case_psh_annual_net_arbitrage_profit = (
        psh_generation_revenue
        - psh_pumping_electricity_cost
        - FOM_PSH_EUR_PER_MW_YR * P_g_max
    )
    if P_w_cap == 0 and P_s_cap == 0:
        standalone_psh_annual_net_arbitrage_profit = current_case_psh_annual_net_arbitrage_profit

    psh_arbitrage_sacrifice = (
        standalone_psh_annual_net_arbitrage_profit
        - current_case_psh_annual_net_arbitrage_profit
    )
    psh_arbitrage_sacrifice_ratio = (
        safe_div(psh_arbitrage_sacrifice, standalone_psh_annual_net_arbitrage_profit)
        if pd.notna(standalone_psh_annual_net_arbitrage_profit)
        and standalone_psh_annual_net_arbitrage_profit > 0
        else np.nan
    )

    hybrid_gross_export_revenue_per_available_vre = safe_div(gross_export_revenue, total_avail)
    hybrid_net_electricity_value_per_available_vre = safe_div(
        gross_export_revenue - psh_pumping_electricity_cost,
        total_avail
    )
    storage_enabled_system_capture_value_uplift = (
        hybrid_gross_export_revenue_per_available_vre - avail_capture_no_psh
    )
    storage_enabled_system_capture_value_uplift_ratio = safe_div(
        storage_enabled_system_capture_value_uplift,
        avail_capture_no_psh
    )
    curtailment_reduction_by_psh = curt_no_psh - total_curt
    curtailment_reduction_by_psh_ratio = safe_div(curtailment_reduction_by_psh, curt_no_psh)

    if discount_rate > 0:
        pv_factor = (1 - (1 + discount_rate) ** (-LIFE_PSH_YR)) / discount_rate
    else:
        pv_factor = LIFE_PSH_YR
    breakeven_capex_total = current_case_psh_annual_net_arbitrage_profit * pv_factor
    break_even_initial_investment = breakeven_capex_total / P_g_max / 1e6 if P_g_max > 0 else np.nan

    case_name = make_case_name(year, P_w_cap, P_s_cap)
    raw_metrics = {
        "Indicator": case_name,
        "Country": country,
        "Target years": year,
        "Number of years": 1,
        "Total hours": total_hours,
        "Optimization type": single_year_optimization_type,
        "Case name": case_name,
        "Wind capacity (MW)": P_w_cap,
        "PV capacity (MW)": P_s_cap,
        "Electricity revenue (EUR)": elec_rev,
        "Annualized investment (EUR/yr)": ann_inv,
        "Annualized O&M (EUR/yr)": ann_om,
        "Net annualized benefit (EUR/yr)": net_benefit,
        "LCOE (EUR/kWh)": lcoe,
        "Break-even initial investment (MEUR/MW)": break_even_initial_investment,
        "Arbitrage-based break-even PSH initial investment (MEUR/MW)": break_even_initial_investment,
        "Average electricity price (EUR/MWh)": avg_price,
        "Average daily price spread (EUR/MWh)": avg_daily_price_spread,
        "Total available VRE energy (MWh)": total_avail,
        "Hybrid system total export energy (MWh)": total_export,
        "Hybrid VRE curtailment energy (MWh)": total_curt,
        "Hybrid VRE curtailment rate": curt_rate,
        "Hybrid system export sold-energy capture price (EUR/MWh_exported)": export_capture_price,
        "Counterfactual VRE export without PSH (MWh)": export_no_psh,
        "Counterfactual VRE curtailment without PSH (MWh)": curt_no_psh,
        "Counterfactual VRE curtailment rate without PSH": curt_rate_no_psh,
        "Counterfactual VRE revenue without PSH (EUR)": revenue_no_psh,
        "Counterfactual VRE sold-energy capture price without PSH (EUR/MWh_exported)": sold_capture_no_psh,
        "Counterfactual VRE availability-based capture value without PSH (EUR/MWh_avail)": avail_capture_no_psh,
        "Hybrid system gross export revenue per available VRE (EUR/MWh_avail)": hybrid_gross_export_revenue_per_available_vre,
        "Hybrid system net electricity value per available VRE (EUR/MWh_avail)": hybrid_net_electricity_value_per_available_vre,
        "PSH-enabled system value uplift per available VRE (EUR/MWh_avail)": storage_enabled_system_capture_value_uplift,
        "PSH-enabled system value uplift ratio": storage_enabled_system_capture_value_uplift_ratio,
        "Curtailment reduction by PSH (MWh)": curtailment_reduction_by_psh,
        "Curtailment reduction by PSH ratio": curtailment_reduction_by_psh_ratio,
        "Standalone PSH annual net arbitrage profit (EUR/yr)": standalone_psh_annual_net_arbitrage_profit,
        "Current-case PSH annual net arbitrage profit (EUR/yr)": current_case_psh_annual_net_arbitrage_profit,
        "PSH arbitrage sacrifice (EUR/yr)": psh_arbitrage_sacrifice,
        "PSH arbitrage sacrifice ratio": psh_arbitrage_sacrifice_ratio,
        "PSH total generation (MWh)": psh_gen,
        "PSH total pumping (MWh)": psh_pump,
        "Hybrid PSH generation sold-energy capture price (EUR/MWh_gen)": psh_generation_capture_price,
        "Hybrid PSH pumping purchase capture price (EUR/MWh_pump)": psh_pumping_capture_price,
        "Hybrid PSH equivalent full cycles": psh_equivalent_full_cycles,
        "Hybrid PSH efficiency-adjusted captured spread (EUR/MWh_gen)": psh_captured_spread,
        "Solve time (s)": solve_time,
        "MIP Gap": mip_gap,
        "Solve status": solve_status,
        "Error message": "",
        "_success": True,
        "_price_hour_sum": np.sum(price) * dt,
        "_daily_spread_weighted_sum": avg_daily_price_spread * full_day_count(price),
        "_daily_spread_weight": full_day_count(price),
        "_hybrid_export_revenue": gross_export_revenue,
        "_psh_generation_revenue": psh_generation_revenue,
        "_psh_pumping_cost": psh_pumping_electricity_cost,
        "_hybrid_net_electricity_value": gross_export_revenue - psh_pumping_electricity_cost,
        "_value_uplift_total": gross_export_revenue - revenue_no_psh,
    }
    return raw_metrics, standalone_psh_annual_net_arbitrage_profit


def create_failed_annual_metrics(country, year, P_w_cap, P_s_cap, error_message, solve_time=np.nan, mip_gap=np.nan):
    case_name = make_case_name(year, P_w_cap, P_s_cap)
    raw_metrics = {metric: np.nan for metric in ORIGINAL_METRICS}
    raw_metrics.update({
        "Indicator": case_name,
        "Country": country,
        "Target years": year,
        "Number of years": 1,
        "Total hours": np.nan,
        "Optimization type": single_year_optimization_type,
        "Case name": case_name,
        "Wind capacity (MW)": P_w_cap,
        "PV capacity (MW)": P_s_cap,
        "Solve time (s)": solve_time,
        "MIP Gap": mip_gap,
        "Solve status": "Failed",
        "Error message": error_message,
        "_success": False,
    })
    return raw_metrics


def run_one_year_dispatch(country, year, P_w_cap, P_s_cap, year_data, standalone_psh_annual_net_arbitrage_profit):
    wind_pu_raw, solar_pu_raw, price = get_year_data(country, year_data, year)
    total_hours = len(price)
    Pw_av = P_w_cap * wind_pu_raw
    Ps_av = P_s_cap * solar_pu_raw

    ann_inv = ANN_CAPEX_WIND_PER_MW_YR * P_w_cap + ANN_CAPEX_PV_PER_MW_YR * P_s_cap
    ann_om = (
        FOM_WIND_EUR_PER_MW_YR * P_w_cap
        + FOM_PV_EUR_PER_MW_YR * P_s_cap
        + FOM_PSH_EUR_PER_MW_YR * P_g_max
    )

    m = None
    solve_time = np.nan
    current_gap = np.nan
    try:
        m = gp.Model("WS_PSH_MILP")
        m.setParam("OutputFlag", 0)
        m.setParam("MIPGap", 0.01)
        m.setParam("TimeLimit", TIME_LIMIT_SECONDS)

        Pw_u = m.addVars(total_hours, lb=0)
        Ps_u = m.addVars(total_hours, lb=0)
        Cw = m.addVars(total_hours, lb=0)
        Cs = m.addVars(total_hours, lb=0)
        Pg = m.addVars(total_hours, lb=0)
        Pp = m.addVars(total_hours, lb=0)
        E = m.addVars(total_hours + 1, lb=0)
        Pgrid = m.addVars(total_hours, lb=-GRB.INFINITY)
        z = m.addVars(total_hours, vtype=GRB.BINARY)

        m.addConstrs((Pw_u[t] + Cw[t] == Pw_av[t] for t in range(total_hours)))
        m.addConstrs((Ps_u[t] + Cs[t] == Ps_av[t] for t in range(total_hours)))
        m.addConstrs((Pw_u[t] <= Pw_av[t] for t in range(total_hours)))
        m.addConstrs((Ps_u[t] <= Ps_av[t] for t in range(total_hours)))
        m.addConstrs((Pgrid[t] == Pw_u[t] + Ps_u[t] + Pg[t] - Pp[t] for t in range(total_hours)))
        m.addConstrs((Pgrid[t] <= P_exp_max for t in range(total_hours)))
        m.addConstrs((Pgrid[t] >= -P_imp_max for t in range(total_hours)))
        m.addConstrs((Pg[t] <= P_g_max * z[t] for t in range(total_hours)))
        m.addConstrs((Pp[t] <= P_p_max * (1 - z[t]) for t in range(total_hours)))
        m.addConstr(E[0] == E_init)
        m.addConstr(E[total_hours] == E_end)
        m.addConstrs((E[t + 1] == E[t] + eta_rt * Pp[t] * dt - Pg[t] * dt for t in range(total_hours)))
        m.addConstrs((E[t] <= E_max for t in range(total_hours + 1)))

        obj = (
            gp.quicksum(
                price[t] * Pgrid[t] * dt
                - 0.01 * (Pg[t] + Pp[t]) * dt
                for t in range(total_hours)
            )
            - (ann_inv + ann_om)
        )
        m.setObjective(obj, GRB.MAXIMIZE)

        t0 = time.time()
        m.optimize()
        solve_time = time.time() - t0

        try:
            current_gap = m.MIPGap
        except Exception:
            current_gap = np.nan

        if m.SolCount <= 0:
            message = f"No feasible solution (Gurobi status {m.Status})"
            return create_failed_annual_metrics(country, year, P_w_cap, P_s_cap, message, solve_time, current_gap), standalone_psh_annual_net_arbitrage_profit

        def get_X(v_dict):
            return np.array([v_dict[t].X for t in range(total_hours)])

        solve_status = "Optimal" if m.Status == GRB.OPTIMAL else f"Feasible, Gurobi status {m.Status}"
        return calculate_metrics_for_one_year(
            country, year, P_w_cap, P_s_cap, price, Pw_av, Ps_av, get_X(Pw_u), get_X(Ps_u),
            get_X(Cw), get_X(Cs), get_X(Pgrid), get_X(Pg), get_X(Pp), solve_time,
            current_gap, solve_status, standalone_psh_annual_net_arbitrage_profit
        )
    finally:
        if m is not None:
            m.dispose()


def aggregate_annual_metrics(annual_metric_dicts, target_years):
    first = annual_metric_dicts[0]
    country = first["Country"]
    P_w_cap = first["Wind capacity (MW)"]
    P_s_cap = first["PV capacity (MW)"]
    case_name = make_case_name(f"Avg_{target_years_label}", P_w_cap, P_s_cap)
    success_rows = [row for row in annual_metric_dicts if row.get("_success")]

    raw_metrics = {metric: np.nan for metric in ORIGINAL_METRICS}
    raw_metrics.update({
        "Indicator": case_name,
        "Country": country,
        "Target years": target_years_label,
        "Number of years": len(target_years),
        "Total hours": nansum([row.get("Total hours") for row in annual_metric_dicts]),
        "Optimization type": average_annual_optimization_type,
        "Case name": case_name,
        "Wind capacity (MW)": P_w_cap,
        "PV capacity (MW)": P_s_cap,
        "Solve time (s)": nansum([row.get("Solve time (s)") for row in annual_metric_dicts]),
        "MIP Gap": nanmax([row.get("MIP Gap") for row in annual_metric_dicts]),
        "Average MIP gap across target years": nanmean([row.get("MIP Gap") for row in annual_metric_dicts]),
        "Solve status": "Solved" if len(success_rows) == len(target_years) else "Incomplete",
        "Error message": "" if len(success_rows) == len(target_years) else "At least one annual dispatch run failed; aggregate performance metrics set to NaN.",
        "_success": len(success_rows) == len(target_years),
    })

    if len(success_rows) != len(target_years):
        return raw_metrics

    for metric in SCALE_METRICS:
        raw_metrics[metric] = nanmean([row.get(metric) for row in success_rows])

    total_hours = nansum([row.get("Total hours") for row in success_rows])
    total_avail = nansum([row.get("Total available VRE energy (MWh)") for row in success_rows])
    total_export = nansum([row.get("Hybrid system total export energy (MWh)") for row in success_rows])
    total_curt = nansum([row.get("Hybrid VRE curtailment energy (MWh)") for row in success_rows])
    no_psh_export = nansum([row.get("Counterfactual VRE export without PSH (MWh)") for row in success_rows])
    no_psh_curt = nansum([row.get("Counterfactual VRE curtailment without PSH (MWh)") for row in success_rows])
    no_psh_revenue = nansum([row.get("Counterfactual VRE revenue without PSH (EUR)") for row in success_rows])
    gross_export_revenue = nansum([row.get("_hybrid_export_revenue") for row in success_rows])
    psh_generation_revenue = nansum([row.get("_psh_generation_revenue") for row in success_rows])
    psh_pumping_cost = nansum([row.get("_psh_pumping_cost") for row in success_rows])
    psh_gen = nansum([row.get("PSH total generation (MWh)") for row in success_rows])
    psh_pump = nansum([row.get("PSH total pumping (MWh)") for row in success_rows])
    curtailment_reduction = nansum([row.get("Curtailment reduction by PSH (MWh)") for row in success_rows])
    standalone_profit = nansum([row.get("Standalone PSH annual net arbitrage profit (EUR/yr)") for row in success_rows])
    psh_sacrifice = nansum([row.get("PSH arbitrage sacrifice (EUR/yr)") for row in success_rows])
    annualized_cost_sum = nansum([
        row.get("Annualized investment (EUR/yr)") + row.get("Annualized O&M (EUR/yr)")
        for row in success_rows
    ])

    raw_metrics["Average electricity price (EUR/MWh)"] = safe_div(
        nansum([row.get("_price_hour_sum") for row in success_rows]),
        total_hours
    )
    raw_metrics["Average daily price spread (EUR/MWh)"] = safe_div(
        nansum([row.get("_daily_spread_weighted_sum") for row in success_rows]),
        nansum([row.get("_daily_spread_weight") for row in success_rows])
    )
    raw_metrics["Hybrid VRE curtailment rate"] = safe_div(total_curt, total_avail)
    raw_metrics["Hybrid system export sold-energy capture price (EUR/MWh_exported)"] = safe_div(gross_export_revenue, total_export)
    raw_metrics["Counterfactual VRE curtailment rate without PSH"] = safe_div(no_psh_curt, total_avail)
    raw_metrics["Counterfactual VRE sold-energy capture price without PSH (EUR/MWh_exported)"] = safe_div(no_psh_revenue, no_psh_export)
    raw_metrics["Counterfactual VRE availability-based capture value without PSH (EUR/MWh_avail)"] = safe_div(no_psh_revenue, total_avail)
    raw_metrics["Hybrid system gross export revenue per available VRE (EUR/MWh_avail)"] = safe_div(gross_export_revenue, total_avail)
    raw_metrics["Hybrid system net electricity value per available VRE (EUR/MWh_avail)"] = safe_div(
        nansum([row.get("_hybrid_net_electricity_value") for row in success_rows]),
        total_avail
    )
    raw_metrics["PSH-enabled system value uplift per available VRE (EUR/MWh_avail)"] = safe_div(
        gross_export_revenue - no_psh_revenue,
        total_avail
    )
    raw_metrics["PSH-enabled system value uplift ratio"] = safe_div(gross_export_revenue - no_psh_revenue, no_psh_revenue)
    raw_metrics["Curtailment reduction by PSH ratio"] = safe_div(curtailment_reduction, no_psh_curt)
    raw_metrics["PSH arbitrage sacrifice ratio"] = safe_div(psh_sacrifice, standalone_profit) if standalone_profit > 0 else np.nan
    raw_metrics["Hybrid PSH generation sold-energy capture price (EUR/MWh_gen)"] = safe_div(psh_generation_revenue, psh_gen)
    raw_metrics["Hybrid PSH pumping purchase capture price (EUR/MWh_pump)"] = safe_div(psh_pumping_cost, psh_pump)
    raw_metrics["Hybrid PSH efficiency-adjusted captured spread (EUR/MWh_gen)"] = safe_div(
        psh_generation_revenue - psh_pumping_cost,
        psh_gen
    )
    raw_metrics["LCOE (EUR/kWh)"] = safe_div(annualized_cost_sum, total_export * 1000.0) if total_export > 1e-9 else np.nan
    raw_metrics["Hybrid PSH equivalent full cycles"] = safe_div(
        raw_metrics["PSH total generation (MWh)"],
        P_g_max * storage_duration_h
    )

    if discount_rate > 0:
        pv_factor = (1 - (1 + discount_rate) ** (-LIFE_PSH_YR)) / discount_rate
    else:
        pv_factor = LIFE_PSH_YR
    avg_current_case_psh_profit = raw_metrics["Current-case PSH annual net arbitrage profit (EUR/yr)"]
    breakeven_capex_total = avg_current_case_psh_profit * pv_factor
    break_even_initial_investment = breakeven_capex_total / P_g_max / 1e6 if P_g_max > 0 else np.nan
    raw_metrics["Break-even initial investment (MEUR/MW)"] = break_even_initial_investment
    raw_metrics["Arbitrage-based break-even PSH initial investment (MEUR/MW)"] = break_even_initial_investment
    return raw_metrics


def convert_metric_names(raw_metrics, metric_name_map, extra_metrics):
    converted = {}
    for original_metric in ORIGINAL_METRICS:
        converted[metric_name_map[original_metric]] = raw_metrics.get(original_metric, np.nan)
    for metric in extra_metrics:
        converted[metric] = raw_metrics.get(metric, np.nan)
    return converted


def get_metric_order(metric_name_map, extra_metrics):
    return [
        metric_name_map[metric]
        for metric in ORIGINAL_METRICS
        if metric not in OUTPUT_OMITTED_METRICS
    ] + extra_metrics


def rows_to_metric_table(rows, metric_order):
    data = {"Metric": metric_order}
    for row in rows:
        column_name = row.get("Indicator", f"Case_{len(data)}")
        data[column_name] = [row.get(metric, np.nan) for metric in metric_order]
    return pd.DataFrame(data)


def sanitize_sheet_name(name, used_names):
    invalid_chars = "[]:*?/\\"
    safe_name = "".join("_" if char in invalid_chars else char for char in str(name)).strip()
    safe_name = safe_name[:31] or "Sheet"
    base_name = safe_name
    suffix = 1
    while safe_name in used_names:
        suffix_text = f"_{suffix}"
        safe_name = f"{base_name[:31 - len(suffix_text)]}{suffix_text}"
        suffix += 1
    used_names.add(safe_name)
    return safe_name


def build_metric_mapping():
    aggregation_rules = {
        "Indicator": "Case identifier; not aggregated.",
        "Country": "Country identifier; not aggregated.",
        "Target years": "Single year in year-by-year file; configured target-year label in average annual file.",
        "Number of years": "1 for year-by-year file; len(TARGET_YEARS) for average annual file.",
        "Total hours": "Single-year hours in year-by-year file; sum of target-year hours in average annual file.",
        "Optimization type": "Describes single-year dispatch or aggregation from independent yearly dispatch runs.",
        "Case name": "Case identifier containing year or Avg label and fixed wind/PV capacity.",
        "Wind capacity (MW)": "Fixed capacity for the case; not averaged.",
        "PV capacity (MW)": "Fixed capacity for the case; not averaged.",
        "LCOE (EUR/kWh)": "Recomputed from multi-year total annualized cost divided by multi-year total export energy.",
        "Break-even initial investment (MEUR/MW)": "Original formula using average annual current-case PSH net arbitrage profit.",
        "Arbitrage-based break-even PSH initial investment (MEUR/MW)": "Original formula using average annual current-case PSH net arbitrage profit.",
        "Average electricity price (EUR/MWh)": "Weighted by hourly observations across target years.",
        "Average daily price spread (EUR/MWh)": "Weighted by number of full daily observations across target years.",
        "Hybrid VRE curtailment rate": "sum(hybrid VRE curtailment energy) / sum(available VRE energy).",
        "Hybrid system export sold-energy capture price (EUR/MWh_exported)": "sum(hybrid export revenue) / sum(hybrid export energy).",
        "Counterfactual VRE curtailment rate without PSH": "sum(counterfactual curtailment energy) / sum(available VRE energy).",
        "Counterfactual VRE sold-energy capture price without PSH (EUR/MWh_exported)": "sum(counterfactual VRE revenue) / sum(counterfactual VRE export energy).",
        "Counterfactual VRE availability-based capture value without PSH (EUR/MWh_avail)": "sum(counterfactual VRE revenue) / sum(available VRE energy).",
        "Hybrid system gross export revenue per available VRE (EUR/MWh_avail)": "sum(hybrid gross export revenue) / sum(available VRE energy).",
        "Hybrid system net electricity value per available VRE (EUR/MWh_avail)": "sum(hybrid gross export revenue - PSH pumping cost) / sum(available VRE energy).",
        "PSH-enabled system value uplift per available VRE (EUR/MWh_avail)": "sum(hybrid gross export revenue - counterfactual VRE revenue) / sum(available VRE energy).",
        "PSH-enabled system value uplift ratio": "sum(hybrid gross export revenue - counterfactual VRE revenue) / sum(counterfactual VRE revenue).",
        "Curtailment reduction by PSH ratio": "sum(curtailment reduction by PSH) / sum(counterfactual VRE curtailment without PSH).",
        "PSH arbitrage sacrifice ratio": "sum(PSH arbitrage sacrifice) / sum(standalone PSH annual net arbitrage profit).",
        "Hybrid PSH generation sold-energy capture price (EUR/MWh_gen)": "sum(PSH generation revenue) / sum(PSH generation energy).",
        "Hybrid PSH pumping purchase capture price (EUR/MWh_pump)": "sum(PSH pumping purchase cost) / sum(PSH pumping energy).",
        "Hybrid PSH equivalent full cycles": "Average annual PSH generation divided by PSH deliverable energy capacity.",
        "Hybrid PSH efficiency-adjusted captured spread (EUR/MWh_gen)": "sum(PSH generation revenue - PSH pumping cost) / sum(PSH generation energy).",
        "Solve time (s)": "Sum of annual solve times in average annual file.",
        "MIP Gap": "Maximum annual MIP gap in average annual file.",
    }

    rows = []
    for metric in ORIGINAL_METRICS:
        default_rule = (
            "Arithmetic mean of independent annual results for annual-scale EUR/MWh quantities."
            if metric in SCALE_METRICS
            else "See notes; metadata or recomputed weighted/aggregated metric."
        )
        rows.append({
            "Original metric name": metric,
            "Year-by-year metric name": YEAR_BY_YEAR_METRIC_NAMES[metric],
            "Average annual metric name": AVERAGE_ANNUAL_METRIC_NAMES[metric],
            "Aggregation rule": aggregation_rules.get(metric, default_rule),
            "Notes": "Original model and single-year metric formula retained; average annual file is aggregated from annual runs.",
        })
    rows.extend([
        {
            "Original metric name": "",
            "Year-by-year metric name": "Solve status",
            "Average annual metric name": "Solve status",
            "Aggregation rule": "Solved only if all target-year dispatch runs solved with a feasible solution.",
            "Notes": "Additional diagnostic metric.",
        },
        {
            "Original metric name": "",
            "Year-by-year metric name": "Error message",
            "Average annual metric name": "Error message",
            "Aggregation rule": "Records failure detail when a run fails.",
            "Notes": "Additional diagnostic metric.",
        },
        {
            "Original metric name": "",
            "Year-by-year metric name": "",
            "Average annual metric name": "Average MIP gap across target years",
            "Aggregation rule": "Arithmetic mean of annual MIP gaps.",
            "Notes": "Optional diagnostic metric requested in addition to maximum MIP gap.",
        },
    ])
    metric_mapping_df = pd.DataFrame(rows)
    return metric_mapping_df[
        ~metric_mapping_df["Original metric name"].isin(OUTPUT_OMITTED_METRICS)
    ].reset_index(drop=True)


def write_results_to_excel(year_by_year_results, average_annual_results, year_by_year_path, average_annual_path):
    metric_mapping_df = build_metric_mapping()
    year_metric_order = get_metric_order(YEAR_BY_YEAR_METRIC_NAMES, ANNUAL_EXTRA_METRICS)
    avg_metric_order = get_metric_order(AVERAGE_ANNUAL_METRIC_NAMES, AVERAGE_EXTRA_METRICS)

    used_sheet_names = {"Metric_mapping"}
    with pd.ExcelWriter(year_by_year_path, engine="openpyxl", mode="w") as writer:
        for country, rows in year_by_year_results.items():
            sheet_name = sanitize_sheet_name(country, used_sheet_names)
            rows_to_metric_table(rows, year_metric_order).to_excel(
                writer, sheet_name=sheet_name, index=False, header=False
            )
        metric_mapping_df.to_excel(writer, sheet_name="Metric_mapping", index=False, header=False)

    used_sheet_names = {"Metric_mapping"}
    with pd.ExcelWriter(average_annual_path, engine="openpyxl", mode="w") as writer:
        for country, rows in average_annual_results.items():
            sheet_name = sanitize_sheet_name(country, used_sheet_names)
            rows_to_metric_table(rows, avg_metric_order).to_excel(
                writer, sheet_name=sheet_name, index=False, header=False
            )
        metric_mapping_df.to_excel(writer, sheet_name="Metric_mapping", index=False, header=False)


# ===================== 2) READ DATA =====================
data_file = MODEL_INPUT_FILE
year_data = load_target_year_data(data_file, TARGET_YEARS)

# Parse country range from the first target year's wind sheet to preserve the original row selection.
coun_start, coun_end = coun
base_country_df = year_data[TARGET_YEARS[0]]["wind"]
if coun_start < 1 or coun_end > len(base_country_df) or coun_start > coun_end:
    raise ValueError(
        f"Invalid country range {coun}; valid 1-based range is 1 to {len(base_country_df)}."
    )
countries = base_country_df.iloc[coun_start-1:coun_end, 0].tolist()
print(f"Target years: {TARGET_YEARS} ({target_years_label}), years={n_years}")
print(f"Processing {len(countries)} countries (from #{coun_start} to #{coun_end}): {countries}")
print(f"Solver time limit set to: {TIME_LIMIT_SECONDS} seconds")

# ===================== 3) PROCESSING LOOP =====================
year_by_year_results = {}
average_annual_results = {}
successful_solve_count = 0
failed_solve_count = 0

w_range = np.arange(W_min, W_max + W_step / 1000, W_step)
s_range = np.arange(S_min, S_max + S_step / 1000, S_step)

for idx, country in enumerate(countries):
    print(f"\n{'=' * 10} Processing country {idx + 1}/{len(countries)}: {country} {'=' * 10}")
    country_year_rows = []
    country_average_rows = []
    standalone_psh_profit_by_year = {year: np.nan for year in TARGET_YEARS}

    for P_w_cap in w_range:
        P_w_cap = round(P_w_cap, 4)
        for P_s_cap in s_range:
            P_s_cap = round(P_s_cap, 4)
            annual_results = []
            print(
                f"  [Case] Wind={P_w_cap} MW, PV={P_s_cap} MW | "
                f"running {len(TARGET_YEARS)} independent yearly dispatch problems"
            )

            for year in TARGET_YEARS:
                try:
                    raw_metrics, updated_standalone_profit = run_one_year_dispatch(
                        country, year, P_w_cap, P_s_cap, year_data,
                        standalone_psh_profit_by_year.get(year, np.nan)
                    )
                    if P_w_cap == 0 and P_s_cap == 0 and pd.notna(updated_standalone_profit):
                        standalone_psh_profit_by_year[year] = updated_standalone_profit
                except Exception as exc:
                    raw_metrics = create_failed_annual_metrics(
                        country, year, P_w_cap, P_s_cap, str(exc)
                    )

                if raw_metrics.get("_success"):
                    successful_solve_count += 1
                    objective_proxy = raw_metrics.get("Net annualized benefit (EUR/yr)", np.nan)
                    print(
                        f"    [Solved] country={country}, year={year}, wind={P_w_cap}, pv={P_s_cap}, "
                        f"status={raw_metrics.get('Solve status')}, time={raw_metrics.get('Solve time (s)'):.1f}s, "
                        f"gap={raw_metrics.get('MIP Gap'):.4g}, net_benefit={objective_proxy:.2f}"
                    )
                else:
                    failed_solve_count += 1
                    print(
                        f"    [Failed] country={country}, year={year}, wind={P_w_cap}, pv={P_s_cap}, "
                        f"reason={raw_metrics.get('Error message')}"
                    )

                annual_results.append(raw_metrics)
                country_year_rows.append(
                    convert_metric_names(raw_metrics, YEAR_BY_YEAR_METRIC_NAMES, ANNUAL_EXTRA_METRICS)
                )

            average_raw_metrics = aggregate_annual_metrics(annual_results, TARGET_YEARS)
            country_average_rows.append(
                convert_metric_names(average_raw_metrics, AVERAGE_ANNUAL_METRIC_NAMES, AVERAGE_EXTRA_METRICS)
            )

    year_by_year_results[country] = country_year_rows
    average_annual_results[country] = country_average_rows

    try:
        write_results_to_excel(
            year_by_year_results,
            average_annual_results,
            year_by_year_output_file,
            average_annual_output_file
        )
        elapsed_total = time.time() - program_start_time
        elapsed_str = str(datetime.timedelta(seconds=int(elapsed_total)))
        print(f"  [Saved] Results through country {country}. Runtime: {elapsed_str}")
    except Exception as exc:
        print(f"  [Warning] Failed to write Excel after country {country}: {exc}")

total_runtime = time.time() - program_start_time
total_runtime_str = str(datetime.timedelta(seconds=int(total_runtime)))
print("\nAll tasks completed.")
print(f"Total runtime: {total_runtime_str}")
print(f"Year-by-year results saved to: {year_by_year_output_file}")
print(f"Average annual results saved to: {average_annual_output_file}")
print(f"Successful yearly solves: {successful_solve_count}")
print(f"Failed yearly solves: {failed_solve_count}")
