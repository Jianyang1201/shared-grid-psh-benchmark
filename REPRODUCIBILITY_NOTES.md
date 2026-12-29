# Reproducibility notes

## Scope

The repository reproduces every computed figure and table of the paper (main text Fig. 4–10 and Table 2; Supplementary Fig. S1–S6 and Tables S4–S11; Table S6 only defines the dispatch scenarios) from `data/data.xlsx`. The mapping from paper items to scripts and result files is in the [README](README.md). Fig. 1 is illustrative and Fig. 3 is a diagram; Fig. 2 needs a schematic that is not distributed.

## Model and solver settings

- **Units.** Everything is normalised to a 1 MW grid connection: PSH 1 MW generation / 1 MW pumping, 8 h storage (8 MWh), round-trip efficiency 0.75 applied on pumping, connection limits 1 MW export and 1 MW import, wind and PV 0–6 MW each. 28 markets, 2019–2024, 8,760 h per year (29 February removed). Parameters are in `core/config.py`.
- **Dispatch.** Annual perfect foresight: each year is optimised separately with the storage full at the start and end of the year (E₀ = E_T = E_max); no energy is carried between years. Designs (C_h*, C_v*) use the same capacities in all six years and maximise the six-year mean net annualised benefit.
- **Solver.** Gurobi (results produced with 13.0; spot-checked with 14.0) with `MIPGap = 0.01` (1 %), `TimeLimit = 300` s per model and Gurobi's default thread count (`config.GUROBI_PARAMS`; `--threads` overrides). The rolling-horizon and daily-cyclic experiments use one thread per model and run markets in parallel processes.
- **Solver, second revision.** The out-of-sample, connection-cost and capacity-grid runs use the settings above (default of the scripts: two threads per model, six markets in parallel). The fixed-speed pump runs, including their continuous-pumping control, use `MIPGap = 0.001` (0.1 %) and `TimeLimit = 900` s per market-year model, because the differences are small; all models reached this gap.
- **Throughput regularisation.** The solver objective contains a small penalty of 0.01 EUR/MWh on PSH generation and pumping (`config.THROUGHPUT_PENALTY`); it is excluded from all reported economic quantities.
- **Wind–PV-only operation.** Without PSH, output is exported as min(available, 1 MW) when the price is ≥ 0 and curtailed otherwise; no imports.

## Robustness experiments

| Name | Dispatch | Decision prices | Script |
|---|---|---|---|
| S0 | Annual perfect foresight (main results) | actual | `run/01`, `run/03` |
| S0-D | Annual perfect foresight with a daily storage cycle: the level at every midnight equals one free level L per market-year | actual | `sensitivity/daily_cyclic_soc.py` |
| S1 | Each day solved alone over 24 h; storage half full at every midnight (full at the start and end of the year) | actual | `sensitivity/rolling_horizon.py` |
| S2 | 48 h window rolled daily, first 24 h executed; window end level ≥ window start level | actual | `sensitivity/rolling_horizon.py` |
| S3 | As S2 | naive forecast (Weron, 2014): the previous day on Tue–Fri, the same weekday one week earlier on Sat–Mon | `sensitivity/rolling_horizon.py` |

Wind and PV output is known in all experiments; only prices are uncertain. Executed dispatch is settled at actual prices. Retention is the six-year mean under Sk divided by the S0 value per market; Table 2 reports cross-market medians [min, max], and G under Sk uses the standalone profit of the same scenario.

## Rerunning

- **Order and resume files.** Scripts save per-market parquet files in `results/<step>/parts/` and skip markets that are already done (`--overwrite` recomputes). These files and the hourly dispatch files in `results/<step>/hourly/` are not distributed; later steps read the parts of earlier steps, so run the chain in the README order. The result workbook of a step is rebuilt from all saved markets after each run, so a run with `--markets` writes a workbook that contains only those markets.
- **Expected deviations.** With a 1 % MIP gap, reruns on another machine, Gurobi version or thread count may return a different near-optimal solution. Economic results typically agree far inside the gap, but individual dispatch hours, operating indicators of degenerate dispatches (for example the split of the hybrid benefit between PSH and wind–PV) and continuous capacities can differ slightly. `tools/spot_check_results.py MARKET` re-solves a sample for one market and compares it column by column with the saved parts of a full run.
- **Input cache.** `core/data.py` caches the workbook as `data/cache/*.npz` and refreshes it when `data.xlsx` changes.
- **Runtime.** The full chain solves many thousands of mixed-integer models; the capacity sweep, the design window and the rolling-horizon experiments take the longest. Every script can be interrupted and restarted without losing finished markets.
- **Tests.** `python -m unittest tests.test_core -v` checks the data shapes, the indicator formulas and a set of model results against the original (v1) programs; it needs Gurobi and takes under a minute.

## Changes

### Second revision

Files starting with `R2_` or `r2_` were added: out-of-sample tests and runs without 2022, additional and separate connection costs, a 4 × 4 grid of pumping and connection capacities, G by storage duration, fixed-speed pumps and the wind-to-PSH proportions of the Tâmega complex; `sensitivity/diagnostics/vre_cost_plus20.py` was added as well. `core/model.py` and `core/cases.py` gained optional plant and solver settings (pumping and connection capacity, capacity bound, number of fixed-speed pumps, additional wind and PV cost, MIP gap, time limit); their defaults reproduce the base case, and the earlier result workbooks are unchanged. The layout of Fig. 2 and one axis label of Fig. 8 were updated.

The summary sheets of `R2_c5_connection_cost.xlsx`, `R2_c6_capacity_grid.xlsx` and `R2_c7_fixed_speed_1_4.xlsx` contain two columns, `markets_G_positive` and `markets_G_not_positive` (G > 0), that the current `r2_common.py` no longer writes; it keeps the counts relative to 0.1 kEUR/yr. A rerun omits these two columns.

### First revision

The first public release (commit `36c525d`, initial submission) contained the original per-analysis programs. The first revision replaced them with one shared model (`core/`) and numbered scripts. The main modelling change is the storage boundary: each year now starts and ends with full storage (the v1 joint design used one continuous six-year storage trajectory, still available as `run/03_hybrid_design.py --soc-link continuous`). Zero prices are treated as exportable throughout, and benefit–cost ratios use annualised capital cost plus fixed O&M as the denominator. The input data are unchanged.
