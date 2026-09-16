# @Time : 2026/6/2
# @Author : Jianyang Sun (base code copied and modified for grid-use charge sensitivity)
# @File : Joint1Y_6_Sweep_grid-use_charge_sensitivity.py

# -*- coding: utf-8 -*-
import datetime
import os
import time

import gurobipy as gp
import numpy as np
import pandas as pd
from gurobipy import GRB

import sys
from pathlib import Path

# Locate shared paths from this script, independent of the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "code"))
from common.paths import MODEL_INPUT_FILE


# ===================== 1) USER PARAMETERS =====================
TARGET_YEARS = [2019, 2020, 2021, 2022, 2023, 2024]
GRID_USE_CHARGE_LEVELS_EUR_PER_MWH = [0, 2.5, 5, 7.5, 10, 12.5]

dt = 1.0  # 1 hour
coun = (1, 28)  # Country range, 1-based inclusive.

# Solver settings retained from the base code.
TIME_LIMIT_SECONDS = 300
MIP_GAP = 0.01

# Standalone PSH benchmark parameters retained from the base code.
P_g_max = 1.0
P_p_max = 1.0
eta_rt = 0.75
storage_duration_h = 8.0
E_max = P_g_max * storage_duration_h
E_init = E_max
E_end = E_max

discount_rate = 0.05
CAPEX_PSH_EUR_PER_MW = 0.0
FOM_PSH_EUR_PER_MW_YR = 8507.0
LIFE_PSH_YR = 50

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = MODEL_INPUT_FILE
OUTPUT_FILE = os.path.join(SCRIPT_DIR, "grid_use_charge_sensitivity_results.xlsx")

program_start_time = time.time()


def CRF(i, n):
    if i == 0:
        return 1 / n
    return (i * (1 + i) ** n) / ((1 + i) ** n - 1)


def safe_div(numerator, denominator):
    if denominator is None or abs(denominator) < 1e-12:
        return np.nan
    return numerator / denominator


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


def format_charge_for_column(value):
    numeric_value = float(value)
    if numeric_value.is_integer():
        return str(int(numeric_value))
    return f"{numeric_value:g}"


def make_case_column_name(row):
    return f"{int(row['year'])}_charge_{format_charge_for_column(row['grid_use_charge_EUR_per_MWh'])}"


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


def get_price_series(country, year_data, year):
    return get_country_hourly_series(year_data[year]["price"], country, f"price{year}")


def psh_break_even_initial_investment(net_annual_cash_flow_eur_per_yr):
    if discount_rate > 0:
        pv_factor = (1 - (1 + discount_rate) ** (-LIFE_PSH_YR)) / discount_rate
    else:
        pv_factor = LIFE_PSH_YR
    breakeven_capex_total = net_annual_cash_flow_eur_per_yr * pv_factor
    return breakeven_capex_total / P_g_max / 1e6 if P_g_max > 0 else np.nan


