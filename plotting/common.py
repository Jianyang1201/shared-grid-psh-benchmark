"""Shared helpers for the plotting scripts: paths, rcParams reset, result readers and export.

Plotting scripts only read files in results/ and data/; they never run an optimisation.
Every figure is exported as PDF + PNG (650 dpi); raster layers inside PDFs also use 650 dpi.
Manuscript figures (Fig. 4-10, MANUSCRIPT_FIGURES) are written a second time to figures/manuscript_R1/ with the
PNG at 600 dpi; the copies in figures/ stay at 650 dpi.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import matplotlib   # noqa: E402

matplotlib.use("Agg")
import matplotlib as mpl   # noqa: E402
import matplotlib.pyplot as plt   # noqa: E402
import pandas as pd   # noqa: E402

from core import config, io   # noqa: E402
from plotting import style   # noqa: E402

# Paths are defined once in core/config.py.
RESULTS_DIR, FIGURES_DIR, EXTERNAL_DIR, SHP_FILE = config.RESULTS_DIR, config.FIGURES_DIR, config.EXTERNAL_DIR, config.SHP_FILE
DPI = 650
# Manuscript (revision R1) figure files, Fig. 4-10 in the order of Chapter 3; also exported to MANUSCRIPT_DIR.
MANUSCRIPT_DIR = FIGURES_DIR / "manuscript_R1"
MANUSCRIPT_DPI = 600
MANUSCRIPT_FIGURES = ("fig04_standalone_psh", "fig05_capacity_response", "fig06_design_map",
                      "fig07_connection_use_comparison", "fig08_operation", "fig09_capture_prices",
                      "fig10_storage_duration")


def apply_rc(rc=None):
    """Reset matplotlib, then apply the common base and one figure's verbatim rcParams."""
    mpl.rcdefaults()
    mpl.rcParams.update(style.BASE_RC)
    if rc:
        mpl.rcParams.update(rc)


def save(fig, name, out_dir=None, **kwargs):
    """Write <name>.pdf and <name>.png (650 dpi); kwargs are the figure's own savefig options.

    A manuscript figure written to the default folder is also written to MANUSCRIPT_DIR (PNG at 600 dpi).
    """
    default = out_dir is None
    out_dir = Path(out_dir or FIGURES_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / f"{name}.pdf", out_dir / f"{name}.png"]
    for path in paths:
        fig.savefig(path, dpi=DPI, **kwargs)
    if default and name in MANUSCRIPT_FIGURES:
        MANUSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
        for suffix in (".pdf", ".png"):
            path = MANUSCRIPT_DIR / f"{name}{suffix}"
            fig.savefig(path, dpi=MANUSCRIPT_DPI if suffix == ".png" else DPI, **kwargs)
            paths.append(path)
    plt.close(fig)
    return paths


def read_result(step, sheet):
    return pd.read_excel(RESULTS_DIR / f"{step}.xlsx", sheet_name=sheet)


def read_hourly(market, step="03_hybrid_design"):
    return io.read_hourly(step, market)

