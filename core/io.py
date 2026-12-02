"""Result files: per-market parquet parts (for resuming), combined xlsx summaries, hourly parquet."""
from pathlib import Path

import pandas as pd

from core import config


def step_dir(step):
    return config.RESULTS_DIR / step


def _part(step, table, market):
    return step_dir(step) / "parts" / table / f"{market}.parquet"


def is_done(step, table, market):
    return _part(step, table, market).exists()


def save_part(step, market, tables):
    """Write {table: DataFrame} for one market; the last table written marks the market as done."""
    for table, df in tables.items():
        path = _part(step, table, market)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")       # write then rename: an interrupted write never counts as done
        df.to_parquet(tmp, index=False)
        tmp.replace(path)


def collect(step, table, markets=config.MARKETS):
    """Concatenate the saved parts of one table in market order."""
    parts = [pd.read_parquet(_part(step, table, m)) for m in markets if is_done(step, table, m)]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def update_parts(step, table, fn, markets=config.MARKETS):
    """Apply fn(DataFrame) -> DataFrame to the saved parts of one table (post-processing, no re-solve)."""
    for m in markets:
        if is_done(step, table, m):
            save_part(step, m, {table: fn(pd.read_parquet(_part(step, table, m)))})
    return collect(step, table, markets)


def write_xlsx(path, sheets):
    """Write {sheet: DataFrame} to one workbook (one row per record, no transposition)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)


def hourly_path(step, market):
    return step_dir(step) / "hourly" / f"{market}.parquet"


def save_hourly(step, market, df):
    path = hourly_path(step, market)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)


def read_hourly(step, market):
    return pd.read_parquet(hourly_path(step, market))
