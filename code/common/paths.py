"""Repository paths only; importing this module performs no data/model I/O."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CODE_DIR = PROJECT_ROOT / "code"
DATA_DIR = PROJECT_ROOT / "data"
MODEL_INPUT_FILE = DATA_DIR / "data.xlsx"

# Produced by Joint6Y_ContCap and reused by the reference/sensitivity programs.
JOINT6Y_SUMMARY = (
    CODE_DIR / "Joint6Y_ContCap" / "result_joint6y_contcap_summary.xlsx"
)
