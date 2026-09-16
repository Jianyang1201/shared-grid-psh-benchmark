#!/usr/bin/env python
"""Calculate wind/PV-only hourly results and compare with the saved hybrid summary.

Inputs: paper3/data/data.xlsx and Joint6Y_ContCap/result_joint6y_contcap_summary.xlsx.
Capacities are fixed. Reference export is min(available, 1 MW) at price >= 0,
and zero at negative prices. No optimization or manuscript input is involved.
Each market's six-year energy ratio is compared with the saved hybrid ratio.

Run: python calculate_curtailment_comparison.py
Tests: python -B -m unittest -v test_curtailment_comparison
Dependencies: numpy, pandas, openpyxl, xlsxwriter, lxml.
Outputs are verified and published together. A failed run preserves prior results.
"""
from __future__ import annotations

import hashlib
import os
import posixpath
import shutil
import subprocess
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
from lxml import etree
from openpyxl import load_workbook
import xlsxwriter


# Locate shared paths from this script, independent of the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "code"))
from common.paths import PROJECT_ROOT, MODEL_INPUT_FILE, JOINT6Y_SUMMARY

sys.dont_write_bytecode = True
OUT = Path(__file__).resolve().parent
PAPER3 = PROJECT_ROOT
DATA_FILE = MODEL_INPUT_FILE
CAPACITY_FILE = JOINT6Y_SUMMARY
EXPECTED_YEARS = list(range(2019, 2025))
COUNTRIES = "AT BE BG CH CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV NL NO PL PT RO SE SI SK UK".split()
TOLERANCE_PP = 1e-6
GRID_MW = 1.0
HOURLY_FILE = "wind_pv_only_hourly_results.xlsx"
COMPARISON_FILE = "curtailment_comparison.xlsx"
SUMMARY_FILE = "curtailment_comparison_summary.txt"
OUTPUT_NAMES = (HOURLY_FILE, COMPARISON_FILE, SUMMARY_FILE)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_close(actual, expected, context, atol=1e-7, rtol=1e-10):
    require(np.allclose(actual, expected, atol=atol, rtol=rtol),
            f"{context}: actual={actual}, expected={expected}")


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_capacities(path, countries):
    wb = load_workbook(path, read_only=True, data_only=True)
    result = {}
    try:
        require(set(wb.sheetnames) == set(countries),
                f"Capacity workbook market mismatch: sheets={wb.sheetnames}, expected={countries}")
        for country in countries:
            rows = list(wb[country].values)
            require(rows[0][:2] == ("Metric", country), f"{country}: unexpected capacity sheet header")
            metrics = {}
            for row in rows[1:]:
                if row[0] is None:
                    continue
                require(row[0] not in metrics, f"{country}: duplicate metric {row[0]}")
                metrics[row[0]] = row[1]
            require(metrics["Target years"] == "2019-2024" and metrics["Number of years"] == 6,
                    f"{country}: capacity design is not the joint 2019-2024 case")
            wind, pv = float(metrics["Wind capacity (MW)"]), float(metrics["PV capacity (MW)"])
            require(np.isfinite([wind, pv]).all() and min(wind, pv) >= 0,
                    f"{country}: invalid capacities {wind}, {pv}")
            require(metrics.get("Status") in ("Optimal", "Time limit (feasible)"),
                    f"{country}: invalid capacity solution status {metrics.get('Status')}")
            result[country] = {"wind": wind, "pv": pv, "metrics": metrics}
    finally:
        wb.close()
    return result


def check_coverage(frame, countries, country_col="Country", year_col="Year"):
    require(not frame.duplicated([country_col, year_col]).any(), "Duplicate country-year records")
    expected = {(c, y) for c in countries for y in EXPECTED_YEARS}
    actual = set(zip(frame[country_col], frame[year_col]))
    require(actual == expected,
            f"Country-year coverage mismatch; missing={sorted(expected-actual)}, extra={sorted(actual-expected)}")
    require(len(frame) == 168 and len(set(frame[country_col])) == 28,
            f"Expected 28 markets / 168 cases; found {len(set(frame[country_col]))} / {len(frame)}")


def reference_dispatch(wind_cf, pv_cf, price, wind_mw, pv_mw):
    arrays = [np.asarray(x, dtype=float) for x in (wind_cf, pv_cf, price)]
    wind_cf, pv_cf, price = arrays
    require(all(x.ndim == 1 for x in arrays) and len(price) > 0 and
            len(wind_cf) == len(pv_cf) == len(price), "Invalid or inconsistent hourly array lengths")
    require(all(np.isfinite(x).all() for x in arrays), "Missing/non-finite hourly input")
    require(np.isfinite([wind_mw, pv_mw]).all() and min(wind_mw, pv_mw) >= 0,
            "Capacities must be finite and nonnegative")
    require((wind_cf >= 0).all() and (wind_cf <= 1).all() and
            (pv_cf >= 0).all() and (pv_cf <= 1).all(), "Wind/PV CF outside [0,1]")
    available_wind = wind_mw * wind_cf
    available_pv = pv_mw * pv_cf
    available = available_wind + available_pv
    export = np.where(price >= 0, np.minimum(available, GRID_MW), 0.0)
    curtailed = available - export
    require((export >= 0).all() and (export <= GRID_MW).all(), "Reference export outside [0,1] MW")
    require((export[price < 0] == 0).all(), "Negative-price reference export is not zero")
    require((curtailed >= 0).all(), "Reference curtailment is negative")
    check_close(available, export + curtailed, "Reference hourly energy balance")
    return available_wind, available_pv, available, export, curtailed


