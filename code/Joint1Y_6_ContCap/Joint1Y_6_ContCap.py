# @Time : 2026/1/7
# @Author : Jianyang Sun (Modified by AI - Joint6Y continuous capacity)
# @File : Joint continuous-capacity configuration

# -*- coding: utf-8 -*-
import pandas as pd
import gurobipy as gp
from gurobipy import GRB
import time
import numpy as np
import os
import datetime

import sys
from pathlib import Path

# Locate shared paths from this script, independent of the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "code"))
from common.paths import MODEL_INPUT_FILE

# ===================== 1) USER PARAMETERS =====================
TARGET_YEARS = [2019, 2020, 2021, 2022, 2023, 2024]
if not TARGET_YEARS:
    raise ValueError("TARGET_YEARS must contain at least one year.")
dt = 1.0  # 1 hour
coun = (1, 2)  # Country range: (start, end), e.g. (1,3) processes countries 1-3

# --- Wind/PV capacity decision variable bounds (MW) ---
WIND_CAPACITY_MIN_MW = 0.0
WIND_CAPACITY_MAX_MW = 6
PV_CAPACITY_MIN_MW = 0.0
PV_CAPACITY_MAX_MW = 6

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

# Grid limits
P_exp_max = 1
P_imp_max = 1

discount_rate = 0.05


def CRF(i, n):
    if i == 0:
        return 1 / n
    return (i * (1 + i) ** n) / ((1 + i) ** n - 1)


def safe_div(numerator, denominator):
    if denominator is None or abs(denominator) < 1e-12:
        return np.nan
    return numerator / denominator


def target_years_label(target_years):
    if len(target_years) > 1 and target_years == list(range(target_years[0], target_years[-1] + 1)):
        return f"{target_years[0]}-{target_years[-1]}"
    return ", ".join(str(year) for year in target_years)


def required_sheet_names(target_years):
    return [str(year) for year in target_years]


def extract_year_sheet_profile(year_df, data_type, year):
    row_prefix = {"wind": "Wind", "pv": "PV", "price": "Price"}[data_type]
    prefix = f"{row_prefix}_"
    labels = year_df.iloc[:, 0].astype(str).str.strip()
    matching_rows = labels.str.lower().str.startswith(prefix.lower())
    profile_df = year_df.loc[matching_rows].copy()
    if profile_df.empty:
        raise ValueError(f"Data check failed: missing rows with prefix '{prefix}' in sheet '{year}'.")

    normalized_countries = labels.loc[matching_rows].str[len(prefix):].str.strip()
    if normalized_countries.empty or normalized_countries.eq("").any():
        raise ValueError(f"Data check failed: invalid country labels with prefix '{prefix}' in sheet '{year}'.")
    if normalized_countries.duplicated().any():
        duplicates = normalized_countries[normalized_countries.duplicated()].tolist()
        raise ValueError(
            f"Data check failed: duplicate country labels with prefix '{prefix}' in sheet '{year}': {duplicates}."
        )

    profile_df.iloc[:, 0] = normalized_countries.to_numpy()
    return profile_df.reset_index(drop=True)


def load_yearly_data(excel_file, target_years):
    yearly_data = {}
    for year in target_years:
        sheet_name = str(year)
        year_df = pd.read_excel(excel_file, sheet_name=sheet_name, header=0)
        yearly_data[f"wind{year}"] = extract_year_sheet_profile(year_df, "wind", sheet_name)
        yearly_data[f"pv{year}"] = extract_year_sheet_profile(year_df, "pv", sheet_name)
        yearly_data[f"price{year}"] = extract_year_sheet_profile(year_df, "price", sheet_name)
    return yearly_data


