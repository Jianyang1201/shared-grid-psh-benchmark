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
from common.paths import MODEL_INPUT_FILE, JOINT6Y_SUMMARY

# ===================== 1) USER PARAMETERS =====================
TARGET_YEARS = [2019, 2020, 2021, 2022, 2023, 2024]
if not TARGET_YEARS:
    raise ValueError("TARGET_YEARS must contain at least one year.")
dt = 1.0  # 1 hour
coun = (1, 28)  # Country range: (start, end), e.g. (1,3) processes countries 1-3

# --- Wind/PV capacity decision variable bounds (MW) ---
WIND_CAPACITY_MIN_MW = 0
WIND_CAPACITY_MAX_MW = 6
PV_CAPACITY_MIN_MW = 0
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


def make_unique_labels(labels):
    label_counts = {}
    unique_labels = []
    for label in labels:
        base_label = str(label)
        label_counts[base_label] = label_counts.get(base_label, 0) + 1
        if label_counts[base_label] == 1:
            unique_labels.append(base_label)
        else:
            unique_labels.append(f"{base_label}_{label_counts[base_label]}")
    return unique_labels


def transpose_summary_output(summary_df):
    filtered_df = summary_df.drop(columns=["Case name", "Optimization type"], errors="ignore")
    if filtered_df.empty:
        return pd.DataFrame({"Metric": []})
    if "Country" in filtered_df.columns:
        transposed_df = filtered_df.set_index("Country").T
    else:
        transposed_df = filtered_df.T
    return transposed_df.rename_axis("Metric").reset_index()


def transpose_yearly_output(yearly_df):
    if yearly_df.empty:
        return pd.DataFrame({"Metric": []})
    if {"Country", "Year"}.issubset(yearly_df.columns):
        column_labels = yearly_df["Country"].astype(str) + "_" + yearly_df["Year"].astype(str)
        value_df = yearly_df.drop(columns=["Country", "Year"])
        transposed_df = value_df.T
        transposed_df.columns = make_unique_labels(column_labels)
    else:
        transposed_df = yearly_df.T
    return transposed_df.rename_axis("Metric").reset_index()


def write_summary_output_by_country(output_file, summary_output_df, countries):
    used_sheet_names = set()
    metric_columns = ["Metric"] if "Metric" in summary_output_df.columns else []
    written_sheet_count = 0

    with pd.ExcelWriter(output_file, engine="openpyxl", mode="w") as writer:
        for country in countries:
            country_key = str(country)
            if country_key not in summary_output_df.columns:
                continue
            sheet_df = summary_output_df[metric_columns + [country_key]]
            sheet_name = sanitize_excel_sheet_name(country_key, used_sheet_names)
            sheet_df.to_excel(writer, sheet_name=sheet_name, index=False)
            written_sheet_count += 1

        if written_sheet_count == 0:
            summary_output_df.to_excel(writer, sheet_name="summary_joint6y_contcap", index=False)


def write_yearly_output_by_country(output_file, yearly_output_df, countries):
    used_sheet_names = set()
    metric_columns = ["Metric"] if "Metric" in yearly_output_df.columns else []
    written_sheet_count = 0

    with pd.ExcelWriter(output_file, engine="openpyxl", mode="w") as writer:
        for country in countries:
            country_key = str(country)
            country_prefix = f"{country_key}_"
            country_columns = [
                column for column in yearly_output_df.columns
                if str(column).startswith(country_prefix)
            ]
            if not country_columns:
                continue
            sheet_df = yearly_output_df[metric_columns + country_columns]
            sheet_name = sanitize_excel_sheet_name(country_key, used_sheet_names)
            sheet_df.to_excel(writer, sheet_name=sheet_name, index=False)
            written_sheet_count += 1

        if written_sheet_count == 0:
            yearly_output_df.to_excel(writer, sheet_name="yearly_breakdown", index=False)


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


def psh_present_value_factor():
    if discount_rate > 0:
        return (1 - (1 + discount_rate) ** (-LIFE_PSH_YR)) / discount_rate
    return LIFE_PSH_YR


def psh_break_even_initial_investment(annual_net_arbitrage_profit):
    breakeven_capex_total = annual_net_arbitrage_profit * psh_present_value_factor()
    return breakeven_capex_total / P_g_max / 1e6 if P_g_max > 0 else np.nan