def timestamps_from_headers(year, headers):
    """Parse real source column labels; never synthesize a date_range."""
    require(year in EXPECTED_YEARS, f"Unexpected timestamp year: {year}")
    labels = [str(label).strip() for label in headers]
    try:
        timestamps = pd.DatetimeIndex(pd.to_datetime(
            [f"{year}-{label}" for label in labels], format="%Y-%m-%d %H:%M", errors="raise"))
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{year}: invalid source timestamp headers: {exc}") from exc
    require(len(timestamps) > 0 and not timestamps.has_duplicates,
            f"{year}: Duplicate or empty source timestamps")
    require((timestamps.year == year).all(), f"{year}: source timestamp year mismatch")
    require(timestamps.is_monotonic_increasing, f"{year}: source timestamps are not increasing")
    return timestamps


def excel_formats(workbook):
    return {
        "header": workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#294454", "text_wrap": True, "valign": "vcenter", "align": "center"}),
        "number": workbook.add_format({"num_format": "0.000000", "font_name": "Arial", "font_size": 10}),
        "rate": workbook.add_format({"num_format": "0.00", "bg_color": "#EEF4F7", "font_name": "Arial", "font_size": 10}),
        "capacity": workbook.add_format({"num_format": "0.000000000000000", "font_name": "Arial", "font_size": 10}),
        "date": workbook.add_format({"num_format": "yyyy-mm-dd hh:mm", "font_name": "Arial", "font_size": 10}),
        "text": workbook.add_format({"font_name": "Arial", "font_size": 10}),
        "wrap": workbook.add_format({"text_wrap": True, "valign": "vcenter", "font_name": "Arial", "font_size": 10}),
        "integer": workbook.add_format({"num_format": "0", "font_name": "Arial", "font_size": 10}),
    }


def table_sheet(workbook, name, headers, formats, widths=None):
    sheet = workbook.add_worksheet(name)
    sheet.hide_gridlines(2)
    sheet.freeze_panes(1, 2)
    sheet.set_default_row(20)
    sheet.set_row(0, 54)
    sheet.write_row(0, 0, headers, formats["header"])
    for index in range(len(headers)):
        sheet.set_column(index, index, (widths or {}).get(index, 19), formats["number"])
    return sheet


