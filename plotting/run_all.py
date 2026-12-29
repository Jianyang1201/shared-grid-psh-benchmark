"""Regenerate every figure and Table E1 from the files in results/ and data/ (no optimisation).

Usage: python plotting/run_all.py [name ...]     e.g. python plotting/run_all.py fig05 figS02
Each script's main() is called in turn; a failing script is reported and the others still run.
The exit code is 1 if any script failed. Scripts whose input file is missing are skipped with a note
(e.g. Fig. S3 and Fig. S6 before run/03 and run/06 have written their hourly files).
"""
import importlib
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import config   # noqa: E402

# (module, inputs that must exist); paths are relative to the repository root.
# Manuscript figures in the order of Section 3; Fig. 4-10 are also written to figures/manuscript_R1/
# (plotting.common.MANUSCRIPT_FIGURES). Fig. 3 (framework diagram) is not drawn by code. Fig. 2 is skipped
# because its schematic panel (data/external/fig2_b.pdf) is not distributed.
SCRIPTS = [
    ("fig01_concept", []),                                                              # Fig. 1
    ("fig02_case_inputs", ["data/external/fig2_b.pdf"]),                                # Fig. 2
    ("fig04_standalone_psh", ["results/01_standalone_psh.xlsx"]),                       # Fig. 4
    ("fig05_capacity_response", ["results/02_hybrid_sweep.xlsx", "results/03_hybrid_design.xlsx"]),   # Fig. 5
    ("fig06_design_map", ["results/03_hybrid_design.xlsx", "results/04_vre_only_design.xlsx"]),       # Fig. 6
    ("fig07_connection_use_comparison", ["results/04_vre_only_design.xlsx"]),           # Fig. 7
    ("fig08_operation", ["results/05_mechanism.xlsx"]),                                 # Fig. 8
    ("fig09_capture_prices", ["results/05_mechanism.xlsx"]),                            # Fig. 9
    ("fig10_storage_duration", ["results/sensitivity_storage_duration.xlsx"]),          # Fig. 10
    # Supplementary material (Fig. S1-S6), Table E1 and four diagnostic figures; file names keep the first-revision numbers
    ("figS01_representative_markets", ["results/representative_markets.xlsx"]),   # Fig. S1
    ("figS02_capacity_response_all", ["results/02_hybrid_sweep.xlsx", "results/03_hybrid_design.xlsx"]),   # Fig. S2
    ("figS03_dispatch_96h", ["results/03_hybrid_design.xlsx", "results/03_hybrid_design/hourly/ES.parquet"]),   # Fig. S3
    ("figS04_vre_only_capacity", ["results/04_vre_only_design.xlsx"]),   # diagnostic
    ("figS05_spread_vs_profit", ["results/01_standalone_psh.xlsx"]),   # diagnostic
    ("figS06_grid_use_charge", ["results/sensitivity_grid_use_charge.xlsx"]),   # Fig. S4
    ("figS07_design_window", ["results/sensitivity_design_window.xlsx"]),   # Fig. S5
    ("figS08_connection_duration", ["results/06_connection_utilisation.xlsx",
                                    "results/06_connection_utilisation/hourly/AT.parquet"]),   # Fig. S6
    ("tableE1_operation", ["results/05_mechanism.xlsx"]),
    ("figS_bcr_exceptions", ["results/diagnostics_bcr_exceptions.xlsx"]),
    ("fig_rolling_horizon", ["results/rolling_horizon.xlsx"]),
]


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # logs may be redirected to a file
    wanted = sys.argv[1:]
    unknown = [w for w in wanted if w not in {name.split("_")[0] for name, _ in SCRIPTS} | {n for n, _ in SCRIPTS}]
    if unknown:
        sys.exit(f"Unknown script(s): {unknown}")
    failed, skipped = [], []
    for name, inputs in SCRIPTS:
        if wanted and name not in wanted and name.split("_")[0] not in wanted:
            continue
        missing = [p for p in inputs if not (ROOT / p).exists()]
        if missing:
            skipped.append(name)
            print(f"SKIP {name}: missing {', '.join(missing)}", flush=True)
            continue
        t0 = time.perf_counter()
        try:
            importlib.import_module(f"plotting.{name}").main()
            print(f"OK   {name} ({time.perf_counter() - t0:.0f} s)", flush=True)
        except Exception:
            failed.append(name)
            print(f"FAIL {name}\n{traceback.format_exc()}", flush=True)
    print(f"\n{len(failed)} failed, {len(skipped)} skipped; output in {config.FIGURES_DIR}")
    if failed:
        print("failed:", ", ".join(failed))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