def solve_standalone_psh_dispatch(price_series, country):
    total_standalone_hours = len(price_series)
    sm = gp.Model(f"Standalone_PSH_Continuous_{country}")
    sm.setParam("OutputFlag", 0)
    sm.setParam("MIPGap", 0.01)
    sm.setParam("TimeLimit", TIME_LIMIT_SECONDS)

    Pg = sm.addVars(total_standalone_hours, lb=0)
    Pp = sm.addVars(total_standalone_hours, lb=0)
    E = sm.addVars(total_standalone_hours + 1, lb=0)
    Pgrid = sm.addVars(total_standalone_hours, lb=-GRB.INFINITY)
    z = sm.addVars(total_standalone_hours, vtype=GRB.BINARY)

    sm.addConstrs((Pgrid[t] == Pg[t] - Pp[t] for t in range(total_standalone_hours)))
    sm.addConstrs((Pgrid[t] <= P_exp_max for t in range(total_standalone_hours)))
    sm.addConstrs((Pgrid[t] >= -P_imp_max for t in range(total_standalone_hours)))
    sm.addConstrs((Pg[t] <= P_g_max * z[t] for t in range(total_standalone_hours)))
    sm.addConstrs((Pp[t] <= P_p_max * (1 - z[t]) for t in range(total_standalone_hours)))
    sm.addConstr(E[0] == E_init)
    sm.addConstr(E[total_standalone_hours] == E[0])
    sm.addConstrs(
        (E[t + 1] == E[t] + eta_rt * Pp[t] * dt - Pg[t] * dt for t in range(total_standalone_hours))
    )
    sm.addConstrs((E[t] <= E_max for t in range(total_standalone_hours + 1)))

    electricity_revenue_expr = gp.quicksum(
        price_series[t] * Pgrid[t] * dt
        - 0.01 * (Pg[t] + Pp[t]) * dt
        for t in range(total_standalone_hours)
    )
    sm.setObjective(electricity_revenue_expr, GRB.MAXIMIZE)

    sm.optimize()

    if sm.SolCount == 0:
        status = f"No feasible standalone PSH solution: {sm.Status}"
        sm.dispose()
        return {
            "hours": total_standalone_hours,
            "status": status,
            "Pg": None,
            "Pp": None,
            "Pgrid": None,
        }

    v_Pg = np.array([Pg[t].X for t in range(total_standalone_hours)])
    v_Pp = np.array([Pp[t].X for t in range(total_standalone_hours)])
    v_Pgrid = np.array([Pgrid[t].X for t in range(total_standalone_hours)])
    status = "Optimal" if sm.Status == GRB.OPTIMAL else "Time limit (feasible)"

    sm.dispose()
    return {
        "hours": total_standalone_hours,
        "status": status,
        "Pg": v_Pg,
        "Pp": v_Pp,
        "Pgrid": v_Pgrid,
    }


def evaluate_standalone_psh_baseline(country, price, year_slices):
    standalone_dispatch = solve_standalone_psh_dispatch(price, country)
    annualized_investment = ANN_CAPEX_PSH_PER_MW_YR * P_g_max
    annual_om = FOM_PSH_EUR_PER_MW_YR * P_g_max

    if standalone_dispatch["Pg"] is None:
        yearly_results = []
        for year in TARGET_YEARS:
            start_idx, end_idx = year_slices[year]
            yearly_results.append({
                "year": year,
                "hours": end_idx - start_idx,
                "status": standalone_dispatch["status"],
                "electricity_revenue": np.nan,
                "net_annualized_benefit": np.nan,
                "psh_generation": np.nan,
                "psh_pumping": np.nan,
                "psh_generation_revenue": np.nan,
                "psh_pumping_cost": np.nan,
                "annual_net_arbitrage_profit": np.nan,
                "break_even_initial_investment": np.nan,
            })
        return {
            "yearly": {result["year"]: result for result in yearly_results},
            "electricity_revenue": np.nan,
            "net_annualized_benefit": np.nan,
            "psh_generation": np.nan,
            "psh_pumping": np.nan,
            "annual_net_arbitrage_profit": np.nan,
            "break_even_initial_investment": np.nan,
            "status": standalone_dispatch["status"],
        }

    v_Pg = standalone_dispatch["Pg"]
    v_Pp = standalone_dispatch["Pp"]
    v_Pgrid = standalone_dispatch["Pgrid"]
    yearly_results = []
    for year in TARGET_YEARS:
        start_idx, end_idx = year_slices[year]
        year_price = price[start_idx:end_idx]
        year_Pg = v_Pg[start_idx:end_idx]
        year_Pp = v_Pp[start_idx:end_idx]
        year_Pgrid = v_Pgrid[start_idx:end_idx]

        psh_generation = np.sum(year_Pg) * dt
        psh_pumping = np.sum(year_Pp) * dt
        psh_generation_revenue = np.sum(year_price * year_Pg) * dt
        psh_pumping_cost = np.sum(year_price * year_Pp) * dt
        electricity_revenue = np.sum(year_price * year_Pgrid) * dt
        net_annualized_benefit = electricity_revenue - annualized_investment - annual_om
        annual_net_arbitrage_profit = psh_generation_revenue - psh_pumping_cost - annual_om

        yearly_results.append({
            "year": year,
            "hours": end_idx - start_idx,
            "status": standalone_dispatch["status"],
            "electricity_revenue": electricity_revenue,
            "net_annualized_benefit": net_annualized_benefit,
            "psh_generation": psh_generation,
            "psh_pumping": psh_pumping,
            "psh_generation_revenue": psh_generation_revenue,
            "psh_pumping_cost": psh_pumping_cost,
            "annual_net_arbitrage_profit": annual_net_arbitrage_profit,
            "break_even_initial_investment": psh_break_even_initial_investment(annual_net_arbitrage_profit),
        })

    def average_if_complete(metric):
        values = np.array([result[metric] for result in yearly_results], dtype=float)
        return float(np.mean(values)) if np.isfinite(values).all() else np.nan

    annual_net_arbitrage_profit = average_if_complete("annual_net_arbitrage_profit")
    return {
        "yearly": {result["year"]: result for result in yearly_results},
        "electricity_revenue": average_if_complete("electricity_revenue"),
        "net_annualized_benefit": average_if_complete("net_annualized_benefit"),
        "psh_generation": average_if_complete("psh_generation"),
        "psh_pumping": average_if_complete("psh_pumping"),
        "annual_net_arbitrage_profit": annual_net_arbitrage_profit,
        "break_even_initial_investment": psh_break_even_initial_investment(annual_net_arbitrage_profit),
        "status": "; ".join(f"{result['year']}: {result['status']}" for result in yearly_results),
    }