class XlsxStreamReader:
    """Context-managed, bounded-memory worksheet XML reader.

    The returned DataFrame contains data in source order. Downstream callers
    must align observations using the source's explicit identifying columns.
    """

    _NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    _REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

    def __init__(self, path):
        self.path = Path(path)
        self._archive = ZipFile(self.path, "r")
        try:
            self._members = self._worksheet_members()
            self.sheet_names = list(self._members)
            self._strings = self._read_shared_strings()
        except Exception:
            self._archive.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()

    def close(self):
        self._archive.close()

    @staticmethod
    def _clear(element):
        element.clear()
        while element.getprevious() is not None:
            del element.getparent()[0]

    def _worksheet_members(self):
        relationships = etree.fromstring(
            self._archive.read("xl/_rels/workbook.xml.rels")
        )
        targets = {
            relation.get("Id"): relation.get("Target")
            for relation in relationships
            if relation.get("TargetMode") != "External"
        }
        workbook = etree.fromstring(self._archive.read("xl/workbook.xml"))
        sheets = workbook.find(self._NS + "sheets")
        if sheets is None:
            raise ValueError(f"{self.path}: workbook has no worksheets")
        result = {}
        for sheet in sheets:
            name = sheet.get("name")
            target = targets.get(sheet.get(self._REL + "id"))
            if not name or name in result or target is None:
                raise ValueError(f"{self.path}: invalid/duplicate worksheet {name!r}")
            member = (
                target.lstrip("/")
                if target.startswith("/")
                else posixpath.normpath(posixpath.join("xl", target))
            )
            if member not in self._archive.namelist():
                raise ValueError(f"{self.path}: missing worksheet member {member!r}")
            result[name] = member
        return result

    def _read_shared_strings(self):
        if "xl/sharedStrings.xml" not in self._archive.namelist():
            return []
        strings = []
        with self._archive.open("xl/sharedStrings.xml") as source:
            for _, item in etree.iterparse(
                source, events=("end",), tag=self._NS + "si"
            ):
                strings.append(self._string_text(item))
                self._clear(item)
        return strings

    def _string_text(self, element):
        # Rich text runs are valid strings; phonetic hints are not cell text.
        return "".join(
            text.text or ""
            for text in element.iter(self._NS + "t")
            if text.getparent().tag != self._NS + "rPh"
        )

    def _value(self, cell):
        kind = cell.get("t")
        if kind == "inlineStr":
            node = cell.find(self._NS + "is")
            return None if node is None else self._string_text(node)
        node = cell.find(self._NS + "v")
        if node is None or node.text is None:
            return None
        value = node.text
        if kind == "s":
            return self._strings[int(value)]
        if kind in ("str", "d"):
            return value
        if kind == "b":
            if value not in ("0", "1"):
                raise ValueError(f"{self.path}: invalid boolean at {cell.get('r')}")
            return value == "1"
        if kind == "e":
            raise ValueError(f"{self.path}: Excel error at {cell.get('r')}: {value}")
        if kind not in (None, "n"):
            raise ValueError(f"{self.path}: unsupported cell type {kind!r}")
        return float(value)

    def read_sheet(self, sheet_name, columns=None):
        if sheet_name not in self._members:
            raise ValueError(f"{self.path}: worksheet {sheet_name!r} is missing")
        if columns is not None:
            columns = list(columns)
            if len(columns) != len(set(columns)):
                raise ValueError(f"{sheet_name}: requested columns are duplicated")
            if not columns:
                raise ValueError(f"{sheet_name}: requested columns cannot be empty")

        header_found = False
        selected = {}
        values_by_column = {}
        with self._archive.open(self._members[sheet_name]) as source:
            for _, row in etree.iterparse(
                source, events=("end",), tag=self._NS + "row"
            ):
                if not header_found:
                    headers = {}
                    for cell in row:
                        value = self._value(cell)
                        if value is not None:
                            letter = cell.get("r", "").rstrip("0123456789")
                            headers[letter] = value
                    if not headers:
                        self._clear(row)
                        continue
                    labels = list(headers.values())
                    if not all(isinstance(value, str) and value for value in labels):
                        raise ValueError(f"{sheet_name}: blank/non-text column header")
                    if len(labels) != len(set(labels)):
                        raise ValueError(f"{sheet_name}: duplicate column headers")
                    if columns is None:
                        columns = labels
                    missing = set(columns) - set(labels)
                    if missing:
                        raise ValueError(
                            f"{sheet_name}: requested columns are missing: {sorted(missing)}"
                        )
                    requested = set(columns)
                    selected = {
                        letter: label for letter, label in headers.items()
                        if label in requested
                    }
                    values_by_column = {label: [] for label in columns}
                    header_found = True
                else:
                    values = {}
                    has_content = False
                    for cell in row:
                        if not has_content and (
                            cell.find(self._NS + "v") is not None
                            or cell.find(self._NS + "is") is not None
                        ):
                            has_content = True
                        letter = cell.get("r", "").rstrip("0123456789")
                        label = selected.get(letter)
                        if label is not None:
                            values[label] = self._value(cell)
                    if has_content:
                        for label, column_values in values_by_column.items():
                            column_values.append(values.get(label))
                self._clear(row)

        if not header_found:
            raise ValueError(f"{sheet_name}: worksheet has no header")
        return pd.DataFrame(values_by_column, columns=columns)

