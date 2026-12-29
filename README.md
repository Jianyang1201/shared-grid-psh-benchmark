# Shared grid connection of existing pumped storage with wind and solar PV

Code, model-ready input data and result tables for

> Sharing the grid connection of existing pumped storage with wind and solar PV: Economic value in European day-ahead markets. *Energy*, under revision (manuscript EGY-D-26-22312).

The study adds wind and PV behind the existing grid connection of a pumped-storage hydropower (PSH) plant and values the hybrid in 28 European day-ahead markets over 2019–2024. All results are normalised to **1 MW**: a 1 MW / 8 h PSH plant (round-trip efficiency 0.75) behind a 1 MW export / 1 MW import connection, with wind and PV capacities of 0–6 MW per MW of connection. Dispatch is optimised year by year with perfect foresight (storage full at the start and end of every year); wind/PV capacities are chosen to maximise the 2019–2024 mean net annualised benefit.

## Repository layout

| Path | Contents |
|---|---|
| `core/` | Model and shared code: parameters and paths (`config.py`), data loading, Gurobi model, economic and operating indicators, result I/O, command-line options |
| `run/` | Main analyses `01`–`08`, run in numerical order |
| `sensitivity/` | Grid-use charge, storage duration, design window, rolling-horizon dispatch (S1–S3) and daily-cyclic storage (S0-D); second-revision analyses `r2_*.py` (out-of-sample tests, additional and separate connection costs, plant configuration, fixed-speed pumps); `diagnostics/` holds post-processing (Table S7, Fig. 7 exception markets, daily storage profile, wind and PV costs +20 %) |
| `tools/` | Representative-market clustering (`representative_markets.py`), a staleness spot check, and the raw-data preprocessing and price-correction utilities (`raw_data/`) |
| `plotting/` | Figure scripts; they read `results/` and `data/` only and never solve a model |
| `tests/` | Unit and regression tests |
| `data/` | `data.xlsx` (model input) and Natural Earth country boundaries (`shp/`) |
| `results/` | Result workbooks behind every number in the paper |
| `docs/figures.md` | Definitions of all indicators |

## Installation

