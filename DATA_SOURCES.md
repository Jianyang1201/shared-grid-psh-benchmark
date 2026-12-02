# Data sources and provenance

The repository distributes the model-ready input `data/data.xlsx`, country boundaries for the maps, result workbooks and the records of the data preparation (validation report and price-correction log). It does not redistribute raw third-party source files. This document records the provenance; it does not grant new rights over source data.

## Wind and PV profiles

The raw source headers identify **Renewables.ninja**, version 1.4, with MERRA-2-based country profiles (28 wind and 28 PV CSV files: current onshore wind fleet and national PV). Header metadata describe hourly UTC series of capacity factors; the preparation utility reads the time and national-profile columns.

The headers record the [CC BY-NC 4.0 license](https://creativecommons.org/licenses/by-nc/4.0/) and these references:

- Wind: Staffell, I., Pfenninger, S. (2016), *Energy* 114, 1224–1239, [doi:10.1016/j.energy.2016.08.068](https://doi.org/10.1016/j.energy.2016.08.068).
- PV: Pfenninger, S., Staffell, I. (2016), *Energy* 114, 1251–1265, [doi:10.1016/j.energy.2016.08.060](https://doi.org/10.1016/j.energy.2016.08.060).

Only the processed profiles in `data/data.xlsx` are distributed; the raw Renewables.ninja files can be downloaded from [renewables.ninja](https://www.renewables.ninja).

## Day-ahead electricity prices

Hourly day-ahead prices are from **Ember**, European wholesale electricity price data (one CSV per country with country, ISO3 code, UTC and local datetime and price in EUR/MWhe), available at [ember-energy.org](https://ember-energy.org) under the [CC BY 4.0 license](https://creativecommons.org/licenses/by/4.0/). The preparation utility reads the UTC datetime and the price; the models use EUR/MWh.

Missing values and implausible constant stretches in the Ember series for 2019–2024 were replaced with day-ahead prices from the **ENTSO-E Transparency Platform** ([transparency.entsoe.eu](https://transparency.entsoe.eu)); consult the ENTSO-E terms of use for reuse of those values. Every replaced hour is listed in the correction log (next section).

## Price corrections (2019–2024)

`tools/raw_data/correction_log_2019_2024.txt` (and the same records in `.xlsx`) lists all corrections, written by `tools/raw_data/clean_ember_price_2019_2024_with_entso.py`:

| Type | Market and year | Hours |
|---|---|---|
| Missing Ember values filled with ENTSO-E at the same hour | SK 2019 (1), SK 2020 (1), SK 2021 (11) | 13 |
| Constant Ember stretches replaced with ENTSO-E shifted by −24 h (best match with the neighbouring hours) | IE 2022 (25 + 73), IE 2023 (745), IE 2024 (49) | 892 |
| Constant Ember stretches replaced with ENTSO-E at the same hour | CH 2024 (25), GR 2024 (25) | 50 |

The log was checked against `data/data.xlsx` before this release: all 955 logged hours equal the ENTSO-E values in the logged positions (7 of them coincide with the replaced Ember value at the ends of stretches, so 948 cells actually change), and no other cell of the model-ready workbook differs from the output of the raw-data preprocessing utility. Wind and PV values were not corrected.

## Model-ready input

`data/data.xlsx` has one sheet per year (2019–2024) with rows `Wind_XX`, `PV_XX` (capacity factors) and `Price_XX` (EUR/MWh) for the 28 markets and 8,760 hourly columns (UTC; 29 February removed). It is the price-corrected output of the two utilities in `tools/raw_data/` (see its [README](tools/raw_data/README.md)):

1. `prepare_raw_wind_solar_price_2015_2024.py` assembles the raw Renewables.ninja and Ember files into one hourly workbook (removes 29 February, keeps the first of duplicate timestamps, aligns the series to UTC hours) and writes the validation report `data_check_summary.xlsx`.
2. `clean_ember_price_2019_2024_with_entso.py` applies the price corrections above and writes the correction log.

The raw files and the intermediate workbooks are not distributed.

## Validation report

`tools/raw_data/data_check_summary.xlsx` is the report of step 1 for 2015–2024 (file matching, expected and actual hours per year, missing and duplicate hours, missing values, read errors). For 2019–2024 its only findings are the missing Slovak prices (1, 1 and 11 values in 2019, 2020 and 2021), which are the missing-value fills of the correction log. The report keeps the source paths of the machine on which it was written.

## Country boundaries

`data/shp/ne_10m_admin_0_countries.*` are the [Natural Earth](https://www.naturalearthdata.com) 1:10m Admin 0 country boundaries (public domain), used for the maps of Fig. 2 and Fig. 6.