def aggregate_comparison(yearly, countries, capacities, tolerance=TOLERANCE_PP):
    """Pool six years of energy, matching the ratio in the hybrid summary."""
    require(np.isfinite(tolerance) and tolerance >= 0, "Invalid classification tolerance")
    check_coverage(yearly, countries)
    fields = ["available_mwh", "exported_mwh", "curtailed_mwh", "hours"]
    require(np.isfinite(yearly[fields]).all().all(), "Non-finite annual energy/hours")
    require(yearly[fields].ge(0).all().all() and yearly.available_mwh.gt(0).all(),
            "Annual energies must be nonnegative with positive available energy")
    check_close(yearly.available_mwh, yearly.exported_mwh + yearly.curtailed_mwh,
                "Annual reference energy balance")
    totals = yearly.groupby("Country", sort=False)[fields].sum().reindex(countries)
    records = []
    for country, row in totals.iterrows():
        cap = capacities[country]
        m = cap["metrics"]
        source_available = float(m["Average annual available VRE energy (MWh/yr)"])
        source_curtailed = float(m["Average annual hybrid VRE curtailment energy (MWh/yr)"])
        source_rate = float(m["Hybrid VRE curtailment rate"])
        require(np.isfinite([source_available, source_curtailed, source_rate]).all() and
                source_available > 0 and 0 <= source_curtailed <= source_available and
                0 <= source_rate <= 1, f"{country}: invalid hybrid summary energy/rate")
        check_close(row.available_mwh / len(EXPECTED_YEARS), source_available,
                    country + " reconstructed available energy versus summary")
        check_close(source_curtailed / source_available, source_rate,
                    country + " summary hybrid energy/rate", atol=1e-10)
        require(row.hours == m["Total hours"], country + ": total hours differ from summary")
        annual = yearly.loc[yearly.Country.eq(country)]
        require(annual.wind_capacity_mw.eq(cap["wind"]).all() and
                annual.pv_capacity_mw.eq(cap["pv"]).all(), country + ": capacity mismatch")
        ref_rate = 100 * row.curtailed_mwh / row.available_mwh
        hybrid_rate = 100 * source_rate
        delta = ref_rate - hybrid_rate
        records.append({"Country": country, "wind_capacity_mw": cap["wind"], "pv_capacity_mw": cap["pv"],
                        **row.to_dict(), "cr_ref_pct": ref_rate, "cr_hybrid_pct": hybrid_rate,
                        "hybrid_average_available_mwh": source_available,
                        "hybrid_average_curtailed_mwh": source_curtailed,
                        "hybrid_rate_fraction": source_rate, "reduction_pp": delta,
                        "status": "Lower" if delta > tolerance else "Higher" if delta < -tolerance else "Unchanged"})
    markets = pd.DataFrame(records)
    delta = markets.set_index("Country").reduction_pp
    summary = {"market_count": len(markets), "case_count": len(yearly), "tolerance_pp": tolerance,
               "hour_count": int(yearly.hours.sum()),
               "lower_count": int((delta > tolerance).sum()),
               "unchanged_count": int((delta.abs() <= tolerance).sum()),
               "higher_count": int((delta < -tolerance).sum()),
               "mean_ref_pct": float(markets.cr_ref_pct.mean()),
               "mean_hybrid_pct": float(markets.cr_hybrid_pct.mean()),
               "mean_reduction_pp": float(delta.mean()), "median_reduction_pp": float(delta.median()),
               "min_reduction_pp": float(delta.min()), "max_reduction_pp": float(delta.max()),
               "min_countries": ", ".join(delta.index[delta == delta.min()]),
               "max_countries": ", ".join(delta.index[delta == delta.max()])}
    return markets, summary


def read_profiles(path, countries):
    """Read series by their explicit country keys and original time headers."""
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        require(set(map(str, EXPECTED_YEARS)).issubset(wb.sheetnames), "Missing input year sheets")
        expected_keys = {f"{kind}_{c}" for kind in ("Wind", "PV", "Price") for c in countries}
        for year in EXPECTED_YEARS:
            rows = wb[str(year)].iter_rows(values_only=True)
            header = next(rows)
            require(header[0] == "series_id", f"{year}: unexpected input header")
            timestamps = timestamps_from_headers(year, header[1:])
            require(len(timestamps) == 8760, f"{year}: expected 8760 modeled hours")
            series = {}
            for row in rows:
                if row[0] is None:
                    require(all(x is None for x in row), f"{year}: values without series key")
                    continue
                key = str(row[0])
                require(key not in series, f"{year}: duplicate series {key}")
                values = np.asarray(row[1:], dtype=float)
                require(len(values) == len(timestamps) and np.isfinite(values).all(),
                        f"{year}/{key}: missing or invalid values")
                series[key] = values
            require(set(series) == expected_keys, f"{year}: missing or unexpected Wind/PV/Price country keys")
            yield year, timestamps, series
    finally:
        wb.close()


HOURLY_HEADERS = [
    "Country", "Year", "Timestamp", "Day-ahead price (EUR/MWh)",
    "Optimized wind capacity (MW)", "Optimized PV capacity (MW)", "Wind CF", "PV CF",
    "Available wind power (MW)", "Available PV power (MW)", "Total available VRE (MW)",
    "Grid export limit (MW)", "Export power (MW)", "Curtailment power (MW)",
    "Negative-price flag", "Zero-price flag",
]


def write_hourly_sheet(workbook, formats, country, year, timestamps, cap, wind, pv, price, powers):
    sheet = table_sheet(workbook, f"{country}_{year}", HOURLY_HEADERS, formats,
                        {0: 11, 1: 8, 2: 22, 4: 22, 5: 22})
    sheet.set_column(0, 0, 11, formats["text"])
    sheet.set_column(1, 1, 8, formats["integer"])
    sheet.set_column(2, 2, 22, formats["date"])
    sheet.set_column(4, 5, 22, formats["capacity"])
    sheet.set_column(14, 15, 16, formats["integer"])
    for i, values in enumerate(zip(timestamps.to_pydatetime(), price, wind, pv, *powers), 1):
        timestamp, p, w, v, aw, ap, available, export, curtailed = values
        sheet.write_row(i, 0, [country, year, timestamp, p, cap["wind"], cap["pv"], w, v,
                               aw, ap, available, GRID_MW, export, curtailed, bool(p < 0), bool(p == 0)])
    sheet.autofilter(0, 0, len(timestamps), len(HOURLY_HEADERS)-1)