def evaluate_vre_only_counterfactual(wind_profile, pv_profile, price, wind_capacity, pv_capacity, year_slices):
    wind_available = wind_capacity * wind_profile
    pv_available = pv_capacity * pv_profile
    available_vre = wind_available + pv_available
    export_series = np.where(price > 0, np.minimum(available_vre, P_exp_max), 0.0)
    curtailment_series = available_vre - export_series

    annualized_investment = (
        ANN_CAPEX_WIND_PER_MW_YR * wind_capacity
        + ANN_CAPEX_PV_PER_MW_YR * pv_capacity
    )
    annual_om = (
        FOM_WIND_EUR_PER_MW_YR * wind_capacity
        + FOM_PV_EUR_PER_MW_YR * pv_capacity
    )

    yearly_results = []
    for year in TARGET_YEARS:
        start_idx, end_idx = year_slices[year]
        year_price = price[start_idx:end_idx]
        year_available_vre = available_vre[start_idx:end_idx]
        year_export_series = export_series[start_idx:end_idx]
        year_curtailment_series = curtailment_series[start_idx:end_idx]

        year_available = np.sum(year_available_vre) * dt
        year_export = np.sum(year_export_series) * dt
        year_curtailment = np.sum(year_curtailment_series) * dt
        year_revenue = np.sum(year_price * year_export_series) * dt
        year_net_annualized_benefit = year_revenue - annualized_investment - annual_om

        yearly_results.append({
            "year": year,
            "available_vre": year_available,
            "export_energy": year_export,
            "curtailment_energy": year_curtailment,
            "curtailment_rate": safe_div(year_curtailment, year_available),
            "electricity_revenue": year_revenue,
            "net_annualized_benefit": year_net_annualized_benefit,
        })

    total_available = np.sum(available_vre) * dt
    total_export = np.sum(export_series) * dt
    total_curtailment = np.sum(curtailment_series) * dt
    total_revenue = np.sum(price * export_series) * dt
    total_net_benefit = total_revenue - n_years * annualized_investment - n_years * annual_om

    return {
        "available_vre": total_available,
        "export_energy": total_export,
        "curtailment_energy": total_curtailment,
        "curtailment_rate": safe_div(total_curtailment, total_available),
        "electricity_revenue": total_revenue,
        "net_annualized_benefit": total_net_benefit / n_years,
        "average_annual_electricity_revenue": total_revenue / n_years,
        "average_annual_export_energy": total_export / n_years,
        "average_annual_curtailment_energy": total_curtailment / n_years,
        "yearly": {result["year"]: result for result in yearly_results},
        "export_series": export_series,
        "curtailment_series": curtailment_series,
    }


# Costs
CAPEX_WIND_EUR_PER_MW, FOM_WIND_EUR_PER_MW_YR, LIFE_WIND_YR = 1.17e6, 17188, 27
CAPEX_PV_EUR_PER_MW, FOM_PV_EUR_PER_MW_YR, LIFE_PV_YR = 0.49e6, 10580, 35
CAPEX_PSH_EUR_PER_MW, FOM_PSH_EUR_PER_MW_YR, LIFE_PSH_YR = 0, 8507, 50

ANN_CAPEX_WIND_PER_MW_YR = CAPEX_WIND_EUR_PER_MW * CRF(discount_rate, LIFE_WIND_YR)
ANN_CAPEX_PV_PER_MW_YR = CAPEX_PV_EUR_PER_MW * CRF(discount_rate, LIFE_PV_YR)
ANN_CAPEX_PSH_PER_MW_YR = CAPEX_PSH_EUR_PER_MW * CRF(discount_rate, LIFE_PSH_YR)

# ===================== 2) READ DATA =====================
print("Loading data...")
data_file = MODEL_INPUT_FILE
n_years = len(TARGET_YEARS)
target_years_text = target_years_label(TARGET_YEARS)
summary_output_file = JOINT6Y_SUMMARY
yearly_output_file = Path(__file__).resolve().parent / "result_joint6y_contcap_yearly_breakdown.xlsx"
dispatch_output_file = Path(__file__).resolve().parent / "result_joint6y_contcap_dispatch_timeseries.xlsx"

try:
    excel_file = pd.ExcelFile(data_file)
except FileNotFoundError:
    print(f"Error: '{data_file}' file not found.")
    exit()

missing_sheets = [sheet for sheet in required_sheet_names(TARGET_YEARS) if sheet not in excel_file.sheet_names]
if missing_sheets:
    raise ValueError(f"Data check failed: missing required sheets: {missing_sheets}.")

yearly_data = load_yearly_data(excel_file, TARGET_YEARS)

# Parse country range from the first target-year wind sheet. Each country is still solved once.
coun_start, coun_end = coun
first_wind_sheet = f"wind{TARGET_YEARS[0]}"
countries = yearly_data[first_wind_sheet].iloc[coun_start - 1:coun_end, 0].tolist()
print(f"Processing {len(countries)} countries (from #{coun_start} to #{coun_end}): {countries}")
print(f"Target years: {target_years_text}; number of years: {n_years}")
print(f"Solver time limit set to: {TIME_LIMIT_SECONDS} seconds")

program_start_time = time.time()
summary_rows = []
yearly_rows = []
dispatch_sheet_names = set()
dispatch_sheet_count = 0
dispatch_writer = pd.ExcelWriter(dispatch_output_file, engine="openpyxl", mode="w")
negative_psh_contribution_countries = []
negative_colocation_premium_countries = []

# ===================== 3) PROCESSING LOOP =====================

