# Reproducibility notes

- **Scope:** retained main optimization analyses, the same-capacity wind/PV reference, and the Storage duration and Grid-use charge sensitivities. Plotting and manuscript-production code are excluded.
- **Input:** `data/data.xlsx` supplies the model-ready 2019–2024 series required by the optimization models. Raw third-party files are not included, and preprocessing is not a prerequisite.
- **Dependencies:** the reference comparison and Storage duration analysis additionally require the included `code/Joint6Y_ContCap/result_joint6y_contcap_summary.xlsx`. To recompute the full chain, generate this summary first. The independent wind/PV design imports its adjacent input helper and the reference module's dispatch function, without reading prior result workbooks.
- **Paths:** `code/common/paths.py` and the retained scripts derive paths from their source locations. Preserve the directory layout; README commands are repository-relative.
- **Settings:** scripts retain their existing country selections and scientific settings. In particular, `Joint1Y_6_ContCap` currently selects country rows 1–2, while its annual sweep counterpart has zero wind/PV bounds. Inspect the supplied configuration before choosing the extent of a new run.
- **Grid-use charge:** the existing result workbook is renamed to `grid_use_charge_sensitivity_results.xlsx` without changing its contents. Its archived field labels remain as originally saved; future exports use the updated `grid_use_charge` terminology. No charge values or calculations were changed.
- **Large outputs:** the six-year continuous-capacity hourly dispatch workbook and the same-capacity wind/PV hourly workbook exceed 100 MiB and are omitted. Their retained generating scripts regenerate them. No retained analysis needs either omitted workbook as a pre-existing input.
- **Environment:** install the six third-party packages in `requirements.txt`; optimization requires the user's own Gurobi installation/license. No exact tested environment lockfile is supplied.
- **Reruns:** scripts can overwrite supplied results. Runtime, alternate optima and XLSX metadata may vary; compare scientific values using the existing model tolerances. No models or preprocessing were executed during release cleanup.
- **Upstream reconstruction:** the raw-data utility assembles/checks independently acquired source files and writes its own intermediate workbook. A complete documented transformation to `data/data.xlsx` is not provided. The validation report is not a correction log.
- **Archived provenance:** some retained workbooks contain historical absolute paths in provenance cells or Excel metadata. These workbooks remain unchanged; those paths are not used by the portable input configuration.

See [README.md](README.md) for commands, [DATA_SOURCES.md](DATA_SOURCES.md) for provenance and [DATA_LICENSE.md](DATA_LICENSE.md) for data terms.
