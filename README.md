# Shared-grid wind–PV–PSH benchmark

This repository provides model-ready input data, optimization code, selected numerical results and validation information for a study of wind and photovoltaic (PV) additions behind the existing, capacity-constrained grid connection of a pumped-storage hydropower (PSH) plant across European day-ahead markets.

The main design retains the existing PSH plant and its shared grid connection. The same-capacity wind–PV-only case uses the hybrid design's wind/PV capacities as an analytical reference. A separate program optimizes an independent wind/PV-only design.

## Repository scope

| Location | Contents |
|---|---|
| `code/` | Main optimization analyses, reference comparison, input helpers and selected results. |
| `data/data.xlsx` | Model-ready wind/PV and electricity-price inputs for 2019–2024. |
| `sensitivity check/Storage duration/` | Storage duration sensitivity and selected results. |
| `sensitivity check/Grid-use charge/` | Grid-use charge sensitivity and its result workbook. |
| `tools/raw_data/` | Optional preprocessing/validation utility and an existing validation report. |

Raw third-party source datasets, plotting scripts, manuscript production files, historical development artifacts and very large generated hourly workbooks are excluded.

## Data and software

`data/data.xlsx` is the input workbook read directly by the optimization programs. Raw source files are not redistributed; obtain them from the original providers if needed. See [DATA_SOURCES.md](DATA_SOURCES.md) for the documented provenance and remaining attribution limitations.

Use Python 3 and install the required packages:

```text
python -m pip install -r requirements.txt
```

Optimization requires the user's own valid Gurobi installation/license. Package versions are unpinned; `requirements.txt` is not an environment lockfile.

## Analyses

| Group | Purpose |
|---|---|
| `Joint1Y_6_ContCap` | Independent annual continuous wind/PV capacity optimization. The supplied script currently selects country rows 1–2. |
| `Joint1Y_6_Sweep` | Annual dispatch over fixed capacity cases; the supplied zero wind/PV bounds select the standalone-PSH baseline. |
| `Joint6Y_ContCap` | Joint six-year continuous-capacity design and dispatch. |
| `Joint6Y_Sweep` | Fixed wind/PV capacity sweep with independent annual dispatch over 2019–2024. |
| `capacity_plan_wind_pv_only` | Independent wind/PV-only capacity optimization over the six-year period. |
| `wind–PV-only` | Same-capacity wind/PV reference and curtailment comparison using the hybrid capacity summary. |

The retained manuscript sensitivities are **Storage duration** and **Grid-use charge**. Storage duration compares standalone PSH and the optimized wind/PV configuration. Grid-use charge reoptimizes standalone-PSH dispatch for a charge on pumping-side grid electricity: the objective subtracts the charge in EUR/MWh multiplied by pumping electricity in MWh. The charge is not applied to generation. The retained levels are 0, 2.5, 5, 7.5, 10 and 12.5 EUR/MWh.

## Running the code

Run these commands from the repository root. Data and output locations are derived from the script locations, so the repository can be stored elsewhere without editing machine-specific paths. Scripts retain their supplied country/scenario settings and may overwrite existing outputs when rerun.

The main joint design is:

```text
python "code/Joint6Y_ContCap/Joint6Y_ContCap.py"
```

Its supplied `result_joint6y_contcap_summary.xlsx` is also an input to:

```text
python "code/wind–PV-only/calculate_curtailment_comparison.py"
python "sensitivity check/Storage duration/run_storage_duration_sensitivity.py"
```

These two programs can use the included summary directly. If recomputing the dependency chain, run the joint design first.

The following analyses do not require previously generated optimization results:

```text
python "code/Joint1Y_6_ContCap/Joint1Y_6_ContCap.py"
python "code/Joint1Y_6_Sweep/Joint1Y_6_Sweep.py"
python "code/Joint6Y_Sweep/Joint6Y_Sweep.py"
python "code/capacity_plan_wind_pv_only/optimize_wind_pv_only_joint6y.py"
python "sensitivity check/Grid-use charge/Joint1Y_6_Sweep_grid-use_charge_sensitivity.py"
```

The independent wind/PV optimizer needs its adjacent `joint6y_inputs.py` and imports the reference module's `reference_dispatch()` function; it does not read saved reference results.

## Selected and omitted outputs

Selected numerical outputs remain beside their generating programs. Grid-use charge writes `grid_use_charge_sensitivity_results.xlsx`. The supplied workbook retains its original field labels to preserve the archived file unchanged; future exports use `grid_use_charge` labels.

Two hourly outputs exceed the release size limit and are omitted:

| Omitted output | Regenerating script |
|---|---|
| `code/Joint6Y_ContCap/result_joint6y_contcap_dispatch_timeseries.xlsx` | `code/Joint6Y_ContCap/Joint6Y_ContCap.py` |
| `code/wind–PV-only/wind_pv_only_hourly_results.xlsx` | `code/wind–PV-only/calculate_curtailment_comparison.py` |

They are not prerequisites for the retained models. The reference program creates its hourly workbook before checking it within the same run. These files and raw source data are explicitly ignored by `.gitignore`.

## Optional preprocessing and validation

`tools/raw_data/prepare_raw_wind_solar_price_2015_2024.py` is provided as a preprocessing/validation utility for independently acquired raw files. It expects source files under `data/raw/wind_solar/` and `data/raw/price/` and writes `result.xlsx` and `data_check_summary.xlsx` beside itself. Raw files are not included, and this utility does not provide a fully documented end-to-end reconstruction of `data/data.xlsx`.

See [REPRODUCIBILITY_NOTES.md](REPRODUCIBILITY_NOTES.md) for scope and dependencies.

## License

Code — project-authored source code is licensed under the [MIT License](LICENSE).

Data — the model-ready workbook is not covered by the MIT software license. See [DATA_LICENSE.md](DATA_LICENSE.md) and [DATA_SOURCES.md](DATA_SOURCES.md) for source terms and attribution.

## Citation

Publication details will be added when the manuscript record is available.
