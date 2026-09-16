# Data sources and provenance

The public repository distributes the model-ready input `data/data.xlsx` and selected results/validation information. It does not redistribute raw third-party source files. This document records project evidence; it does not grant new rights over source data.

## Wind and PV profiles

The raw source headers inspected before release cleanup identify **Renewables.ninja**, version 1.4, with MERRA-2-based country profiles. The inspected inventory comprised 28 wind and 28 PV CSVs. Header metadata describe hourly UTC series and capacity factors; the preparation utility reads the time and national-profile columns.

The headers record the [CC BY-NC 4.0 license URL](https://creativecommons.org/licenses/by-nc/4.0/) and these references:

- Wind: [reference recorded in source metadata](https://doi.org/10.1016/j.energy.2016.08.068).
- PV: [reference recorded in source metadata](https://doi.org/10.1016/j.energy.2016.08.060).

These are transcribed source attributions. Consult Renewables.ninja and the original dataset terms for applicable attribution and use conditions. Only processed profiles incorporated into the model-ready workbook are distributed here; the raw Renewables.ninja CSV files are excluded.

## Day-ahead electricity prices

The inspected source CSV headers identify country, ISO3 code, UTC/local datetime and price in EUR/MWhe. The preparation utility reads UTC datetime and price; the optimization models treat model-ready prices as EUR/MWh.

No upstream price provider, download URL or source license was established from the retained documentation or the inspected source-file attribution. The format alone does not establish a provider. A verified record of additional sources or manual corrections was not identified, so no such history is asserted here. Provider attribution and applicable terms remain to be documented by the author.

## Model-ready input

`data/data.xlsx` is the numerical workbook used directly by the released optimization code. Its 2019–2024 sheets contain the study's wind/PV profiles and electricity-price series, identified by `Wind_`, `PV_` and `Price_` country-row labels.

The raw-data utility processes 2015–2024, removes leap-day rows, retains the first duplicate timestamp, aligns hourly series and records missing data. It writes `tools/raw_data/result.xlsx`, not `data/data.xlsx`. These rules do not establish a complete documented reconstruction of the final input workbook or a history of manual corrections.

The workbook is provided for reproducibility and is not covered by the MIT software license. See [DATA_LICENSE.md](DATA_LICENSE.md).

## Raw data availability

Raw third-party source files are not redistributed because original datasets should be obtained from their providers and including them would unnecessarily enlarge the repository. Obtain wind/PV source profiles from Renewables.ninja using the source references above. The original price provider must first be confirmed by the author; this repository cannot currently supply a verified acquisition link for those files.

Users wishing to reconstruct upstream datasets must obtain the appropriate source versions and comply with the providers' terms. The released model-ready workbook can be used directly without reconstructing those datasets.

## Validation

`tools/raw_data/data_check_summary.xlsx` is an existing preprocessing/validation report with sheets for file matching, annual expected/actual hours, missing/duplicate hours, missing values, status/notes and read errors. It is not a correction log and does not prove complete reconstruction of the final model-ready input.

`sensitivity check/Storage duration/storage_duration_validation_checks.csv` records checks for that analysis, rather than corrections to the source dataset.

No dedicated correction-log file was identified. The validation workbook retains its original contents, including historical source-path records.