Python ≥ 3.11 and a [Gurobi](https://www.gurobi.com) licence (tested with Gurobi 13.0 and 14.0) are required for the optimisation; plotting needs no licence.

```text
python -m venv .venv
.venv\Scripts\activate            # Windows; on Linux/macOS: source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest tests.test_core -v      # under a minute, needs Gurobi
```

## Running

All commands are run from the repository root; paths are resolved relative to the repository.

```text
python run/01_standalone_psh.py          # standalone PSH: profit pi_PSH, break-even investment
python run/02_hybrid_sweep.py            # 7 x 7 wind/PV capacity sweep behind the PSH
python run/03_hybrid_design.py           # hybrid design C_h* (also writes hourly dispatch)
python run/04_vre_only_design.py         # wind-PV-only design C_v* on the same connection; G
python run/05_mechanism.py               # operating mechanism at C_h*
python run/06_connection_utilisation.py  # use of the shared connection (writes hourly files)
python run/07_pumping_sources_windpv.py  # pumping sources split into wind and PV
python run/08_negative_price_check.py    # pumping price, imports and negative prices (needs 03 and 06 hourly files)

python sensitivity/grid_use_charge.py
python sensitivity/storage_duration.py
python sensitivity/design_window.py
python sensitivity/rolling_horizon.py            # S1-S3; parallel over markets (--processes N)
python sensitivity/daily_cyclic_soc.py           # S0-D
python sensitivity/diagnostics/tables_s4_s5.py   # Table S7 -> results/tables/ (--no-docx without python-docx)
python sensitivity/diagnostics/bcr_exceptions.py
python sensitivity/diagnostics/soc_daily_profile.py

python tools/representative_markets.py   # prices only, no solver
python plotting/run_all.py                # all figures -> figures/ (or e.g. python plotting/run_all.py fig05 figS02)
```

Second-revision analyses. Files starting with R2_ or r2_ were added in the second revision. These scripts read only the distributed workbooks of the earlier steps, so they also run in a fresh clone:

```text
# need Gurobi
python run/01_standalone_psh.py --years 2019 2020 2021 2023 2024      # design and evaluation without 2022
python run/03_hybrid_design.py --years 2019 2020 2021 2023 2024
python run/04_vre_only_design.py --years 2019 2020 2021 2023 2024
python sensitivity/r2_out_of_sample.py --leave-one-out                # after the three runs above
python sensitivity/r2_connection_cost.py
python sensitivity/r2_capacity_grid.py
python sensitivity/r2_fixed_speed_1_4.py
python sensitivity/r2_tamega_ratio.py

# no optimisation
python sensitivity/r2_separate_connection.py                          # gurobipy must be installed, no licence used
python sensitivity/r2_c4_separate_reoptimized.py                      # after r2_separate_connection.py; no Gurobi
python sensitivity/r2_storage_duration_G.py                           # no Gurobi
python sensitivity/diagnostics/vre_cost_plus20.py                     # no Gurobi
```

`sensitivity/r2_common.py` holds shared helpers. `sensitivity/r2_capacity_ratios.py` is included only as a shared module of `r2_capacity_grid.py`; its own result workbook is not distributed. The `r2_*` optimisation scripts take `--markets`, `--processes`, `--threads` and `--overwrite`. The three `*_y2019-2020-2021-2023-2024.xlsx` workbooks in `results/` are the runs without 2022 that `r2_out_of_sample.py` reads.

Common options of `run/` scripts and most sensitivity scripts: `--markets AT DE …` (`rep` = the four representative markets ES, CZ, UK, IE), `--years`, `--threads`, `--overwrite`. Each script saves per-market resume files in `results/<step>/parts/` and skips markets that are already done; the result workbook `results/<step>.xlsx` is then rebuilt from all saved markets. **A run restricted with `--markets` therefore rewrites the workbook with those markets only**; use a separate copy of the repository for partial runs.

The per-market resume files (`parts/`) and hourly dispatch files (`hourly/`) are not distributed (they are regenerated by the scripts). Later steps read the resume files of earlier steps, so a fresh clone must run the chain in the order above (at least `run/01` and `run/03` before any later step). The plotting scripts need only the distributed workbooks, except Fig. S3 (hourly files of `run/03`) and Fig. S6 (hourly files of `run/06`).

## Figures and tables of the paper

| Paper item | Content | Computed by | Result file (sheet) | Plotting script |
|---|---|---|---|---|
| Fig. 1 | Concept (illustrative) | – | – | `plotting/fig01_concept.py` |
| Fig. 2 | Case scope and inputs | input data | `data/data.xlsx`, `data/shp/` | `plotting/fig02_case_inputs.py` (panel b schematic not distributed; skipped by `run_all.py`) |
| Fig. 4 | Standalone PSH: price spread, π_PSH, break-even investment | `run/01_standalone_psh.py` | `01_standalone_psh.xlsx` (annual) | `plotting/fig04_standalone_psh.py` |
| Fig. 5 | Capacity response, four representative markets | `run/02_hybrid_sweep.py`, `run/03_hybrid_design.py` | `02_hybrid_sweep.xlsx` (points), `03_hybrid_design.xlsx` (summary) | `plotting/fig05_capacity_response.py` |
| Fig. 6 | Optimal wind–PV mix C_v*, C_h* (maps) | `run/03`, `run/04_vre_only_design.py` | `03_hybrid_design.xlsx`, `04_vre_only_design.xlsx` (summary) | `plotting/fig06_design_map.py` |
| Fig. 7 | G; ΔNAB_h vs NAB_v; BCR_h vs BCR_v | `run/04_vre_only_design.py` (after 01, 03) | `04_vre_only_design.xlsx` (comparison) | `plotting/fig07_connection_use_comparison.py` |
| Fig. 8 | PSH operation and pumping sources | `run/05_mechanism.py`, `run/07_pumping_sources_windpv.py` | `05_mechanism.xlsx` (price_bins_summary, curtailment_bins_summary), `07_pumping_sources_windpv.xlsx` (by_market) | `plotting/fig08_operation.py` |
| Fig. 9 | Capture prices | `run/05_mechanism.py` | `05_mechanism.xlsx` (summary) | `plotting/fig09_capture_prices.py` |
| Fig. 10 | Storage duration 4–12 h | `sensitivity/storage_duration.py` | `sensitivity_storage_duration.xlsx` (thresholds) | `plotting/fig10_storage_duration.py` |
| Table 2 | Rolling-horizon robustness (S0–S3) | `sensitivity/rolling_horizon.py` | `rolling_horizon.xlsx`: retention medians [min, max] in key_numbers (`retention_pi_psh_*`, `retention_nab_hybrid_*`); mean G from summary, G = `nab_hybrid` − max(`pi_psh`, `nab_vre_only`) per market (also the "Mean" row of Table S7) | – |
| Fig. S1 | Representative-market selection | `tools/representative_markets.py` | `representative_markets.xlsx` | `plotting/figS01_representative_markets.py` |
| Fig. S2 | Capacity response, all 28 markets | `run/02`, `run/03` | as Fig. 5 | `plotting/figS02_capacity_response_all.py` |
| Fig. S3 | 96 h dispatch examples | `run/03_hybrid_design.py` | `03_hybrid_design.xlsx` (summary) and `03_hybrid_design/hourly/` (regenerated) | `plotting/figS03_dispatch_96h.py` |
| Fig. S4 | Grid-use charge on pumping | `sensitivity/grid_use_charge.py` | `sensitivity_grid_use_charge.xlsx` (summary, by_charge) | `plotting/figS06_grid_use_charge.py` |
| Fig. S5 | Design window (single-year vs six-year designs) | `sensitivity/design_window.py` | `sensitivity_design_window.xlsx` (designs, evaluation) | `plotting/figS07_design_window.py` |
| Fig. S6 | Connection-use duration curves | `run/06_connection_utilisation.py` | `06_connection_utilisation.xlsx` (by_market) and `06_connection_utilisation/hourly/` (regenerated) | `plotting/figS08_connection_duration.py` |
| Table S4 | Out-of-sample tests and the effect of 2022 | `sensitivity/r2_out_of_sample.py` | `R2_c8_out_of_sample.xlsx` (summary; the last column averages the six-year designs in yearly_terms over the evaluation years) | – |
| Table S5 | Per-market G in the tests of Table S4 | `sensitivity/r2_out_of_sample.py` | `R2_c8_out_of_sample.xlsx` (by_market) | – |
| Table S6 | Dispatch scenarios (definitions only) | – | – | – |
| Table S7 | Retention and G under S0-D, S1, S2, S3 | `sensitivity/rolling_horizon.py`, `sensitivity/daily_cyclic_soc.py`, `sensitivity/diagnostics/tables_s4_s5.py` | `rolling_horizon.xlsx`, `daily_cyclic_soc.xlsx` (summary) → `tables/table_S4_retention.csv`, `tables/table_S5_G.csv` | – |
| Table S8 | Additional connection cost borne by both cases | `sensitivity/r2_connection_cost.py` | `R2_c5_connection_cost.xlsx` (summary) | – |
| Table S9 | Per-market G with additional cost; break-even costs | `sensitivity/r2_connection_cost.py`; last column: `sensitivity/r2_c4_separate_reoptimized.py` | `R2_c5_connection_cost.xlsx` (by_market, break_even_by_market); last column: `R2_c4_separate_reoptimized.xlsx` (by_market, case `same_capacity`) | – |
| Table S10 | Pumping and connection capacities | `sensitivity/r2_capacity_grid.py` | `R2_c6_capacity_grid.xlsx` (summary, grid_G) | – |
| Table S11 | Fixed-speed pumps | `sensitivity/r2_fixed_speed_1_4.py` | `R2_c7_fixed_speed_1_4.xlsx` (summary); avoided curtailment uses `curtailment_rate_ref` of `05_mechanism.xlsx` | – |

Script file names keep the numbering of the first revision (for example, `figS06_grid_use_charge.py` draws Fig. S4 and `tables_s4_s5.py` computes Table S7).

Numbers in the text without a table of their own:

- Section S4.1, best 4 MW combination (265 kEUR/yr) and its distance from the optimum (29 kEUR/yr): `02_hybrid_sweep.xlsx` (points, best pair with 4 MW in total per market) and `03_hybrid_design.xlsx` (summary).
- Section S4.1, wind-to-PSH proportions of the Tâmega complex: `sensitivity/r2_tamega_ratio.py` → `R2_c3_tamega_ratio.xlsx`.
- Section S4.6, 61 % of the otherwise-curtailed output stored: pumping from otherwise-curtailed wind and PV in `07_pumping_sources_windpv.xlsx` (by_market) divided by `curtailment_mwh_ref` in `05_mechanism.xlsx` (summary), averaged over the 28 markets.
- Section S4.6, hours with more than 1 MW available: `R2_c4_separate_reoptimized.xlsx` (hours).
- Section S4.7, separate 1 MW connection: `sensitivity/r2_separate_connection.py` → `R2_c4_separate_connection.xlsx` (by_market; break-even cost = −`shared_minus_separate_free_1mw_keur` / CRF); first 1 MW of wind or PV: `R2_c4_separate_reoptimized.xlsx` (first_mw).
- Section S4.7, wind and PV costs +20 %: `sensitivity/diagnostics/vre_cost_plus20.py` (printed, no result file).
- Sections 3.4.2 and S4.8, G for 4–12 h of storage: `sensitivity/r2_storage_duration_G.py` → `R2_c6_storage_duration_G.xlsx`.

Result files are in `results/`. Model parameters (costs, lifetimes, efficiency, connection limits, solver settings) are defined once in `core/config.py`; indicator definitions are in [docs/figures.md](docs/figures.md). Money is in EUR per year per MW of connection (kEUR/yr in the paper); cross-market values are simple means over the 28 markets of the 2019–2024 market means unless stated otherwise.

`plotting/run_all.py` also draws Table E1 (`tableE1_operation.py`) and four diagnostic figures that are not numbered figures of the paper (`figS04_vre_only_capacity.py`, `figS05_spread_vs_profit.py`, `figS_bcr_exceptions.py`, `fig_rolling_horizon.py`).

## Data

`data/data.xlsx` holds hourly wind and PV capacity factors (Renewables.ninja) and day-ahead prices (Ember, with documented corrections from the ENTSO-E Transparency Platform) for 2019–2024; 29 February is removed, so every year has 8,760 hours. Sources, the price-correction log and the preprocessing utilities are described in [DATA_SOURCES.md](DATA_SOURCES.md) and [tools/raw_data/README.md](tools/raw_data/README.md). See [REPRODUCIBILITY_NOTES.md](REPRODUCIBILITY_NOTES.md) for solver settings and expected deviations on rerun.

## Licence

Code: [MIT License](LICENSE). Data: see [DATA_LICENSE.md](DATA_LICENSE.md); the input data are derived from third-party sources and are not covered by the MIT licence.

## Citation

Sharing the grid connection of existing pumped storage with wind and solar PV: Economic value in European day-ahead markets. *Energy*, under revision (EGY-D-26-22312). The full reference will be added on publication.

The first public release (initial submission) is commit `36c525d` of this repository.