def write_comparison(path, yearly, markets, summary, source_hashes, stage):
    with xlsxwriter.Workbook(path, {"tmpdir": str(stage), "strings_to_urls": False}) as wb:
        f = excel_formats(wb)
        report = table_sheet(wb, "summary", ["Metric", "Value / explanation"], f, {0: 58, 1: 110})
        report.freeze_panes(1, 0)
        headers = ["Country", "Wind capacity (MW)", "PV capacity (MW)",
                   "Reference available VRE, 6 years (MWh)", "Reference exported VRE, 6 years (MWh)",
                   "Reference curtailed VRE, 6 years (MWh)", "Reference curtailment rate (%)",
                   "Summary hybrid average annual available VRE (MWh/yr)",
                   "Summary hybrid average annual curtailed VRE (MWh/yr)",
                   "Summary hybrid curtailment rate (fraction)", "Hybrid curtailment rate (%)",
                   "Curtailment reduction (percentage points)", "Hybrid curtailment status"]
        market = table_sheet(wb, "market_comparison", headers, f, {0: 12, 12: 21})
        market.set_column(1, 2, 23, f["capacity"])
        market.set_row(0, 76)
        annual_headers = ["Country", "Year", "Wind capacity (MW)", "PV capacity (MW)", "Modeled hours",
                          "Available VRE (MWh)", "Exported VRE (MWh)", "Curtailed VRE (MWh)",
                          "Reference curtailment rate (%)", "Negative-price hours", "Zero-price hours",
                          "Zero-price export (MWh)", "Maximum hourly balance error (MW)"]
        annual = table_sheet(wb, "yearly_results", annual_headers, f, {0: 12, 1: 9})
        annual.set_column(2, 3, 23, f["capacity"])
        annual.set_column(1, 1, 9, f["integer"])
        for i, row in enumerate(yearly.to_dict("records"), 1):
            r = i + 1
            annual.write_row(i, 0, [row[k] for k in ["Country", "Year", "wind_capacity_mw", "pv_capacity_mw",
                                                     "hours", "available_mwh", "exported_mwh", "curtailed_mwh"]])
            annual.write_formula(i, 8, f"=H{r}/F{r}*100", f["rate"], row["cr_ref_pct"])
            annual.write_row(i, 9, [row[k] for k in ["negative_hours", "zero_hours", "zero_export_mwh", "balance_error_mw"]])
        annual.autofilter(0, 0, len(yearly), len(annual_headers)-1)
        last = len(yearly) + 1
        for i, row in enumerate(markets.to_dict("records"), 1):
            r = i + 1
            market.write_row(i, 0, [row["Country"], row["wind_capacity_mw"], row["pv_capacity_mw"]])
            for column, source_column, key in [(3, "F", "available_mwh"), (4, "G", "exported_mwh"), (5, "H", "curtailed_mwh")]:
                market.write_formula(i, column,
                    f'=SUMIFS(yearly_results!${source_column}$2:${source_column}${last},yearly_results!$A$2:$A${last},A{r})',
                    f["number"], row[key])
            market.write_formula(i, 6, f"=F{r}/D{r}*100", f["rate"], row["cr_ref_pct"])
            market.write_row(i, 7, [row["hybrid_average_available_mwh"], row["hybrid_average_curtailed_mwh"], row["hybrid_rate_fraction"]])
            market.write_formula(i, 10, f"=J{r}*100", f["rate"], row["cr_hybrid_pct"])
            market.write_formula(i, 11, f"=G{r}-K{r}", f["rate"], row["reduction_pp"])
            market.write_formula(i, 12, f'=IF(L{r}>summary!$B$5,"Lower",IF(L{r}<-summary!$B$5,"Higher","Unchanged"))', f["text"], row["status"])
        market.autofilter(0, 0, len(markets), len(headers)-1)
        market.conditional_format(1, 11, len(markets), 11, {"type": "3_color_scale"})
        metrics = [
            ("Number of countries", "market_count", "=COUNTA(market_comparison!A2:A29)"),
            ("Country-year cases", "case_count", "=COUNTA(yearly_results!A2:A169)"),
            ("Modeled hourly records", "hour_count", "=SUM(yearly_results!E2:E169)"),
            ("Classification tolerance (percentage points)", "tolerance_pp", None),
            ("Countries with lower hybrid curtailment", "lower_count", '=COUNTIFS(market_comparison!M2:M29,"Lower")'),
            ("Countries unchanged within tolerance", "unchanged_count", '=COUNTIFS(market_comparison!M2:M29,"Unchanged")'),
            ("Countries with higher hybrid curtailment", "higher_count", '=COUNTIFS(market_comparison!M2:M29,"Higher")'),
            ("Country mean reference curtailment rate (%)", "mean_ref_pct", "=AVERAGE(market_comparison!G2:G29)"),
            ("Country mean hybrid curtailment rate (%)", "mean_hybrid_pct", "=AVERAGE(market_comparison!K2:K29)"),
            ("Mean reduction across ALL countries (percentage points)", "mean_reduction_pp", "=AVERAGE(market_comparison!L2:L29)"),
            ("Median reduction (percentage points)", "median_reduction_pp", "=MEDIAN(market_comparison!L2:L29)"),
            ("Minimum reduction (percentage points)", "min_reduction_pp", "=MIN(market_comparison!L2:L29)"),
            ("Minimum reduction country / countries", "min_countries", None),
            ("Maximum reduction (percentage points)", "max_reduction_pp", "=MAX(market_comparison!L2:L29)"),
            ("Maximum reduction country / countries", "max_countries", None),
        ]
        for i, (label, key, formula) in enumerate(metrics, 1):
            report.write(i, 0, label, f["wrap"])
            if formula:
                report.write_formula(i, 1, formula, f["number"], summary[key])
            else:
                report.write(i, 1, summary[key], f["text"] if isinstance(summary[key], str) else f["number"])
        notes = [
            ("Rate basis", "For each country: 100 * six-year curtailed VRE / six-year available VRE. This matches the ratio in the saved hybrid summary. Country reductions are averaged with equal weight across all 28 countries."),
            ("Reference calculation", "Available wind = optimized wind MW * Wind CF; available PV = optimized PV MW * PV CF. Price >= 0: export = min(total available, 1 MW). Price < 0: export = 0. Curtailment = total available - export."),
            ("Time basis", "2019-2024; original year + month/day/hour headers. Each year has 8760 modeled one-hour observations; February 29 is omitted in the source. Energy sums use 1 hour per observation."),
            ("Historical input", str(DATA_FILE)), ("Optimized capacity and hybrid input", str(CAPACITY_FILE)),
            ("Hybrid fields", "Wind capacity (MW); PV capacity (MW); Hybrid VRE curtailment rate (fraction); Average annual available VRE energy (MWh/yr); Average annual hybrid VRE curtailment energy (MWh/yr)."),
            ("Annual results", "yearly_results contains freshly calculated reference results only. The hybrid source provides a six-year rate, so the hybrid comparison is in market_comparison."),
            ("Reproduction", "python calculate_curtailment_comparison.py; dependencies: numpy, pandas, openpyxl, xlsxwriter, lxml. All three result files are regenerated together."),
            ("Calculated at UTC", datetime.now(timezone.utc).isoformat()),
            *[("SHA-256 " + Path(path).name, digest) for path, digest in source_hashes.items()],
        ]
        for i, (label, value) in enumerate(notes, len(metrics)+2):
            report.write(i, 0, label, f["wrap"])
            report.write(i, 1, value, f["wrap"])
            report.set_row(i, max(32, 16 * (1 + len(value)//105)))


def statistics_text(summary, yearly):
    return "\n".join([
        "Wind-PV-only 与现有 optimized wind-PV-PSH 弃电率对比", "",
        f"统计范围：2019–2024 年，{summary['market_count']} 个国家，{summary['case_count']} 个国家年度，{summary['hour_count']:,} 条逐小时记录。",
        f"Hybrid 弃电率下降的国家：{summary['lower_count']} 个。",
        f"弃电率不变的国家：{summary['unchanged_count']} 个。",
        f"弃电率增加的国家：{summary['higher_count']} 个。",
        f"全部国家平均下降：{summary['mean_reduction_pp']:.2f} 个百分点（未四舍五入值：{summary['mean_reduction_pp']:.12f}）。",
        f"Reference 国家平均弃电率：{summary['mean_ref_pct']:.8f}%。",
        f"Hybrid 国家平均弃电率：{summary['mean_hybrid_pct']:.8f}%。",
        f"下降中位数：{summary['median_reduction_pp']:.8f} 个百分点。",
        f"最小下降：{summary['min_countries']}，{summary['min_reduction_pp']:.8f} 个百分点。",
        f"最大下降：{summary['max_countries']}，{summary['max_reduction_pp']:.8f} 个百分点。", "",
        "计算口径：各国先计算六年总弃电量 / 六年总可用风光电量 × 100%，与 summary 中的 Hybrid VRE curtailment rate × 100 比较。",
        "下降值 = reference 弃电率 - hybrid 弃电率，单位为百分点。平均下降为全部 28 个国家差值的等权平均。",
        f"分类容差：{TOLERANCE_PP:g} 个百分点。",
        "装机固定为 summary 中各国最优风光装机；风光出力和电价来自 data.xlsx。零电价正常上网；负电价不上网；上网限制为 1 MW。",
        f"负电价小时共 {int(yearly.negative_hours.sum()):,} 条，全部上网为零；零电价小时共 {int(yearly.zero_hours.sum()):,} 条，全部按 min(可用出力, 1 MW) 上网。",
        "逐小时过程：wind_pv_only_hourly_results.xlsx。年度汇总、比较公式和输入字段：curtailment_comparison.xlsx。",
        "输入仅为 data.xlsx 和 result_joint6y_contcap_summary.xlsx。", "",
    ])


def reset_inherited_access(path):
    """Discard creator-only temporary ACLs; inherit the containing directory."""
    if os.name == "nt":
        result = subprocess.run(["icacls.exe", str(path), "/reset"], capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            raise PermissionError(f"Cannot restore inherited access for {path}: {result.stderr!r}")


def preflight_outputs(out_dir, names):
    """Detect unwritable/Excel-locked existing files before a long calculation."""
    for name in names:
        require(Path(name).name == name, "Output names must be plain filenames")
        path = Path(out_dir) / name
        if path.exists():
            with path.open("r+b"):
                pass
            if os.name == "nt":
                import ctypes
                from ctypes import wintypes
                kernel = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                              wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
                kernel.CreateFileW.restype = wintypes.HANDLE
                kernel.CloseHandle.argtypes = [wintypes.HANDLE]
                handle = kernel.CreateFileW(str(path), 0xC0010000, 7, None, 3, 0, None)
                if handle == wintypes.HANDLE(-1).value:
                    raise PermissionError(f"Cannot replace {path}; close this result in Excel/WPS and check file permissions (WinError {ctypes.get_last_error()}).")
                kernel.CloseHandle(handle)


class PublishRecoveryError(RuntimeError):
    """Backups must be retained if rollback itself cannot complete."""


def publish_outputs(staged_dir, out_dir, names):
    """Replace the result set with rollback; never write an error into a result."""
    staged_dir, out_dir = Path(staged_dir), Path(out_dir)
    preflight_outputs(out_dir, names)
    backup = staged_dir / "previous"
    backup.mkdir(mode=0o777)
    existing = {name for name in names if (out_dir / name).exists()}
    for name in existing:
        shutil.copyfile(out_dir / name, backup / name)
    published = []
    try:
        for name in names:
            os.replace(staged_dir / name, out_dir / name)
            published.append(name)
            reset_inherited_access(out_dir / name)
    except Exception as original:
        try:
            for name in reversed(published):
                if name in existing:
                    os.replace(backup / name, out_dir / name)
                    reset_inherited_access(out_dir / name)
                else:
                    (out_dir / name).unlink()
        except Exception as recovery:
            raise PublishRecoveryError(f"Publication and rollback failed. Prior results remain in {backup}. {recovery}") from original
        raise


@contextmanager
def staging_directory(out_dir):
    """Use ordinary inherited permissions, avoiding TemporaryDirectory's 0700."""
    root = Path(out_dir).resolve()
    stage = root / (".curtailment_run_" + uuid.uuid4().hex)
    stage.mkdir(mode=0o777)
    reset_inherited_access(stage)
    preserve = False
    try:
        yield stage
    except PublishRecoveryError:
        preserve = True
        raise
    finally:
        if not preserve:
            require(stage.resolve().parent == root and stage.name.startswith(".curtailment_run_"),
                    "Refusing cleanup outside the run directory")
            shutil.rmtree(stage)


def verify_saved_outputs(hourly_path, comparison_path, yearly, markets, summary):
    """Check ZIP integrity, all saved hourly equations and comparison caches."""
    for path in (hourly_path, comparison_path):
        with ZipFile(path) as archive:
            require(archive.testzip() is None, f"Invalid XLSX ZIP contents: {path}")
    with XlsxStreamReader(hourly_path) as source:
        require(set(source.sheet_names) == {f"{r.Country}_{r.Year}" for r in yearly.itertuples()},
                "Saved hourly sheet coverage differs")
        for index, record in enumerate(yearly.to_dict("records"), 1):
            name = f"{record['Country']}_{record['Year']}"
            frame = source.read_sheet(name)
            require(len(frame) == record["hours"] and frame.Country.eq(record["Country"]).all() and
                    frame.Year.eq(record["Year"]).all(), name + ": saved country/year/hours mismatch")
            require(frame["Timestamp"].is_unique, name + ": duplicate saved timestamps")
            check_close(frame["Optimized wind capacity (MW)"], record["wind_capacity_mw"], name + " wind capacity")
            check_close(frame["Optimized PV capacity (MW)"], record["pv_capacity_mw"], name + " PV capacity")
            powers = reference_dispatch(frame["Wind CF"], frame["PV CF"], frame["Day-ahead price (EUR/MWh)"],
                                        record["wind_capacity_mw"], record["pv_capacity_mw"])
            for header, expected in zip(HOURLY_HEADERS[8:11] + HOURLY_HEADERS[12:14], powers):
                check_close(frame[header], expected, name + " " + header)
            check_close(frame["Grid export limit (MW)"], GRID_MW, name + " grid limit")
            price = frame["Day-ahead price (EUR/MWh)"]
            require(np.array_equal(frame["Negative-price flag"], price < 0) and
                    np.array_equal(frame["Zero-price flag"], price == 0), name + ": price flags mismatch")
            for header, key in [(HOURLY_HEADERS[10], "available_mwh"), (HOURLY_HEADERS[12], "exported_mwh"), (HOURLY_HEADERS[13], "curtailed_mwh")]:
                check_close(frame[header].sum(), record[key], name + " saved energy totals")
            if index % 28 == 0:
                print(f"Saved hourly verification: {index}/168 sheets", flush=True)
    wb = load_workbook(comparison_path, read_only=True, data_only=True)
    try:
        require(wb.sheetnames == ["summary", "market_comparison", "yearly_results"], "Invalid comparison sheets")
        rows = list(wb["market_comparison"].values)[1:]
        require(len(rows) == 28 and [r[0] for r in rows] == list(markets.Country), "Saved country coverage")
        check_close([r[6] for r in rows], markets.cr_ref_pct, "Saved reference rate caches")
        check_close([r[10] for r in rows], markets.cr_hybrid_pct, "Saved hybrid rate caches")
        check_close([r[11] for r in rows], markets.reduction_pp, "Saved reduction caches")
        require([r[12] for r in rows] == list(markets.status), "Saved classifications")
        check_close(wb["summary"]["B11"].value, summary["mean_reduction_pp"], "Saved mean reduction")
        check_close([wb["summary"][f"B{r}"].value for r in (6, 7, 8)],
                    [summary[k] for k in ("lower_count", "unchanged_count", "higher_count")], "Saved counts")
        require(wb["yearly_results"].max_row == 169, "Saved annual coverage")
    finally:
        wb.close()


def run():
    print("Reading historical data and optimized capacities / hybrid summary only.", flush=True)
    preflight_outputs(OUT, OUTPUT_NAMES)
    hashes = {str(path): sha256(path) for path in (DATA_FILE, CAPACITY_FILE)}
    capacities = read_capacities(CAPACITY_FILE, COUNTRIES)
    records = []
    with staging_directory(OUT) as stage:
        with xlsxwriter.Workbook(stage / HOURLY_FILE,
                {"constant_memory": True, "tmpdir": str(stage), "strings_to_urls": False}) as hourly:
            fmt = excel_formats(hourly)
            for year, timestamps, series in read_profiles(DATA_FILE, COUNTRIES):
                for country in COUNTRIES:
                    cap = capacities[country]
                    wind, pv, price = [series[f"{kind}_{country}"] for kind in ("Wind", "PV", "Price")]
                    powers = reference_dispatch(wind, pv, price, cap["wind"], cap["pv"])
                    aw, ap, available, export, curtailed = powers
                    a, e, c = map(lambda x: float(x.sum()), (available, export, curtailed))
                    require(a > 0, f"{country}/{year}: zero available-energy denominator")
                    records.append({"Country": country, "Year": year, "wind_capacity_mw": cap["wind"],
                        "pv_capacity_mw": cap["pv"], "hours": len(price), "available_mwh": a,
                        "exported_mwh": e, "curtailed_mwh": c, "cr_ref_pct": 100*c/a,
                        "negative_hours": int((price < 0).sum()), "zero_hours": int((price == 0).sum()),
                        "zero_export_mwh": float(export[price == 0].sum()),
                        "balance_error_mw": float(np.abs(export+curtailed-available).max())})
                    write_hourly_sheet(hourly, fmt, country, year, timestamps, cap, wind, pv, price, powers)
                print(f"Calculated and exported {year}: 28 countries", flush=True)
        yearly = pd.DataFrame(records).sort_values(["Country", "Year"]).reset_index(drop=True)
        markets, summary = aggregate_comparison(yearly, COUNTRIES, capacities)
        write_comparison(stage / COMPARISON_FILE, yearly, markets, summary, hashes, stage)
        result_text = statistics_text(summary, yearly)
        (stage / SUMMARY_FILE).write_text(result_text, encoding="utf-8-sig")
        print("Verifying saved Excel records and comparison formulas.", flush=True)
        verify_saved_outputs(stage / HOURLY_FILE, stage / COMPARISON_FILE, yearly, markets, summary)
        require(hashes == {path: sha256(Path(path)) for path in hashes}, "Source files changed during run")
        publish_outputs(stage, OUT, OUTPUT_NAMES)
    print(result_text, flush=True)
    return summary


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        run()
    except Exception as error:
        print(f"Run failed: {error}", file=sys.stderr)
        print("No failure message was written into result files. Previous results are preserved; "
              "if recovery is required, the backup path is shown above.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
