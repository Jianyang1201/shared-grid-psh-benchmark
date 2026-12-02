"""Read data.xlsx once into arrays of shape (n_years, 8760) per market."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from core import config


@dataclass(frozen=True)
class MarketData:
    market: str
    years: tuple
    wind: np.ndarray    # capacity factor, (n_years, 8760)
    pv: np.ndarray      # capacity factor, (n_years, 8760)
    price: np.ndarray   # EUR/MWh, (n_years, 8760)

    def select_years(self, years):
        idx = [self.years.index(y) for y in years]
        return MarketData(self.market, tuple(years), self.wind[idx], self.pv[idx], self.price[idx])


def _read_workbook(path, years):
    """Return {kind: array (n_markets, n_years, 8760)} in config.MARKETS order."""
    out = {k: np.empty((len(config.MARKETS), len(years), config.HOURS_PER_YEAR)) for k in ("wind", "pv", "price")}
    prefixes = {"Wind_": "wind", "PV_": "pv", "Price_": "price"}
    with pd.ExcelFile(path) as book:
        for j, year in enumerate(years):
            sheet = pd.read_excel(book, sheet_name=str(year), header=0, index_col=0)
            if sheet.shape[1] != config.HOURS_PER_YEAR:
                raise ValueError(f"Sheet {year}: {sheet.shape[1]} hourly columns, expected {config.HOURS_PER_YEAR}")
            labels = sheet.index.astype(str).str.strip()
            for prefix, kind in prefixes.items():
                rows = sheet[labels.str.startswith(prefix)]
                rows.index = rows.index.str.strip().str[len(prefix):]
                rows = rows.reindex(list(config.MARKETS)).to_numpy(dtype=float)
                if not np.isfinite(rows).all():
                    raise ValueError(f"Sheet {year}: missing or non-numeric {kind} values")
                out[kind][:, j, :] = rows
    for kind in ("wind", "pv"):
        if ((out[kind] < 0) | (out[kind] > 1)).any():
            raise ValueError(f"{kind} capacity factors outside [0, 1]")
    return out


def load(years=config.YEARS, path=config.DATA_FILE):
    """Load all markets; an .npz cache next to the data is refreshed when the workbook changes."""
    years = tuple(years)
    stat = path.stat()
    cache = config.CACHE_DIR / f"data_{'_'.join(map(str, years))}_{stat.st_size}_{int(stat.st_mtime)}.npz"
    if cache.exists():
        arrays = dict(np.load(cache))
    else:
        arrays = _read_workbook(path, years)
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.savez(cache, **arrays)
    return {m: MarketData(m, years, arrays["wind"][i], arrays["pv"][i], arrays["price"][i])
            for i, m in enumerate(config.MARKETS)}