def solve_standalone_psh_dispatch(country, year, price, grid_use_charge):
    total_hours = len(price)
    m = None
    solve_time = np.nan
    current_gap = np.nan

    try:
        m = gp.Model("Standalone_PSH_grid_use_charge_sensitivity")
        m.setParam("OutputFlag", 0)
        m.setParam("MIPGap", MIP_GAP)
        m.setParam("TimeLimit", TIME_LIMIT_SECONDS)

        Pg = m.addVars(total_hours, lb=0)
        Pp = m.addVars(total_hours, lb=0)
        E = m.addVars(total_hours + 1, lb=0)
        z = m.addVars(total_hours, vtype=GRB.BINARY)

        m.addConstrs((Pg[t] <= P_g_max * z[t] for t in range(total_hours)))
        m.addConstrs((Pp[t] <= P_p_max * (1 - z[t]) for t in range(total_hours)))
        m.addConstr(E[0] == E_init)
        m.addConstr(E[total_hours] == E_end)
        m.addConstrs((E[t + 1] == E[t] + eta_rt * Pp[t] * dt - Pg[t] * dt for t in range(total_hours)))
        m.addConstrs((E[t] <= E_max for t in range(total_hours + 1)))

        objective = gp.quicksum(
            price[t] * Pg[t] * dt
            - price[t] * Pp[t] * dt
            - grid_use_charge * Pp[t] * dt
            - 0.01 * (Pg[t] + Pp[t]) * dt
            for t in range(total_hours)
        ) - FOM_PSH_EUR_PER_MW_YR * P_g_max
        m.setObjective(objective, GRB.MAXIMIZE)

        t0 = time.time()
        m.optimize()
        solve_time = time.time() - t0

        try:
            current_gap = m.MIPGap
        except Exception:
            current_gap = np.nan

        if m.SolCount <= 0:
            return make_failed_row(country, year, grid_use_charge, f"No feasible solution (Gurobi status {m.Status})", solve_time, current_gap)

        v_Pg = np.array([Pg[t].X for t in range(total_hours)])
        v_Pp = np.array([Pp[t].X for t in range(total_hours)])

        generation_mwh = np.sum(v_Pg) * dt
        pumping_mwh = np.sum(v_Pp) * dt
        generation_revenue = np.sum(price * v_Pg) * dt
        pumping_electricity_cost = np.sum(price * v_Pp) * dt
        electricity_arbitrage_revenue = generation_revenue - pumping_electricity_cost
        grid_use_charge_cost = grid_use_charge * pumping_mwh
        net_profit = electricity_arbitrage_revenue - grid_use_charge_cost - FOM_PSH_EUR_PER_MW_YR * P_g_max
        objective_penalty = 0.01 * (generation_mwh + pumping_mwh)

        solve_status = "Optimal" if m.Status == GRB.OPTIMAL else f"Feasible, Gurobi status {m.Status}"
        return {
            "country": country,
            "year": year,
            "grid_use_charge_EUR_per_MWh": grid_use_charge,
            "generation_MWh": generation_mwh,
            "pumping_MWh": pumping_mwh,
            "equivalent_full_cycles": safe_div(generation_mwh, P_g_max * storage_duration_h),
            "electricity_arbitrage_revenue_EUR": electricity_arbitrage_revenue,
            "grid_use_charge_cost_EUR": grid_use_charge_cost,
            "net_arbitrage_profit_EUR_per_yr": net_profit,
            "break_even_initial_investment_MEUR_per_MW": psh_break_even_initial_investment(net_profit),
            "average_generation_price_EUR_per_MWh": safe_div(generation_revenue, generation_mwh),
            "average_pumping_price_EUR_per_MWh": safe_div(pumping_electricity_cost, pumping_mwh),
            "effective_average_pumping_price_EUR_per_MWh": safe_div(
                pumping_electricity_cost + grid_use_charge_cost,
                pumping_mwh,
            ),
            "efficiency_adjusted_captured_spread_EUR_per_MWh": safe_div(
                electricity_arbitrage_revenue - grid_use_charge_cost,
                generation_mwh,
            ),
            "objective_value_with_penalty_EUR": m.ObjVal,
            "solve_status": solve_status,
            "solve_time_s": solve_time,
            "mip_gap": current_gap,
            "error_message": "",
            "_objective_penalty_EUR": objective_penalty,
        }
    except Exception as exc:
        return make_failed_row(country, year, grid_use_charge, str(exc), solve_time, current_gap)
    finally:
        if m is not None:
            m.dispose()


def make_failed_row(country, year, grid_use_charge, error_message, solve_time=np.nan, mip_gap=np.nan):
    return {
        "country": country,
        "year": year,
        "grid_use_charge_EUR_per_MWh": grid_use_charge,
        "generation_MWh": np.nan,
        "pumping_MWh": np.nan,
        "equivalent_full_cycles": np.nan,
        "electricity_arbitrage_revenue_EUR": np.nan,
        "grid_use_charge_cost_EUR": np.nan,
        "net_arbitrage_profit_EUR_per_yr": np.nan,
        "break_even_initial_investment_MEUR_per_MW": np.nan,
        "average_generation_price_EUR_per_MWh": np.nan,
        "average_pumping_price_EUR_per_MWh": np.nan,
        "effective_average_pumping_price_EUR_per_MWh": np.nan,
        "efficiency_adjusted_captured_spread_EUR_per_MWh": np.nan,
        "objective_value_with_penalty_EUR": np.nan,
        "solve_status": "Failed",
        "solve_time_s": solve_time,
        "mip_gap": mip_gap,
        "error_message": error_message,
        "_objective_penalty_EUR": np.nan,
    }


