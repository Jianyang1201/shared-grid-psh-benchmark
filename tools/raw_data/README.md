# Raw-data preparation and price corrections

These utilities document how `data/data.xlsx` was built. They are not needed to run the models, and the raw source files are not distributed (see [DATA_SOURCES.md](../../DATA_SOURCES.md)).

| File | Role |
|---|---|
| `prepare_raw_wind_solar_price_2015_2024.py` | Step 1. Reads raw Renewables.ninja wind/PV CSVs from `data/raw/wind_solar/` and Ember price CSVs from `data/raw/price/`, removes 29 February, keeps the first of duplicate timestamps, aligns all series to hourly UTC and writes `result.xlsx` (one sheet per year, 2015–2024) and the validation report `data_check_summary.xlsx` next to this script. |
| `data_check_summary.xlsx` | Validation report of step 1 (file matching, hours per year, missing and duplicate hours, missing values, read errors). |
| `clean_ember_price_2019_2024_with_entso.py` | Step 2. Reads the Ember-based 2019–2024 workbook of step 1 (`result_EMBER*.xlsx`) and ENTSO-E day-ahead prices in the same layout (`result_ENTSO*.xlsx`, both placed next to this script), fills missing Ember prices and replaces implausible constant stretches with ENTSO-E values (searching a ±72 h shift against the neighbouring hours), and writes `result_EMBER_cleaned_2019_2024_by_ENTSO.xlsx` and the correction log. |
| `correction_log_2019_2024.txt`, `.xlsx` | Every corrected hour, its source period and the shift used. |

The cleaned workbook of step 2 is `data/data.xlsx` (byte-identical). The ENTSO-E prices were downloaded from the ENTSO-E Transparency Platform; the download script is not part of this repository.