def get_country_series(df, country, sheet_name, year):
    country_col = df.iloc[:, 0].astype(str).str.strip()
    country_key = str(country).strip()
    matched_rows = df.index[country_col == country_key].tolist()
    if not matched_rows:
        raise ValueError(
            f"Data check failed: country '{country}' is missing in sheet '{sheet_name}' for year {year}."
        )
    if len(matched_rows) > 1:
        raise ValueError(
            f"Data check failed: country '{country}' appears multiple times in sheet '{sheet_name}' for year {year}."
        )

    raw_series = df.loc[matched_rows[0]].iloc[1:]
    numeric_series = pd.to_numeric(raw_series, errors="coerce")
    if numeric_series.isna().any():
        bad_columns = numeric_series.index[numeric_series.isna()].tolist()[:5]
        raise ValueError(
            f"Data check failed: non-numeric or missing values for country '{country}', "
            f"year {year}, sheet '{sheet_name}', columns {bad_columns}."
        )
    return numeric_series.astype(float).to_numpy()


def average_daily_price_spread(price_series, country, year=None):
    context = f"country '{country}'"
    if year is not None:
        context += f", year {year}"
    if len(price_series) < 24:
        return np.nan
    if len(price_series) % 24 != 0:
        raise ValueError(
            f"Data check failed: price length for {context} is {len(price_series)}, "
            "which is not divisible by 24 for daily spread calculation."
        )
    daily_price = price_series.reshape(len(price_series) // 24, 24)
    return float(np.mean(np.max(daily_price, axis=1) - np.min(daily_price, axis=1)))


def sanitize_excel_sheet_name(name, used_names):
    sheet_name = str(name).strip()
    for invalid_char in ["\\", "/", "*", "?", ":", "[", "]"]:
        sheet_name = sheet_name.replace(invalid_char, "_")
    if not sheet_name:
        sheet_name = "country"
    sheet_name = sheet_name[:31]

    base_name = sheet_name
    suffix = 1
    while sheet_name in used_names:
        suffix_text = f"_{suffix}"
        sheet_name = f"{base_name[:31 - len(suffix_text)]}{suffix_text}"
        suffix += 1
    used_names.add(sheet_name)
    return sheet_name


def build_hour_index_columns(year_slices, yearly_hours, total_hours):
    year_col = np.empty(total_hours, dtype=int)
    hour_in_year_col = np.empty(total_hours, dtype=int)

    for year, (start_idx, end_idx) in year_slices.items():
        hours_this_year = yearly_hours[year]
        if end_idx - start_idx != hours_this_year:
            raise ValueError(
                f"Year slice check failed for {year}: slice length={end_idx - start_idx}, "
                f"yearly_hours={hours_this_year}."
            )
        year_col[start_idx:end_idx] = year
        hour_in_year_col[start_idx:end_idx] = np.arange(1, hours_this_year + 1)

    hour_in_full_horizon_col = np.arange(1, total_hours + 1)
    return year_col, hour_in_year_col, hour_in_full_horizon_col


def check_total(country, label, actual, expected, tolerance=1e-5):
    if np.isnan(actual) or np.isnan(expected):
        return
    allowed = tolerance * max(1.0, abs(expected))
    diff = abs(actual - expected)
    if diff > allowed:
        print(
            f"  [Warning] Dispatch consistency check failed for {country}, {label}: "
            f"dispatch={actual:.6f}, expected={expected:.6f}, diff={diff:.6g}."
        )


def build_country_profiles(country, yearly_data):
    wind_parts = []
    pv_parts = []
    price_parts = []
    year_slices = {}
    yearly_hours = {}
    cursor = 0

    for year in TARGET_YEARS:
        wind_sheet = f"wind{year}"
        pv_sheet = f"pv{year}"
        price_sheet = f"price{year}"

        wind_series = get_country_series(yearly_data[wind_sheet], country, wind_sheet, year)
        pv_series = get_country_series(yearly_data[pv_sheet], country, pv_sheet, year)
        price_series = get_country_series(yearly_data[price_sheet], country, price_sheet, year)

        lengths = {
            wind_sheet: len(wind_series),
            pv_sheet: len(pv_series),
            price_sheet: len(price_series),
        }
        if len(set(lengths.values())) != 1:
            raise ValueError(
                f"Data check failed: country '{country}', year {year}, wind/PV/price lengths differ: {lengths}."
            )

        hours_this_year = len(wind_series)
        start_idx = cursor
        end_idx = cursor + hours_this_year
        year_slices[year] = (start_idx, end_idx)
        yearly_hours[year] = hours_this_year
        cursor = end_idx

        wind_parts.append(wind_series)
        pv_parts.append(pv_series)
        price_parts.append(price_series)

    wind_profile = np.concatenate(wind_parts)
    pv_profile = np.concatenate(pv_parts)
    price = np.concatenate(price_parts)
    total_hours = len(price)

    if len(wind_profile) != len(pv_profile) or len(wind_profile) != len(price):
        raise ValueError(
            f"Data check failed: country '{country}' concatenated wind/PV/price lengths differ "
            f"(wind={len(wind_profile)}, pv={len(pv_profile)}, price={len(price)})."
        )

    expected_total_hours = sum(yearly_hours.values())
    if total_hours != expected_total_hours:
        raise ValueError(
            f"Data check failed: country '{country}' total_hours={total_hours}, "
            f"but sum of yearly hours={expected_total_hours}."
        )

    return wind_profile, pv_profile, price, total_hours, year_slices, yearly_hours


# Costs
CAPEX_WIND_EUR_PER_MW, FOM_WIND_EUR_PER_MW_YR, LIFE_WIND_YR = 1.17e6, 17188, 27
CAPEX_PV_EUR_PER_MW, FOM_PV_EUR_PER_MW_YR, LIFE_PV_YR = 0.49e6, 10580, 35
CAPEX_PSH_EUR_PER_MW, FOM_PSH_EUR_PER_MW_YR, LIFE_PSH_YR = 0, 8507, 50

ANN_CAPEX_WIND_PER_MW_YR = CAPEX_WIND_EUR_PER_MW * CRF(discount_rate, LIFE_WIND_YR)
ANN_CAPEX_PV_PER_MW_YR = CAPEX_PV_EUR_PER_MW * CRF(discount_rate, LIFE_PV_YR)
ANN_CAPEX_PSH_PER_MW_YR = CAPEX_PSH_EUR_PER_MW * CRF(discount_rate, LIFE_PSH_YR)

def get_country_year_profiles(country, year, yearly_data):
    wind_sheet = f"wind{year}"
    pv_sheet = f"pv{year}"
    price_sheet = f"price{year}"
    wind_series = get_country_series(yearly_data[wind_sheet], country, wind_sheet, year)
    pv_series = get_country_series(yearly_data[pv_sheet], country, pv_sheet, year)
    price_series = get_country_series(yearly_data[price_sheet], country, price_sheet, year)

    lengths = {
        wind_sheet: len(wind_series),
        pv_sheet: len(pv_series),
        price_sheet: len(price_series),
    }
    if len(set(lengths.values())) != 1:
        raise ValueError(f"Data check failed: country '{country}', year {year}, wind/PV/price lengths differ: {lengths}.")
    return wind_series, pv_series, price_series


def solve_one_country_year(country, year, yearly_data):
    wind_pu_raw, solar_pu_raw, price = get_country_year_profiles(country, year, yearly_data)
    total_hours = len(price)

    m = gp.Model("WS_PSH_Joint1Y_ContCap_MILP")
    m.setParam("OutputFlag", 0)
    m.setParam("MIPGap", 0.01)
    m.setParam("TimeLimit", TIME_LIMIT_SECONDS)

    wind_capacity_mw = m.addVar(
        lb=WIND_CAPACITY_MIN_MW,
        ub=WIND_CAPACITY_MAX_MW,
        vtype=GRB.CONTINUOUS,
        name="wind_capacity_mw"
    )
    pv_capacity_mw = m.addVar(
        lb=PV_CAPACITY_MIN_MW,
        ub=PV_CAPACITY_MAX_MW,
        vtype=GRB.CONTINUOUS,
        name="pv_capacity_mw"
    )

    Pw_u = m.addVars(total_hours, lb=0)
    Ps_u = m.addVars(total_hours, lb=0)
    Cw = m.addVars(total_hours, lb=0)
    Cs = m.addVars(total_hours, lb=0)
    Pg = m.addVars(total_hours, lb=0)
    Pp = m.addVars(total_hours, lb=0)
    E = m.addVars(total_hours + 1, lb=0)
    Pgrid = m.addVars(total_hours, lb=-GRB.INFINITY)
    z = m.addVars(total_hours, vtype=GRB.BINARY)

    m.addConstrs((Pw_u[t] + Cw[t] == wind_capacity_mw * float(wind_pu_raw[t]) for t in range(total_hours)))
    m.addConstrs((Ps_u[t] + Cs[t] == pv_capacity_mw * float(solar_pu_raw[t]) for t in range(total_hours)))
    m.addConstrs((Pgrid[t] == Pw_u[t] + Ps_u[t] + Pg[t] - Pp[t] for t in range(total_hours)))
    m.addConstrs((Pgrid[t] <= P_exp_max for t in range(total_hours)))
    m.addConstrs((Pgrid[t] >= -P_imp_max for t in range(total_hours)))
    m.addConstrs((Pg[t] <= P_g_max * z[t] for t in range(total_hours)))
    m.addConstrs((Pp[t] <= P_p_max * (1 - z[t]) for t in range(total_hours)))

    m.addConstr(E[0] == E_init)
    m.addConstr(E[total_hours] == E[0])
    m.addConstrs((E[t + 1] == E[t] + eta_rt * Pp[t] * dt - Pg[t] * dt for t in range(total_hours)))
    m.addConstrs((E[t] <= E_max for t in range(total_hours + 1)))

    annualized_investment_expr = (
        ANN_CAPEX_WIND_PER_MW_YR * wind_capacity_mw
        + ANN_CAPEX_PV_PER_MW_YR * pv_capacity_mw
        + ANN_CAPEX_PSH_PER_MW_YR * P_g_max
    )
    annual_om_expr = (
        FOM_WIND_EUR_PER_MW_YR * wind_capacity_mw
        + FOM_PV_EUR_PER_MW_YR * pv_capacity_mw
        + FOM_PSH_EUR_PER_MW_YR * P_g_max
    )
    electricity_revenue_expr = gp.quicksum(
        price[t] * Pgrid[t] * dt
        - 0.01 * (Pg[t] + Pp[t]) * dt
        for t in range(total_hours)
    )
    m.setObjective(electricity_revenue_expr - annualized_investment_expr - annual_om_expr, GRB.MAXIMIZE)

    t0 = time.time()
    m.optimize()
    solve_time = time.time() - t0

    if m.SolCount == 0:
        status = f"Infeasible/NoSol: {m.Status}"
        m.dispose()
        return {
            "Country": country,
            "Year": year,
            "Hours in year": total_hours,
            "Solve status": status,
            "Solve time (s)": solve_time,
            "MIP Gap": np.nan,
        }

    def get_X(v_dict):
        return np.array([v_dict[t].X for t in range(total_hours)])

    try:
        current_gap = m.MIPGap
    except Exception:
        current_gap = np.nan

    P_w_cap = wind_capacity_mw.X
    P_s_cap = pv_capacity_mw.X

    v_Pw_av = P_w_cap * wind_pu_raw
    v_Ps_av = P_s_cap * solar_pu_raw
    v_Pw_u = get_X(Pw_u)
    v_Ps_u = get_X(Ps_u)
    v_Cw = get_X(Cw)
    v_Cs = get_X(Cs)
    v_Pgrid = get_X(Pgrid)
    v_Pg = get_X(Pg)
    v_Pp = get_X(Pp)
    export_series = np.maximum(v_Pgrid, 0.0)
    available_vre = v_Pw_av + v_Ps_av

    total_avail = np.sum(available_vre) * dt
    total_curt = np.sum(v_Cw + v_Cs) * dt
    total_export = np.sum(export_series) * dt
    psh_gen = np.sum(v_Pg) * dt
    psh_pump = np.sum(v_Pp) * dt

    export_no_psh_series = np.where(price > 0, np.minimum(available_vre, P_exp_max), 0.0)
    curt_no_psh_series = available_vre - export_no_psh_series
    export_no_psh = np.sum(export_no_psh_series) * dt
    curt_no_psh = np.sum(curt_no_psh_series) * dt
    revenue_no_psh = np.sum(price * export_no_psh_series) * dt

    elec_rev = np.sum(price * v_Pgrid) * dt
    gross_export_revenue = np.sum(price * export_series) * dt
    psh_generation_revenue = np.sum(price * v_Pg) * dt
    psh_pumping_electricity_cost = np.sum(price * v_Pp) * dt
    wind_used_energy = np.sum(v_Pw_u) * dt
    pv_used_energy = np.sum(v_Ps_u) * dt
    avg_price = np.mean(price)
    psh_deliverable_energy_capacity = P_g_max * storage_duration_h

    ann_inv = (
        ANN_CAPEX_WIND_PER_MW_YR * P_w_cap
        + ANN_CAPEX_PV_PER_MW_YR * P_s_cap
        + ANN_CAPEX_PSH_PER_MW_YR * P_g_max
    )
    ann_om = (
        FOM_WIND_EUR_PER_MW_YR * P_w_cap
        + FOM_PV_EUR_PER_MW_YR * P_s_cap
        + FOM_PSH_EUR_PER_MW_YR * P_g_max
    )
    current_case_psh_net_arbitrage_profit = psh_generation_revenue - psh_pumping_electricity_cost - FOM_PSH_EUR_PER_MW_YR * P_g_max

    metrics = {
        "Country": country,
        "Year": year,
        "Wind capacity (MW)": P_w_cap,
        "PV capacity (MW)": P_s_cap,
        "Electricity revenue in this year (EUR)": elec_rev,
        "Available VRE energy in this year (MWh)": total_avail,
        "Hybrid system export energy in this year (MWh)": total_export,
        "Hybrid VRE curtailment energy in this year (MWh)": total_curt,
        "Hybrid VRE curtailment rate in this year": safe_div(total_curt, total_avail),
        "Counterfactual VRE export without PSH in this year (MWh)": export_no_psh,
        "Counterfactual VRE curtailment without PSH in this year (MWh)": curt_no_psh,
        "Counterfactual VRE curtailment rate without PSH in this year": safe_div(curt_no_psh, total_avail),
        "Counterfactual VRE revenue without PSH in this year (EUR)": revenue_no_psh,
        "Hybrid export capture price in this year (EUR/MWh_exported)": safe_div(gross_export_revenue, total_export),
        "Counterfactual VRE capture price in this year (EUR/MWh_exported)": safe_div(revenue_no_psh, export_no_psh),
        "PSH generation in this year (MWh)": psh_gen,
        "PSH pumping in this year (MWh)": psh_pump,
        "PSH generation capture price in this year (EUR/MWh_gen)": safe_div(psh_generation_revenue, psh_gen),
        "PSH pumping purchase capture price in this year (EUR/MWh_pump)": safe_div(psh_pumping_electricity_cost, psh_pump),
        "PSH equivalent full cycles in this year": safe_div(psh_gen, psh_deliverable_energy_capacity),
        "Average electricity price in this year (EUR/MWh)": avg_price,
        "Average daily price spread in this year (EUR/MWh)": average_daily_price_spread(price, country, year),
        "Hours in year": total_hours,
        "Annualized investment cost (EUR/yr)": ann_inv,
        "Annualized O&M cost (EUR/yr)": ann_om,
        "Net annualized benefit in this year (EUR/yr)": elec_rev - ann_inv - ann_om,
        "LCOE in this year (EUR/kWh)": safe_div(ann_inv + ann_om, total_export * 1000.0),
        "Counterfactual VRE availability-based capture value in this year (EUR/MWh_avail)": safe_div(revenue_no_psh, total_avail),
        "Hybrid system gross export revenue per available VRE in this year (EUR/MWh_avail)": safe_div(gross_export_revenue, total_avail),
        "Hybrid system net electricity value per available VRE in this year (EUR/MWh_avail)": safe_div(
            gross_export_revenue - psh_pumping_electricity_cost,
            total_avail
        ),
        "Curtailment reduction by PSH in this year (MWh)": curt_no_psh - total_curt,
        "Curtailment reduction by PSH ratio in this year": safe_div(curt_no_psh - total_curt, curt_no_psh),
        "Wind used-energy capture price in this year (EUR/MWh)": safe_div(np.sum(price * v_Pw_u) * dt, wind_used_energy),
        "PV used-energy capture price in this year (EUR/MWh)": safe_div(np.sum(price * v_Ps_u) * dt, pv_used_energy),
        "Wind capture rate in this year": safe_div(safe_div(np.sum(price * v_Pw_u) * dt, wind_used_energy), avg_price),
        "PV capture rate in this year": safe_div(safe_div(np.sum(price * v_Ps_u) * dt, pv_used_energy), avg_price),
        "Current-case PSH net arbitrage profit in this year (EUR)": current_case_psh_net_arbitrage_profit,
        "PSH efficiency-adjusted captured spread in this year (EUR/MWh_gen)": safe_div(
            psh_generation_revenue - psh_pumping_electricity_cost,
            psh_gen
        ),
        "Solve time (s)": solve_time,
        "MIP Gap": current_gap,
        "Solve status": "Optimal" if m.Status == GRB.OPTIMAL else "Time limit (feasible)",
        "Error message": "",
    }

    m.dispose()
    return metrics


METRIC_ORDER = [
    "Country",
    "Year",
    "Wind capacity (MW)",
    "PV capacity (MW)",
    "Electricity revenue in this year (EUR)",
    "Available VRE energy in this year (MWh)",
    "Hybrid system export energy in this year (MWh)",
    "Hybrid VRE curtailment energy in this year (MWh)",
    "Hybrid VRE curtailment rate in this year",
    "Counterfactual VRE export without PSH in this year (MWh)",
    "Counterfactual VRE curtailment without PSH in this year (MWh)",
    "Counterfactual VRE curtailment rate without PSH in this year",
    "Counterfactual VRE revenue without PSH in this year (EUR)",
    "Hybrid export capture price in this year (EUR/MWh_exported)",
    "Counterfactual VRE capture price in this year (EUR/MWh_exported)",
    "PSH generation in this year (MWh)",
    "PSH pumping in this year (MWh)",
    "PSH generation capture price in this year (EUR/MWh_gen)",
    "PSH pumping purchase capture price in this year (EUR/MWh_pump)",
    "PSH equivalent full cycles in this year",
    "Average electricity price in this year (EUR/MWh)",
    "Average daily price spread in this year (EUR/MWh)",
    "Hours in year",
    "Annualized investment cost (EUR/yr)",
    "Annualized O&M cost (EUR/yr)",
    "Net annualized benefit in this year (EUR/yr)",
    "LCOE in this year (EUR/kWh)",
    "Counterfactual VRE availability-based capture value in this year (EUR/MWh_avail)",
    "Hybrid system gross export revenue per available VRE in this year (EUR/MWh_avail)",
    "Hybrid system net electricity value per available VRE in this year (EUR/MWh_avail)",
    "Curtailment reduction by PSH in this year (MWh)",
    "Curtailment reduction by PSH ratio in this year",
    "Wind used-energy capture price in this year (EUR/MWh)",
    "PV used-energy capture price in this year (EUR/MWh)",
    "Wind capture rate in this year",
    "PV capture rate in this year",
    "Current-case PSH net arbitrage profit in this year (EUR)",
    "PSH efficiency-adjusted captured spread in this year (EUR/MWh_gen)",
    "Solve time (s)",
    "MIP Gap",
    "Solve status",
    "Error message",
]


def rows_to_country_sheet(year_metrics):
    data = {"Metric": METRIC_ORDER}
    for year in TARGET_YEARS:
        metrics = year_metrics.get(year, {})
        data[str(year)] = [metrics.get(metric, np.nan) for metric in METRIC_ORDER]
    return pd.DataFrame(data)


# ===================== 2) READ DATA =====================
print("Loading data...")
data_file = MODEL_INPUT_FILE
n_years = len(TARGET_YEARS)
target_years_text = target_years_label(TARGET_YEARS)
script_dir = os.path.dirname(os.path.abspath(__file__))
output_file = os.path.join(script_dir, "result_joint1y_6_contcap.xlsx")

try:
    excel_file = pd.ExcelFile(data_file)
except FileNotFoundError:
    print(f"Error: '{data_file}' file not found.")
    exit()

missing_sheets = [sheet for sheet in required_sheet_names(TARGET_YEARS) if sheet not in excel_file.sheet_names]
if missing_sheets:
    raise ValueError(f"Data check failed: missing required sheets: {missing_sheets}.")

yearly_data = load_yearly_data(excel_file, TARGET_YEARS)

coun_start, coun_end = coun
first_wind_sheet = f"wind{TARGET_YEARS[0]}"
base_country_df = yearly_data[first_wind_sheet]
if coun_start < 1 or coun_end > len(base_country_df) or coun_start > coun_end:
    raise ValueError(f"Invalid country range {coun}; valid 1-based range is 1 to {len(base_country_df)}.")

countries = base_country_df.iloc[coun_start - 1:coun_end, 0].tolist()
print(f"Processing {len(countries)} countries (from #{coun_start} to #{coun_end}): {countries}")
print(f"Target years: {target_years_text}; each year is optimized independently.")
print(f"Solver time limit set to: {TIME_LIMIT_SECONDS} seconds")

program_start_time = time.time()
country_results = {}

# ===================== 3) PROCESSING LOOP =====================
for idx, country in enumerate(countries):
    print(f"\n{'=' * 10} Processing country {idx + 1}/{len(countries)}: {country} {'=' * 10}")
    country_year_metrics = {}

    for year in TARGET_YEARS:
        try:
            metrics = solve_one_country_year(country, year, yearly_data)
            country_year_metrics[year] = metrics
            print(
                f"  [Solved] year={year}, Wind={metrics.get('Wind capacity (MW)', np.nan):.4f} MW, "
                f"PV={metrics.get('PV capacity (MW)', np.nan):.4f} MW, "
                f"status={metrics.get('Solve status')}, time={metrics.get('Solve time (s)', np.nan):.1f}s, "
                f"gap={metrics.get('MIP Gap', np.nan):.4g}"
            )
        except Exception as exc:
            country_year_metrics[year] = {
                "Country": country,
                "Year": year,
                "Solve status": "Failed",
                "Error message": str(exc),
            }
            print(f"  [Failed] year={year}, reason={exc}")

    country_results[country] = country_year_metrics
    elapsed_total = time.time() - program_start_time
    elapsed_str = str(datetime.timedelta(seconds=int(elapsed_total)))
    print(f"  [Stats] Program runtime: {elapsed_str}")
    print("-" * 50)

# ===================== 4) WRITE OUTPUT =====================
used_sheet_names = set()
with pd.ExcelWriter(output_file, engine="openpyxl", mode="w") as writer:
    for country, year_metrics in country_results.items():
        sheet_name = sanitize_excel_sheet_name(country, used_sheet_names)
        rows_to_country_sheet(year_metrics).to_excel(writer, sheet_name=sheet_name, index=False)

print("\nAll tasks completed.")
print(f"One-year independent optimization results saved to: {os.path.abspath(output_file)}")