def write_results_to_excel(rows, output_path):
    df = pd.DataFrame(rows)
    public_columns = [col for col in df.columns if not col.startswith("_")]
    df_public = df[public_columns]

    used_sheet_names = set()
    with pd.ExcelWriter(output_path, engine="openpyxl", mode="w") as writer:
        df_public.to_excel(writer, sheet_name="summary", index=False)
        for country, country_df in df_public.groupby("country", sort=False):
            country_df = country_df.sort_values(
                ["year", "grid_use_charge_EUR_per_MWh"],
                kind="mergesort",
            ).copy()
            country_df["_case_column"] = country_df.apply(make_case_column_name, axis=1)
            country_sheet_df = (
                country_df.set_index("_case_column")[public_columns]
                .T
                .reset_index()
                .rename(columns={"index": "metric"})
            )

            sheet_name = sanitize_sheet_name(country, used_sheet_names)
            if sheet_name.lower() == "summary":
                sheet_name = sanitize_sheet_name(f"{country}_country", used_sheet_names)
            country_sheet_df.to_excel(writer, sheet_name=sheet_name, index=False)

        for worksheet in writer.book.worksheets:
            worksheet.freeze_panes = "A2" if worksheet.title == "summary" else "B2"
            for col_cells in worksheet.columns:
                header = str(col_cells[0].value) if col_cells[0].value is not None else ""
                max_len = max([len(header)] + [len(str(cell.value)) for cell in col_cells[1: min(len(col_cells), 200)] if cell.value is not None])
                worksheet.column_dimensions[col_cells[0].column_letter].width = min(max(max_len + 2, 10), 45)


def main():
    year_data = load_target_year_data(DATA_FILE, TARGET_YEARS)

    coun_start, coun_end = coun
    base_country_df = year_data[TARGET_YEARS[0]]["wind"]
    if coun_start < 1 or coun_end > len(base_country_df) or coun_start > coun_end:
        raise ValueError(
            f"Invalid country range {coun}; valid 1-based range is 1 to {len(base_country_df)}."
        )
    countries = base_country_df.iloc[coun_start - 1:coun_end, 0].tolist()

    print(f"Target years: {TARGET_YEARS}")
    print(f"Grid-use charge levels (EUR/MWh): {GRID_USE_CHARGE_LEVELS_EUR_PER_MWH}")
    print(f"Processing {len(countries)} countries (from #{coun_start} to #{coun_end}): {countries}")
    print(f"Standalone PSH: {P_g_max:g} MW, {storage_duration_h:g} h, round-trip efficiency {eta_rt:g}")
    print(f"Output file: {OUTPUT_FILE}")

    rows = []
    successful_solve_count = 0
    failed_solve_count = 0
    total_runs = len(countries) * len(TARGET_YEARS) * len(GRID_USE_CHARGE_LEVELS_EUR_PER_MWH)

    run_idx = 0
    for country_idx, country in enumerate(countries, start=1):
        print(f"\n{'=' * 10} Processing country {country_idx}/{len(countries)}: {country} {'=' * 10}")
        for year in TARGET_YEARS:
            price = get_price_series(country, year_data, year)
            for grid_use_charge in GRID_USE_CHARGE_LEVELS_EUR_PER_MWH:
                run_idx += 1
                row = solve_standalone_psh_dispatch(country, year, price, grid_use_charge)
                rows.append(row)

                if row["solve_status"] == "Failed":
                    failed_solve_count += 1
                    print(
                        f"  [{run_idx}/{total_runs}] Failed | year={year}, charge={grid_use_charge:g} EUR/MWh, "
                        f"reason={row['error_message']}"
                    )
                else:
                    successful_solve_count += 1
                    print(
                        f"  [{run_idx}/{total_runs}] Solved | year={year}, charge={grid_use_charge:g} EUR/MWh, "
                        f"net_profit={row['net_arbitrage_profit_EUR_per_yr']:.2f} EUR/yr, "
                        f"time={row['solve_time_s']:.1f}s"
                    )

        write_results_to_excel(rows, OUTPUT_FILE)
        elapsed = str(datetime.timedelta(seconds=int(time.time() - program_start_time)))
        print(f"  [Saved] Results through country {country}. Runtime: {elapsed}")

    total_runtime = str(datetime.timedelta(seconds=int(time.time() - program_start_time)))
    print("\nAll tasks completed.")
    print(f"Total runtime: {total_runtime}")
    print(f"Results saved to: {OUTPUT_FILE}")
    print(f"Successful solves: {successful_solve_count}")
    print(f"Failed solves: {failed_solve_count}")


if __name__ == "__main__":
    main()
