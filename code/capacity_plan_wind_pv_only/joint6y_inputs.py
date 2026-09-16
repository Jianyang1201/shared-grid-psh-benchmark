"""Input helpers for the independently optimized wind-PV-only benchmark.

The loader, country matching, concatenation, CRF and metric helpers are adapted
from ``code/Joint6Y_ContCap/Joint6Y_ContCap.py``. Country display names follow
``figures/fig_11/fig_11.py``. Importing this module performs no file I/O and never
imports the hybrid script, whose top-level statements would run optimization.
"""

from __future__ import annotations

import calendar
from pathlib import Path

import numpy as np
import pandas as pd


COUNTRY_NAMES = {
    "AT": "Austria",
    "BE": "Belgium",
    "BG": "Bulgaria",
    "CH": "Switzerland",
    "CZ": "Czechia",
    "DE": "Germany",
    "DK": "Denmark",
    "EE": "Estonia",
    "ES": "Spain",
    "FI": "Finland",
    "FR": "France",
    "GR": "Greece",
    "HR": "Croatia",
    "HU": "Hungary",
    "IE": "Ireland",
    "IT": "Italy",
    "LT": "Lithuania",
    "LU": "Luxembourg",
    "LV": "Latvia",
    "NL": "Netherlands",
    "NO": "Norway",
    "PL": "Poland",
    "PT": "Portugal",
    "RO": "Romania",
    "SE": "Sweden",
    "SI": "Slovenia",
    "SK": "Slovakia",
    "UK": "United Kingdom",
}
COUNTRY_CODES = tuple(COUNTRY_NAMES)


def CRF(i, n):
    """Capital recovery factor, unchanged from the hybrid joint model."""
    if i == 0:
        return 1 / n
    return (i * (1 + i) ** n) / ((1 + i) ** n - 1)


def safe_div(numerator, denominator):
    if denominator is None or abs(denominator) < 1e-12:
        return np.nan
    return numerator / denominator


def required_sheet_names(target_years):
    return [str(year) for year in target_years]


def extract_year_sheet_profile(year_df, data_type, year):
    """Keep the hybrid loader's prefix matching and original column order."""
    row_prefix = {"wind": "Wind", "pv": "PV", "price": "Price"}[data_type]
    prefix = f"{row_prefix}_"
    labels = year_df.iloc[:, 0].astype(str).str.strip()
    matching_rows = labels.str.lower().str.startswith(prefix.lower())
    profile_df = year_df.loc[matching_rows].copy()
    if profile_df.empty:
        raise ValueError(
            f"Data check failed: missing rows with prefix '{prefix}' in sheet '{year}'."
        )

    normalized_countries = labels.loc[matching_rows].str[len(prefix):].str.strip()
    if normalized_countries.empty or normalized_countries.eq("").any():
        raise ValueError(
            f"Data check failed: invalid country labels with prefix '{prefix}' in sheet '{year}'."
        )
    if normalized_countries.duplicated().any():
        duplicates = normalized_countries[normalized_countries.duplicated()].tolist()
        raise ValueError(
            f"Data check failed: duplicate country labels with prefix '{prefix}' "
            f"in sheet '{year}': {duplicates}."
        )

    profile_df.iloc[:, 0] = normalized_countries.to_numpy()
    return profile_df.reset_index(drop=True)


def _validate_hour_headers(year_df, year):
    """Validate source timestamps without reindexing or replacing any data.

    The existing workbook has 8760 hourly columns in every year, with February
    29 already omitted in 2020 and 2024. Parse the actual month/day/hour headers
    just as the existing wind-PV-only reference does; do not synthesize hours.
    """
    if year_df.shape[1] != 8761:
        raise ValueError(
            f"Data check failed: sheet '{year}' has {year_df.shape[1] - 1} hourly "
            "columns; the existing joint input convention requires 8760."
        )
    labels = [str(label).strip() for label in year_df.columns[1:]]
    try:
        timestamps = pd.DatetimeIndex(pd.to_datetime(
            [f"{year}-{label}" for label in labels],
            format="%Y-%m-%d %H:%M",
            errors="raise",
        ))
    except (ValueError, TypeError) as exc:
        raise ValueError(
            f"Data check failed: invalid source hourly headers in sheet '{year}': {exc}"
        ) from exc

    if timestamps.has_duplicates or not timestamps.is_monotonic_increasing:
        raise ValueError(
            f"Data check failed: duplicate or out-of-order source hours in sheet '{year}'."
        )
    if (
        timestamps[0] != pd.Timestamp(year=year, month=1, day=1, hour=0)
        or timestamps[-1] != pd.Timestamp(year=year, month=12, day=31, hour=23)
        or not (timestamps.year == year).all()
        or not (timestamps.minute == 0).all()
        or not (timestamps.second == 0).all()
    ):
        raise ValueError(
            f"Data check failed: source hours do not cover the expected full year {year}."
        )
    if ((timestamps.month == 2) & (timestamps.day == 29)).any():
        raise ValueError(
            f"Data check failed: February 29 is present in sheet '{year}'; "
            "the existing joint input omits that day. No input hours were changed."
        )

    differences = timestamps[1:] - timestamps[:-1]
    expected_hours = np.ones(len(differences), dtype=int)
    if calendar.isleap(year):
        after_february = timestamps[1:] == pd.Timestamp(year=year, month=3, day=1)
        expected_hours[after_february] = 25
    if not (differences == pd.to_timedelta(expected_hours, unit="h")).all():
        raise ValueError(
            f"Data check failed: missing or irregular source hourly columns in sheet '{year}'."
        )