for idx, country in enumerate(countries):
    print(f"\n{'=' * 10} Processing country {idx + 1}/{len(countries)}: {country} {'=' * 10}")

    wind_pu_raw, solar_pu_raw, price, total_hours, year_slices, yearly_hours = build_country_profiles(
        country, yearly_data
    )
    print(f"  [Data] Concatenated {target_years_text}: total_hours={total_hours}, yearly_hours={yearly_hours}")

    case_name = "Optimal continuous capacity"

    # ===================== BUILD MODEL =====================
    m = gp.Model("WS_PSH_Joint6Y_ContCap_MILP")
    m.setParam("OutputFlag", 0)
    m.setParam("MIPGap", 0.01)  # Target Gap 1%
    m.setParam("TimeLimit", TIME_LIMIT_SECONDS)  # Set time limit

    # Capacity decision variables. These remain continuous and are optimized inside one full-horizon model.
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

    # Dispatch variables use the full concatenated TARGET_YEARS horizon.
    Pw_u = m.addVars(total_hours, lb=0)
    Ps_u = m.addVars(total_hours, lb=0)
    Cw = m.addVars(total_hours, lb=0)
    Cs = m.addVars(total_hours, lb=0)
    Pg = m.addVars(total_hours, lb=0)
    Pp = m.addVars(total_hours, lb=0)
    E = m.addVars(total_hours + 1, lb=0)
    Pgrid = m.addVars(total_hours, lb=-GRB.INFINITY)
    z = m.addVars(total_hours, vtype=GRB.BINARY)

    # Wind/PV availability is linear because profiles are fixed parameters.
    m.addConstrs((Pw_u[t] + Cw[t] == wind_capacity_mw * float(wind_pu_raw[t]) for t in range(total_hours)))
    m.addConstrs((Ps_u[t] + Cs[t] == pv_capacity_mw * float(solar_pu_raw[t]) for t in range(total_hours)))
    m.addConstrs((Pgrid[t] == Pw_u[t] + Ps_u[t] + Pg[t] - Pp[t] for t in range(total_hours)))
    m.addConstrs((Pgrid[t] <= P_exp_max for t in range(total_hours)))
    m.addConstrs((Pgrid[t] >= -P_imp_max for t in range(total_hours)))
    m.addConstrs((Pg[t] <= P_g_max * z[t] for t in range(total_hours)))
    m.addConstrs((Pp[t] <= P_p_max * (1 - z[t]) for t in range(total_hours)))

    # One continuous storage trajectory across all target years. No year-boundary reset is imposed.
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

    # Objective: full-horizon revenue minus n_years times annualized investment and fixed O&M.
    electricity_revenue_expr = gp.quicksum(
        price[t] * Pgrid[t] * dt
        - 0.01 * (Pg[t] + Pp[t]) * dt
        for t in range(total_hours)
    )
    obj = electricity_revenue_expr - n_years * annualized_investment_expr - n_years * annual_om_expr
    m.setObjective(obj, GRB.MAXIMIZE)

    # ===================== SOLVE =====================
    t0 = time.time()
    m.optimize()
    solve_time = time.time() - t0

    # ===================== METRICS =====================
    if m.SolCount > 0:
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
        v_E = np.array([E[t].X for t in range(total_hours)])
        v_z = get_X(z)
        export_series = np.maximum(v_Pgrid, 0)

        available_vre = v_Pw_av + v_Ps_av
        total_avail = np.sum(available_vre) * dt
        total_curt = np.sum(v_Cw + v_Cs) * dt
        curt_rate = safe_div(total_curt, total_avail)
        total_export = np.sum(export_series) * dt
        psh_gen = np.sum(v_Pg) * dt
        psh_pump = np.sum(v_Pp) * dt

        # VRE-only counterfactual at optimized capacities: wind and PV share the same 1 MW export connection.
        vre_only_counterfactual = evaluate_vre_only_counterfactual(
            wind_pu_raw,
            solar_pu_raw,
            price,
            P_w_cap,
            P_s_cap,
            year_slices
        )
        export_no_psh_series = vre_only_counterfactual["export_series"]
        curt_no_psh_series = vre_only_counterfactual["curtailment_series"]
        export_no_psh = vre_only_counterfactual["export_energy"]
        curt_no_psh = vre_only_counterfactual["curtailment_energy"]
        curt_rate_no_psh = vre_only_counterfactual["curtailment_rate"]
        revenue_no_psh = vre_only_counterfactual["electricity_revenue"]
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
        avg_daily_price_spread = average_daily_price_spread(price, country)

        wind_used_energy = np.sum(v_Pw_u) * dt
        pv_used_energy = np.sum(v_Ps_u) * dt
        wind_capture_price = safe_div(np.sum(price * v_Pw_u) * dt, wind_used_energy)
        pv_capture_price = safe_div(np.sum(price * v_Ps_u) * dt, pv_used_energy)
        wind_capture_rate = safe_div(wind_capture_price, avg_price) if not np.isnan(wind_capture_price) else np.nan
        pv_capture_rate = safe_div(pv_capture_price, avg_price) if not np.isnan(pv_capture_price) else np.nan

        gross_export_revenue = np.sum(price * export_series) * dt
        export_capture_price = safe_div(gross_export_revenue, total_export)
        psh_generation_revenue = np.sum(price * v_Pg) * dt
        psh_pumping_electricity_cost = np.sum(price * v_Pp) * dt
        psh_generation_capture_price = safe_div(psh_generation_revenue, psh_gen)
        psh_pumping_capture_price = safe_div(psh_pumping_electricity_cost, psh_pump)
        psh_deliverable_energy_capacity = P_g_max * storage_duration_h
        psh_equivalent_full_cycles_total = safe_div(psh_gen, psh_deliverable_energy_capacity)
        psh_equivalent_full_cycles_avg_annual = safe_div(psh_equivalent_full_cycles_total, n_years)
        psh_captured_spread = safe_div(
            (psh_generation_revenue - psh_pumping_electricity_cost),
            psh_gen
        )

        elec_rev = np.sum(price * v_Pgrid) * dt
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

        total_net_benefit = elec_rev - n_years * ann_inv - n_years * ann_om
        net_annualized_benefit = total_net_benefit / n_years

        current_case_psh_annual_net_arbitrage_profit = (
            (psh_generation_revenue - psh_pumping_electricity_cost) / n_years
            - FOM_PSH_EUR_PER_MW_YR * P_g_max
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

        break_even_initial_investment = psh_break_even_initial_investment(
            current_case_psh_annual_net_arbitrage_profit
        )

        # Standalone PSH baseline is a post-optimization dispatch evaluation only.
        # It does not feed back into the continuous wind/PV capacity optimization.
        standalone_baseline = evaluate_standalone_psh_baseline(country, price, year_slices)
        standalone_psh_annual_net_arbitrage_profit = standalone_baseline["annual_net_arbitrage_profit"]
        standalone_psh_net_annualized_benefit = standalone_baseline["net_annualized_benefit"]
        standalone_psh_break_even_initial_investment = standalone_baseline["break_even_initial_investment"]
        delta_net_annualized_benefit = net_annualized_benefit - standalone_psh_net_annualized_benefit
        delta_break_even_initial_investment = (
            break_even_initial_investment - standalone_psh_break_even_initial_investment
        )
        psh_arbitrage_sacrifice = (
            standalone_psh_annual_net_arbitrage_profit - current_case_psh_annual_net_arbitrage_profit
        )
        psh_arbitrage_sacrifice_ratio = safe_div(
            psh_arbitrage_sacrifice,
            standalone_psh_annual_net_arbitrage_profit
        )
        vre_only_net_annualized_benefit = vre_only_counterfactual["net_annualized_benefit"]
        vre_only_electricity_revenue_annual = vre_only_counterfactual["average_annual_electricity_revenue"]
        psh_contribution_optimized_colocation = net_annualized_benefit - vre_only_net_annualized_benefit
        colocation_premium_over_standalone_psh = (
            psh_contribution_optimized_colocation - standalone_psh_net_annualized_benefit
        )
        hybrid_curtailment_reduction_relative_to_vre_only = curt_no_psh - total_curt
        hybrid_curtailment_reduction_rate_relative_to_vre_only = safe_div(
            hybrid_curtailment_reduction_relative_to_vre_only,
            curt_no_psh
        )

        if psh_contribution_optimized_colocation < -1e-6:
            negative_psh_contribution_countries.append(country)
        if colocation_premium_over_standalone_psh < -1e-6:
            negative_colocation_premium_countries.append(country)

        # Summary energy and revenue columns are average annual values. Ratios and capture prices
        # are calculated from full-horizon weighted totals, not by averaging yearly ratios.
        summary_rows.append({
            "Country": country,
            "Case name": case_name,
            "Target years": target_years_text,
            "Number of years": n_years,
            "Total hours": total_hours,
            "Optimization type": "6-year continuous joint dispatch with continuous wind/PV capacities",
            "Wind capacity (MW)": P_w_cap,
            "PV capacity (MW)": P_s_cap,

            "Electricity revenue (EUR/yr)": elec_rev / n_years,
            "Annualized investment (EUR/yr)": ann_inv,
            "Annualized O&M (EUR/yr)": ann_om,
            "Net annualized benefit (EUR/yr)": net_annualized_benefit,
            "Standalone PSH net annualized benefit (EUR/yr)": standalone_psh_net_annualized_benefit,
            "Hybrid uplift in net annualized benefit over standalone PSH (EUR/yr)": delta_net_annualized_benefit,
            "VRE-only net annualized benefit at optimized capacities (EUR/yr)": vre_only_net_annualized_benefit,
            "VRE-only electricity revenue at optimized capacities (EUR/yr)": vre_only_electricity_revenue_annual,
            "PSH contribution under optimized co-location (EUR/yr)": psh_contribution_optimized_colocation,
            "PSH contribution under optimized co-location (kEUR/yr)": psh_contribution_optimized_colocation / 1000.0,
            "Co-location premium over standalone PSH (EUR/yr)": colocation_premium_over_standalone_psh,
            "Co-location premium over standalone PSH (kEUR/yr)": colocation_premium_over_standalone_psh / 1000.0,
            "Break-even initial investment (MEUR/MW)": break_even_initial_investment,
            "Standalone PSH break-even initial investment (MEUR/MW)": standalone_psh_break_even_initial_investment,
            "Hybrid uplift in break-even initial investment over standalone PSH (MEUR/MW)": delta_break_even_initial_investment,
            "Arbitrage-based break-even PSH initial investment (MEUR/MW)": break_even_initial_investment,

            "Average electricity price (EUR/MWh)": avg_price,
            "Average daily price spread (EUR/MWh)": avg_daily_price_spread,

            "Average annual available VRE energy (MWh/yr)": total_avail / n_years,
            "Average annual hybrid export energy (MWh/yr)": total_export / n_years,
            "Average annual hybrid VRE curtailment energy (MWh/yr)": total_curt / n_years,
            "Hybrid VRE curtailment rate": curt_rate,
            "Hybrid system export sold-energy capture price (EUR/MWh_exported)": export_capture_price,

            "Average annual counterfactual VRE export without PSH (MWh/yr)": export_no_psh / n_years,
            "Average annual counterfactual VRE curtailment without PSH (MWh/yr)": curt_no_psh / n_years,
            "Counterfactual VRE curtailment rate without PSH": curt_rate_no_psh,
            "Counterfactual VRE revenue without PSH (EUR/yr)": revenue_no_psh / n_years,
            "Counterfactual VRE sold-energy capture price without PSH (EUR/MWh_exported)": sold_capture_no_psh,
            "Counterfactual VRE availability-based capture value without PSH (EUR/MWh_avail)": avail_capture_no_psh,
            "VRE-only export energy at optimized capacities (MWh/yr)": vre_only_counterfactual["average_annual_export_energy"],
            "VRE-only curtailment energy at optimized capacities (MWh/yr)": vre_only_counterfactual["average_annual_curtailment_energy"],
            "VRE-only curtailment rate at optimized capacities (%)": curt_rate_no_psh * 100.0,

            "Hybrid system gross export revenue per available VRE (EUR/MWh_avail)": hybrid_gross_export_revenue_per_available_vre,
            "Hybrid system net electricity value per available VRE (EUR/MWh_avail)": hybrid_net_electricity_value_per_available_vre,
            "PSH-enabled system value uplift per available VRE (EUR/MWh_avail)": storage_enabled_system_capture_value_uplift,
            "PSH-enabled system value uplift ratio": storage_enabled_system_capture_value_uplift_ratio,
            "Average annual curtailment reduction by PSH (MWh/yr)": curtailment_reduction_by_psh / n_years,
            "Curtailment reduction by PSH ratio": curtailment_reduction_by_psh_ratio,
            "Hybrid curtailment reduction relative to VRE-only at optimized capacities (MWh/yr)": (
                hybrid_curtailment_reduction_relative_to_vre_only / n_years
            ),
            "Hybrid curtailment reduction rate relative to VRE-only at optimized capacities (%)": (
                hybrid_curtailment_reduction_rate_relative_to_vre_only * 100.0
            ),

            "Standalone PSH annual net arbitrage profit (EUR/yr)": standalone_psh_annual_net_arbitrage_profit,
            "Standalone PSH electricity revenue (EUR/yr)": standalone_baseline["electricity_revenue"],
            "Average annual standalone PSH generation (MWh/yr)": standalone_baseline["psh_generation"],
            "Average annual standalone PSH pumping (MWh/yr)": standalone_baseline["psh_pumping"],
            "Current-case PSH annual net arbitrage profit (EUR/yr)": current_case_psh_annual_net_arbitrage_profit,
            "PSH arbitrage sacrifice (EUR/yr)": psh_arbitrage_sacrifice,
            "PSH arbitrage sacrifice ratio": psh_arbitrage_sacrifice_ratio,
            "Average annual PSH generation (MWh/yr)": psh_gen / n_years,
            "Average annual PSH pumping (MWh/yr)": psh_pump / n_years,
            "Hybrid PSH generation sold-energy capture price (EUR/MWh_gen)": psh_generation_capture_price,
            "Hybrid PSH pumping purchase capture price (EUR/MWh_pump)": psh_pumping_capture_price,
            "Hybrid PSH equivalent full cycles (cycles/yr)": psh_equivalent_full_cycles_avg_annual,
            "Hybrid PSH efficiency-adjusted captured spread (EUR/MWh_gen)": psh_captured_spread,

            "Wind used-energy capture price (EUR/MWh)": wind_capture_price,
            "PV used-energy capture price (EUR/MWh)": pv_capture_price,
            "Wind capture rate": wind_capture_rate,
            "PV capture rate": pv_capture_rate,

            "Solve time (s)": solve_time,
            "MIP Gap": current_gap,
            "Status": "Optimal" if m.Status == GRB.OPTIMAL else "Time limit (feasible)",
        })

        for year in TARGET_YEARS:
            start_idx, end_idx = year_slices[year]
            year_price = price[start_idx:end_idx]
            year_available_vre = available_vre[start_idx:end_idx]
            year_export_series = export_series[start_idx:end_idx]
            year_curt_series = (v_Cw + v_Cs)[start_idx:end_idx]
            year_export_no_psh_series = export_no_psh_series[start_idx:end_idx]
            year_curt_no_psh_series = curt_no_psh_series[start_idx:end_idx]
            year_Pg = v_Pg[start_idx:end_idx]
            year_Pp = v_Pp[start_idx:end_idx]
            year_Pgrid = v_Pgrid[start_idx:end_idx]

            year_elec_rev = np.sum(year_price * year_Pgrid) * dt
            year_avail = np.sum(year_available_vre) * dt
            year_export = np.sum(year_export_series) * dt
            year_curt = np.sum(year_curt_series) * dt
            year_export_no_psh = np.sum(year_export_no_psh_series) * dt
            year_curt_no_psh = np.sum(year_curt_no_psh_series) * dt
            year_revenue_no_psh = np.sum(year_price * year_export_no_psh_series) * dt
            year_psh_gen = np.sum(year_Pg) * dt
            year_psh_pump = np.sum(year_Pp) * dt
            year_psh_gen_revenue = np.sum(year_price * year_Pg) * dt
            year_psh_pump_cost = np.sum(year_price * year_Pp) * dt
            year_hybrid_net_annualized_benefit = year_elec_rev - ann_inv - ann_om
            year_hybrid_psh_annual_net_arbitrage_profit = (
                year_psh_gen_revenue - year_psh_pump_cost
                - FOM_PSH_EUR_PER_MW_YR * P_g_max
            )
            year_hybrid_break_even_initial_investment = psh_break_even_initial_investment(
                year_hybrid_psh_annual_net_arbitrage_profit
            )
            standalone_year = standalone_baseline["yearly"][year]
            vre_only_year = vre_only_counterfactual["yearly"][year]
            year_psh_contribution_optimized_colocation = (
                year_hybrid_net_annualized_benefit - vre_only_year["net_annualized_benefit"]
            )
            year_colocation_premium_over_standalone_psh = (
                year_psh_contribution_optimized_colocation - standalone_year["net_annualized_benefit"]
            )
            year_hybrid_curtailment_reduction_relative_to_vre_only = year_curt_no_psh - year_curt
            year_hybrid_curtailment_reduction_rate_relative_to_vre_only = safe_div(
                year_hybrid_curtailment_reduction_relative_to_vre_only,
                year_curt_no_psh
            )

            yearly_rows.append({
                "Country": country,
                "Wind capacity (MW)": P_w_cap,
                "PV capacity (MW)": P_s_cap,
                "Year": year,
                "Hours in year": yearly_hours[year],
                "Electricity revenue in this year (EUR)": year_elec_rev,
                "Net annualized benefit in this year (EUR/yr)": year_hybrid_net_annualized_benefit,
                "Standalone PSH electricity revenue in this year (EUR)": standalone_year["electricity_revenue"],
                "Standalone PSH net annualized benefit in this year (EUR/yr)": standalone_year["net_annualized_benefit"],
                "Hybrid uplift in net annualized benefit over standalone PSH in this year (EUR/yr)": (
                    year_hybrid_net_annualized_benefit - standalone_year["net_annualized_benefit"]
                ),
                "VRE-only net annualized benefit at optimized capacities in this year (EUR/yr)": (
                    vre_only_year["net_annualized_benefit"]
                ),
                "VRE-only electricity revenue at optimized capacities in this year (EUR)": (
                    vre_only_year["electricity_revenue"]
                ),
                "PSH contribution under optimized co-location in this year (EUR/yr)": (
                    year_psh_contribution_optimized_colocation
                ),
                "PSH contribution under optimized co-location in this year (kEUR/yr)": (
                    year_psh_contribution_optimized_colocation / 1000.0
                ),
                "Co-location premium over standalone PSH in this year (EUR/yr)": (
                    year_colocation_premium_over_standalone_psh
                ),
                "Co-location premium over standalone PSH in this year (kEUR/yr)": (
                    year_colocation_premium_over_standalone_psh / 1000.0
                ),
                "Break-even initial investment in this year (MEUR/MW)": year_hybrid_break_even_initial_investment,
                "Standalone PSH break-even initial investment in this year (MEUR/MW)": (
                    standalone_year["break_even_initial_investment"]
                ),
                "Hybrid uplift in break-even initial investment over standalone PSH in this year (MEUR/MW)": (
                    year_hybrid_break_even_initial_investment - standalone_year["break_even_initial_investment"]
                ),
                "Available VRE energy in this year (MWh)": year_avail,
                "Hybrid system export energy in this year (MWh)": year_export,
                "Hybrid VRE curtailment energy in this year (MWh)": year_curt,
                "Hybrid VRE curtailment rate in this year": safe_div(year_curt, year_avail),
                "Counterfactual VRE export without PSH in this year (MWh)": year_export_no_psh,
                "Counterfactual VRE curtailment without PSH in this year (MWh)": year_curt_no_psh,
                "Counterfactual VRE curtailment rate without PSH in this year": safe_div(year_curt_no_psh, year_avail),
                "Counterfactual VRE revenue without PSH in this year (EUR)": year_revenue_no_psh,
                "VRE-only export energy at optimized capacities in this year (MWh)": vre_only_year["export_energy"],
                "VRE-only curtailment energy at optimized capacities in this year (MWh)": (
                    vre_only_year["curtailment_energy"]
                ),
                "VRE-only curtailment rate at optimized capacities in this year (%)": (
                    vre_only_year["curtailment_rate"] * 100.0
                ),
                "Hybrid curtailment reduction relative to VRE-only at optimized capacities in this year (MWh)": (
                    year_hybrid_curtailment_reduction_relative_to_vre_only
                ),
                "Hybrid curtailment reduction rate relative to VRE-only at optimized capacities in this year (%)": (
                    year_hybrid_curtailment_reduction_rate_relative_to_vre_only * 100.0
                ),
                "Hybrid export capture price in this year (EUR/MWh_exported)": safe_div(
                    np.sum(year_price * year_export_series) * dt,
                    year_export
                ),
                "Counterfactual VRE capture price in this year (EUR/MWh_exported)": safe_div(
                    year_revenue_no_psh,
                    year_export_no_psh
                ),
                "PSH generation in this year (MWh)": year_psh_gen,
                "PSH pumping in this year (MWh)": year_psh_pump,
                "PSH generation capture price in this year (EUR/MWh_gen)": safe_div(
                    year_psh_gen_revenue,
                    year_psh_gen
                ),
                "PSH pumping purchase capture price in this year (EUR/MWh_pump)": safe_div(
                    year_psh_pump_cost,
                    year_psh_pump
                ),
                "PSH equivalent full cycles in this year": safe_div(
                    year_psh_gen,
                    psh_deliverable_energy_capacity
                ),
                "Average electricity price in this year (EUR/MWh)": np.mean(year_price),
                "Average daily price spread in this year (EUR/MWh)": average_daily_price_spread(
                    year_price,
                    country,
                    year
                ),
            })

        year_col, hour_in_year_col, hour_in_full_horizon_col = build_hour_index_columns(
            year_slices,
            yearly_hours,
            total_hours
        )
        total_curtailment_series = v_Cw + v_Cs
        psh_export_series = v_Pg
        # The model has no separate direct VRE export variable. Because Pg is PSH output
        # sold through Pgrid, direct export is the positive grid export not supplied by Pg.
        direct_export_series = np.maximum(export_series - psh_export_series, 0.0)
        hourly_export_revenue = price * export_series * dt
        hourly_pumping_cost = price * v_Pp * dt
        hourly_net_electricity_revenue = hourly_export_revenue - hourly_pumping_cost

        dispatch_df = pd.DataFrame({
            "Country": country,
            "Global time index": hour_in_full_horizon_col,
            "Year": year_col,
            "Hour in year": hour_in_year_col,
            "Hour in full horizon": hour_in_full_horizon_col,
            "Price (EUR/MWh)": price,
            "Wind profile": wind_pu_raw,
            "PV profile": solar_pu_raw,
            "Optimized wind capacity (MW)": P_w_cap,
            "Optimized PV capacity (MW)": P_s_cap,
            "Available wind generation (MW)": v_Pw_av,
            "Available PV generation (MW)": v_Ps_av,
            "Total available VRE generation (MW)": available_vre,
            "Wind generation (MW)": v_Pw_u,
            "PV generation (MW)": v_Ps_u,
            "PSH charging (MW)": v_Pp,
            "PSH discharging (MW)": v_Pg,
            "Direct electricity export to market (MW)": direct_export_series,
            "PSH electricity export to market (MW)": psh_export_series,
            "Hybrid total electricity export to market (MW)": export_series,
            "Curtailed energy (MW)": total_curtailment_series,
            "PSH energy E (MWh)": v_E,
            "Hourly export revenue (EUR)": hourly_export_revenue,
            "Hourly pumping cost (EUR)": hourly_pumping_cost,
            "Hourly net electricity revenue (EUR)": hourly_net_electricity_revenue,
            "Wind curtailment (MW)": v_Cw,
            "PV curtailment (MW)": v_Cs,
            "PSH generation mode binary variable": v_z,
            "PSH pumping mode binary variable": 1.0 - v_z,
            "Grid import (MW)": np.maximum(-v_Pgrid, 0.0),
            "Grid export (MW)": export_series,
        })

        check_total(
            country,
            "hybrid export energy",
            dispatch_df["Hybrid total electricity export to market (MW)"].sum() * dt,
            total_export
        )
        check_total(
            country,
            "curtailed energy",
            dispatch_df["Curtailed energy (MW)"].sum() * dt,
            total_curt
        )
        check_total(
            country,
            "PSH pumping",
            dispatch_df["PSH charging (MW)"].sum() * dt,
            psh_pump
        )
        check_total(
            country,
            "PSH generation",
            dispatch_df["PSH discharging (MW)"].sum() * dt,
            psh_gen
        )
        check_total(
            country,
            "gross export revenue",
            dispatch_df["Hourly export revenue (EUR)"].sum(),
            gross_export_revenue
        )
        check_total(
            country,
            "net electricity revenue using dispatch definition",
            dispatch_df["Hourly net electricity revenue (EUR)"].sum(),
            gross_export_revenue - psh_pumping_electricity_cost
        )

        sheet_name = sanitize_excel_sheet_name(country, dispatch_sheet_names)
        dispatch_df.to_excel(dispatch_writer, sheet_name=sheet_name, index=False)
        dispatch_sheet_count += 1
        print(f"  [Output] Dispatch time series written to sheet '{sheet_name}'.")

        status_str = "Optimal" if m.Status == GRB.OPTIMAL else "Time limit (feasible)"
        print(
            f"  > {case_name} {status_str}, Wind={P_w_cap:.4f} MW, "
            f"PV={P_s_cap:.4f} MW, Time: {solve_time:.1f}s, Gap: {current_gap:.4f}"
        )
        print(
            f"  [Fig.6 Check] Country={country}, Wind={P_w_cap:.4f} MW, PV={P_s_cap:.4f} MW, "
            f"Hybrid NAB={net_annualized_benefit:.2f} EUR/yr, "
            f"VRE-only NAB={vre_only_net_annualized_benefit:.2f} EUR/yr, "
            f"PSH contribution={psh_contribution_optimized_colocation:.2f} EUR/yr, "
            f"Co-location premium={colocation_premium_over_standalone_psh:.2f} EUR/yr"
        )

    else:
        summary_rows.append({
            "Country": country,
            "Case name": case_name,
            "Target years": target_years_text,
            "Number of years": n_years,
            "Total hours": total_hours,
            "Optimization type": "6-year continuous joint dispatch with continuous wind/PV capacities",
            "Wind capacity (MW)": np.nan,
            "PV capacity (MW)": np.nan,
            "Status": f"Infeasible/NoSol: {m.Status}",
        })
        print(f"  > {case_name} No feasible solution (Status: {m.Status})")

    m.dispose()

    elapsed_total = time.time() - program_start_time
    elapsed_str = str(datetime.timedelta(seconds=int(elapsed_total)))
    print(f"  [Stats] Program runtime: {elapsed_str}")
    print("-" * 50)

# ===================== 4) WRITE OUTPUTS =====================
summary_df = pd.DataFrame(summary_rows)
yearly_df = pd.DataFrame(yearly_rows)
summary_output_df = transpose_summary_output(summary_df)
yearly_output_df = transpose_yearly_output(yearly_df)

if dispatch_sheet_count == 0:
    pd.DataFrame({"Message": ["No feasible dispatch solution was available."]}).to_excel(
        dispatch_writer,
        sheet_name="no_feasible_dispatch",
        index=False
    )
dispatch_writer.close()

write_summary_output_by_country(summary_output_file, summary_output_df, countries)
write_yearly_output_by_country(yearly_output_file, yearly_output_df, countries)

print(f"\nAll tasks completed.")
if negative_psh_contribution_countries:
    print(
        "Countries with PSH contribution under optimized co-location < 0: "
        f"{negative_psh_contribution_countries}"
    )
else:
    print("Countries with PSH contribution under optimized co-location < 0: none")

if negative_colocation_premium_countries:
    print(
        "Countries with co-location premium over standalone PSH < 0: "
        f"{negative_colocation_premium_countries}"
    )
else:
    print("Countries with co-location premium over standalone PSH < 0: none")

print(f"Summary results saved to: {os.path.abspath(summary_output_file)}")
print(f"Yearly breakdown saved to: {os.path.abspath(yearly_output_file)}")
print(f"Dispatch time series saved to: {os.path.abspath(dispatch_output_file)}")