def load_yearly_data(excel_file, target_years):
    yearly_data = {}
    for year in target_years:
        sheet_name = str(year)
        # Identical read_excel convention to Joint6Y_ContCap: no resampling,
        # interpolation, leap-day insertion/deletion, or price transformation.
        year_df = pd.read_excel(excel_file, sheet_name=sheet_name, header=0)
        _validate_hour_headers(year_df, year)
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
            f"Data check failed: country '{country}' is missing in sheet '{sheet_name}' "
            f"for year {year}."
        )
    if len(matched_rows) > 1:
        raise ValueError(
            f"Data check failed: country '{country}' appears multiple times in "
            f"sheet '{sheet_name}' for year {year}."
        )

    raw_series = df.loc[matched_rows[0]].iloc[1:]
    numeric_series = pd.to_numeric(raw_series, errors="coerce")
    values = numeric_series.astype(float).to_numpy()
    if not np.isfinite(values).all():
        bad_columns = numeric_series.index[~np.isfinite(values)].tolist()[:5]
        raise ValueError(
            f"Data check failed: non-numeric, missing, or non-finite values for "
            f"country '{country}', year {year}, sheet '{sheet_name}', "
            f"columns {bad_columns}."
        )
    return values


def load_inputs(data_file: str | Path, target_years, country_range=(1, 28)):
    """Return (yearly_data, countries), preserving the 2019 Wind market order."""
    target_years = list(target_years)
    if target_years != list(range(2019, 2025)):
        raise ValueError("This benchmark requires joint target years 2019-2024 in that order.")
    if tuple(country_range) != (1, 28):
        raise ValueError("This benchmark requires all 28 original markets: country_range=(1, 28).")

    with pd.ExcelFile(data_file) as excel_file:
        missing_sheets = [
            sheet for sheet in required_sheet_names(target_years)
            if sheet not in excel_file.sheet_names
        ]
        if missing_sheets:
            raise ValueError(f"Data check failed: missing required sheets: {missing_sheets}.")
        yearly_data = load_yearly_data(excel_file, target_years)

    first_wind_sheet = f"wind{target_years[0]}"
    coun_start, coun_end = country_range
    countries = yearly_data[first_wind_sheet].iloc[coun_start - 1:coun_end, 0].tolist()
    expected_countries = set(COUNTRY_CODES)
    for year in target_years:
        for data_type in ("wind", "pv", "price"):
            sheet_name = f"{data_type}{year}"
            profile_df = yearly_data[sheet_name]
            actual_countries = profile_df.iloc[:, 0].astype(str).str.strip().tolist()
            if len(actual_countries) != 28 or set(actual_countries) != expected_countries:
                missing = sorted(expected_countries - set(actual_countries))
                extra = sorted(set(actual_countries) - expected_countries)
                raise ValueError(
                    f"Data check failed: sheet '{sheet_name}' must contain exactly the "
                    f"28 original markets; missing={missing}, unexpected={extra}."
                )
            for country in countries:
                values = get_country_series(profile_df, country, sheet_name, year)
                if data_type in ("wind", "pv") and ((values < 0) | (values > 1)).any():
                    raise ValueError(
                        f"Data check failed: capacity factors outside [0, 1] for "
                        f"country '{country}', year {year}, sheet '{sheet_name}'. "
                        "Values have not been clipped or otherwise modified."
                    )
    return yearly_data, countries


def build_country_profiles(country, yearly_data, target_years):
    """Concatenate the original hourly profiles with one slice per input year."""
    wind_parts = []
    pv_parts = []
    price_parts = []
    year_slices = {}
    yearly_hours = {}
    cursor = 0

    for year in target_years:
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
                f"Data check failed: country '{country}', year {year}, "
                f"wind/PV/price lengths differ: {lengths}."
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
            f"Data check failed: country '{country}' concatenated wind/PV/price "
            f"lengths differ (wind={len(wind_profile)}, pv={len(pv_profile)}, "
            f"price={len(price)})."
        )
    if total_hours != sum(yearly_hours.values()):
        raise ValueError(
            f"Data check failed: country '{country}' total_hours={total_hours}, "
            f"but sum of yearly hours={sum(yearly_hours.values())}."
        )
    return wind_profile, pv_profile, price, total_hours, year_slices, yearly_hours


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
