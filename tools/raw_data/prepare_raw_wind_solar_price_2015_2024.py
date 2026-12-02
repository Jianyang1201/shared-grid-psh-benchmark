from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import pandas as pd

# Repository root, located from this script (independent of the working directory).
PROJECT_ROOT = Path(__file__).resolve().parents[2]


WIND_SOLAR_DIR = PROJECT_ROOT / "data" / "raw" / "wind_solar"
PRICE_DIR = PROJECT_ROOT / "data" / "raw" / "price"
OUTPUT_DIR = Path(__file__).resolve().parent
START_YEAR = 2015
END_YEAR = 2024

COUNTRIES = [
    "AT", "BE", "BG", "CH", "CZ", "DE", "DK", "EE", "ES", "FI", "FR",
    "GR", "HR", "HU", "IE", "IT", "LT", "LU", "LV", "NL", "NO", "PL",
    "PT", "RO", "SE", "SI", "SK", "UK"
]

COUNTRY_NAME_MAPPING = {
    "AT": ["AT", "Austria"],
    "BE": ["BE", "Belgium"],
    "BG": ["BG", "Bulgaria"],
    "CH": ["CH", "Switzerland"],
    "CZ": ["CZ", "Czechia", "Czech Republic"],
    "DE": ["DE", "Germany"],
    "DK": ["DK", "Denmark"],
    "EE": ["EE", "Estonia"],
    "ES": ["ES", "Spain"],
    "FI": ["FI", "Finland"],
    "FR": ["FR", "France"],
    "GR": ["GR", "Greece"],
    "HR": ["HR", "Croatia"],
    "HU": ["HU", "Hungary"],
    "IE": ["IE", "Ireland"],
    "IT": ["IT", "Italy"],
    "LT": ["LT", "Lithuania"],
    "LU": ["LU", "Luxembourg"],
    "LV": ["LV", "Latvia"],
    "NL": ["NL", "Netherlands"],
    "NO": ["NO", "Norway"],
    "PL": ["PL", "Poland"],
    "PT": ["PT", "Portugal"],
    "RO": ["RO", "Romania"],
    "SE": ["SE", "Sweden"],
    "SI": ["SI", "Slovenia"],
    "SK": ["SK", "Slovakia"],
    "UK": ["UK", "GB", "United Kingdom", "Great Britain"],
}

SUPPORTED_EXTENSIONS = {".csv", ".txt", ".xlsx", ".xls"}
TEXT_SEPARATORS = [",", ";", "\t"]
VARIABLES = ["Wind", "PV", "Price"]

RESULT_PATH = Path(OUTPUT_DIR) / "result.xlsx"
CHECK_SUMMARY_PATH = Path(OUTPUT_DIR) / "data_check_summary.xlsx"


@dataclass
class MatchedFile:
    path: Path
    score: int
    reason: str


def log(message: str) -> None:
    print(message, flush=True)


def normalize_for_match(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def filename_tokens(path: Path) -> set[str]:
    return set(normalize_for_match(path.stem).split())


def alias_matches_filename(alias: str, path: Path) -> bool:
    normalized_name = f" {normalize_for_match(path.stem)} "
    normalized_alias = normalize_for_match(alias)
    if not normalized_alias:
        return False
    if len(normalized_alias) == 2 and " " not in normalized_alias:
        return normalized_alias in filename_tokens(path)
    return f" {normalized_alias} " in normalized_name


def identify_country_from_filename(path: Path) -> Tuple[Optional[str], List[str]]:
    matches: List[str] = []
    for country, aliases in COUNTRY_NAME_MAPPING.items():
        if any(alias_matches_filename(alias, path) for alias in aliases):
            matches.append(country)
    if len(matches) == 1:
        return matches[0], []
    if len(matches) > 1:
        return None, [f"ambiguous country candidates: {', '.join(matches)}"]
    return None, ["country not recognized from filename"]


def identify_wind_solar_variable(path: Path) -> Tuple[Optional[str], List[str]]:
    tokens = filename_tokens(path)
    stem = normalize_for_match(path.stem)
    is_wind = "wind" in tokens or " wind " in f" {stem} "
    is_pv = "pv" in tokens or "solar" in tokens or " solar " in f" {stem} "
    if is_wind and not is_pv:
        return "Wind", []
    if is_pv and not is_wind:
        return "PV", []
    if is_wind and is_pv:
        return None, ["ambiguous variable: both wind and pv/solar keywords found"]
    return None, ["variable not recognized from filename"]


def score_candidate(path: Path, country: str, variable: str) -> Tuple[int, str]:
    aliases = COUNTRY_NAME_MAPPING[country]
    tokens = filename_tokens(path)
    score = 0
    reasons: List[str] = []
    if any(alias.lower() in tokens for alias in aliases if len(alias) == 2):
        score += 10
        reasons.append("country code token")
    if any(alias_matches_filename(alias, path) for alias in aliases if len(alias) > 2):
        score += 6
        reasons.append("country name")
    lower_tokens = filename_tokens(path)
    if variable == "Wind" and "wind" in lower_tokens:
        score += 5
        reasons.append("wind keyword")
    if variable == "PV" and ("pv" in lower_tokens or "solar" in lower_tokens):
        score += 5
        reasons.append("pv/solar keyword")
    if variable == "Price":
        stem = normalize_for_match(path.stem)
        if any(word in stem for word in ["price", "day ahead", "electricity"]):
            score += 3
            reasons.append("price keyword")
    return score, "; ".join(reasons) if reasons else "basic match"


def iter_supported_files(directory: Path) -> Iterable[Path]:
    if not directory.exists():
        return []
    return (
        path for path in directory.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def choose_candidate(candidates: List[MatchedFile]) -> Tuple[Optional[Path], str]:
    if not candidates:
        return None, "missing file"
    ordered = sorted(candidates, key=lambda item: (-item.score, str(item.path).lower()))
    chosen = ordered[0]
    if len(ordered) == 1:
        return chosen.path, f"matched ({chosen.reason})"
    tied = [item for item in ordered if item.score == chosen.score]
    note = (
        f"multiple candidates ({len(ordered)}); selected highest score: "
        f"{chosen.path.name}; candidates: "
        + " | ".join(item.path.name for item in ordered)
    )
    if len(tied) > 1:
        note = (
            f"multiple candidates with tied score; selected by path name: "
            f"{chosen.path.name}; candidates: "
            + " | ".join(item.path.name for item in ordered)
        )
    return chosen.path, note


def find_input_files():
    matched: Dict[str, Dict[str, Optional[Path]]] = {
        variable: {country: None for country in COUNTRIES} for variable in VARIABLES
    }
    notes: Dict[str, Dict[str, str]] = {
        variable: {country: "" for country in COUNTRIES} for variable in VARIABLES
    }
    candidates: Dict[Tuple[str, str], List[MatchedFile]] = {}
    read_errors: List[dict] = []

    wind_solar_dir = Path(WIND_SOLAR_DIR)
    price_dir = Path(PRICE_DIR)

    log(f"Scanning wind/PV directory: {wind_solar_dir}")
    if not wind_solar_dir.exists():
        read_errors.append({
            "country": "",
            "variable": "Wind/PV",
            "file": str(wind_solar_dir),
            "error_message": "wind_solar directory does not exist",
        })
    for path in iter_supported_files(wind_solar_dir):
        country, country_notes = identify_country_from_filename(path)
        variable, variable_notes = identify_wind_solar_variable(path)
        if country is None or variable is None:
            read_errors.append({
                "country": country or "",
                "variable": variable or "",
                "file": str(path),
                "error_message": "; ".join(country_notes + variable_notes),
            })
            continue
        score, reason = score_candidate(path, country, variable)
        candidates.setdefault((country, variable), []).append(MatchedFile(path, score, reason))
        log(f"Wind/PV candidate: {variable}_{country} <- {path.name}")

    log(f"Scanning price directory: {price_dir}")
    if not price_dir.exists():
        read_errors.append({
            "country": "",
            "variable": "Price",
            "file": str(price_dir),
            "error_message": "price directory does not exist",
        })
    for path in iter_supported_files(price_dir):
        country, country_notes = identify_country_from_filename(path)
        if country is None:
            read_errors.append({
                "country": "",
                "variable": "Price",
                "file": str(path),
                "error_message": "; ".join(country_notes),
            })
            continue
        score, reason = score_candidate(path, country, "Price")
        candidates.setdefault((country, "Price"), []).append(MatchedFile(path, score, reason))
        log(f"Price candidate: Price_{country} <- {path.name}")

    for variable in VARIABLES:
        for country in COUNTRIES:
            path, note = choose_candidate(candidates.get((country, variable), []))
            matched[variable][country] = path
            notes[variable][country] = note

    file_matching: List[dict] = []
    for country in COUNTRIES:
        row_notes: List[str] = []
        for variable in VARIABLES:
            note = notes[variable][country]
            if note and note != "matched":
                row_notes.append(f"{variable}: {note}")
        file_matching.append({
            "country": country,
            "wind_file": str(matched["Wind"][country]) if matched["Wind"][country] else "",
            "pv_file": str(matched["PV"][country]) if matched["PV"][country] else "",
            "price_file": str(matched["Price"][country]) if matched["Price"][country] else "",
            "notes": " || ".join(row_notes),
        })

    return matched, file_matching, read_errors


def is_header_like(value: object) -> bool:
    text = str(value).strip().strip('"').strip("'").lower()
    text = re.sub(r"\s+", " ", text)
    return (
        text in {"time", "date", "datetime", "timestamp"}
        or text.startswith("datetime")
        or text.startswith("date ")
        or text.startswith("time ")
        or text.endswith(" time")
    )


def detect_text_layout(file_path: Path, min_columns: int) -> Tuple[str, int, bool, str]:
    last_error = ""
    for encoding in ["utf-8-sig", "utf-8", "cp1252", "latin1"]:
        try:
            with file_path.open("r", encoding=encoding, newline="") as handle:
                sample_lines = [handle.readline() for _ in range(80)]
            break
        except UnicodeDecodeError as exc:
            last_error = str(exc)
    else:
        raise ValueError(f"could not decode text file: {last_error}")

    fallback: Optional[Tuple[str, int, bool, str]] = None
    for line_no, line in enumerate(sample_lines):
        if not line:
            continue
        for sep in TEXT_SEPARATORS:
            try:
                row = next(csv.reader([line], delimiter=sep))
            except csv.Error:
                continue
            non_empty = [cell for cell in row if str(cell).strip() != ""]
            if len(row) < min_columns or len(non_empty) < min_columns:
                continue
            if any(is_header_like(cell) for cell in row):
                return sep, line_no, True, encoding
            if fallback is None and not str(row[0]).lstrip().startswith("#"):
                fallback = (sep, line_no, False, encoding)
    if fallback:
        return fallback
    raise ValueError("could not detect delimiter/header row")


def read_text_table(file_path: Path, usecols: List[int], min_columns: int) -> pd.DataFrame:
    sep, header_row, has_header, encoding = detect_text_layout(file_path, min_columns)
    header = 0 if has_header else None
    df = pd.read_csv(
        file_path,
        sep=sep,
        skiprows=header_row,
        header=header,
        usecols=usecols,
        encoding=encoding,
        engine="python",
    )
    return df


def detect_excel_header_row(file_path: Path, sheet_name: str, min_columns: int) -> Optional[int]:
    preview = pd.read_excel(file_path, sheet_name=sheet_name, header=None, nrows=30)
    for idx, row in preview.iterrows():
        non_empty = row.dropna()
        if len(non_empty) >= min_columns and any(is_header_like(cell) for cell in non_empty):
            return int(idx)
    return None


def read_excel_table(file_path: Path, usecols: List[int], min_columns: int) -> pd.DataFrame:
    excel_file = pd.ExcelFile(file_path)
    selected_sheet = excel_file.sheet_names[0]
    selected_header: Optional[int] = None
    for sheet in excel_file.sheet_names:
        header_row = detect_excel_header_row(file_path, sheet, min_columns)
        if header_row is not None:
            selected_sheet = sheet
            selected_header = header_row
            break
    header = selected_header if selected_header is not None else 0
    return pd.read_excel(file_path, sheet_name=selected_sheet, header=header, usecols=usecols)


def parse_numeric_series(series: pd.Series) -> pd.Series:
    numeric = pd.to_numeric(series, errors="coerce")
    if numeric.isna().sum() == 0:
        return numeric
    cleaned = (
        series.astype(str)
        .str.strip()
        .str.replace("\u00a0", "", regex=False)
        .str.replace(" ", "", regex=False)
    )
    comma_decimal = cleaned.str.contains(",", regex=False, na=False) & ~cleaned.str.contains(
        ".", regex=False, na=False
    )
    cleaned.loc[comma_decimal] = cleaned.loc[comma_decimal].str.replace(",", ".", regex=False)
    retry = pd.to_numeric(cleaned, errors="coerce")
    return numeric.where(~numeric.isna(), retry)


def normalize_datetime_index(df: pd.DataFrame) -> pd.DataFrame:
    if df.shape[1] < 2:
        raise ValueError("input table must contain at least time and value columns")
    working = df.iloc[:, :2].copy()
    working.columns = ["time", "value"]
    datetimes = pd.to_datetime(working["time"], errors="coerce", utc=True)
    values = parse_numeric_series(working["value"])
    invalid_time_rows = int(datetimes.isna().sum())
    if invalid_time_rows:
        log(f"  warning: {invalid_time_rows} rows with unparsable time ignored")
    normalized = pd.DataFrame({"value": values.to_numpy()}, index=datetimes)
    normalized = normalized[~normalized.index.isna()].sort_index()
    normalized.attrs["invalid_time_rows"] = invalid_time_rows
    return normalized


def read_wind_solar_file(file_path: Path) -> pd.DataFrame:
    log(f"Reading wind/PV file: {file_path}")
    if file_path.suffix.lower() in {".csv", ".txt"}:
        raw = read_text_table(file_path, usecols=[0, 1], min_columns=2)
    elif file_path.suffix.lower() in {".xlsx", ".xls"}:
        raw = read_excel_table(file_path, usecols=[0, 1], min_columns=2)
    else:
        raise ValueError(f"unsupported wind/solar file extension: {file_path.suffix}")
    return normalize_datetime_index(raw)


def read_price_file(file_path: Path) -> pd.DataFrame:
    log(f"Reading price file: {file_path}")
    if file_path.suffix.lower() in {".csv", ".txt"}:
        raw = read_text_table(file_path, usecols=[2, 4], min_columns=5)
    elif file_path.suffix.lower() in {".xlsx", ".xls"}:
        raw = read_excel_table(file_path, usecols=[2, 4], min_columns=5)
    else:
        raise ValueError(f"unsupported price file extension: {file_path.suffix}")
    return normalize_datetime_index(raw)


def remove_feb29(df: pd.DataFrame) -> pd.DataFrame:
    return df[~((df.index.month == 2) & (df.index.day == 29))]


def expected_utc_index(year: int) -> pd.DatetimeIndex:
    full = pd.date_range(
        f"{year}-01-01 00:00:00",
        f"{year + 1}-01-01 00:00:00",
        freq="h",
        inclusive="left",
        tz="UTC",
    )
    return full[~((full.month == 2) & (full.day == 29))]


def hour_labels(year: int) -> List[str]:
    return [ts.strftime("%m-%d %H:%M") for ts in expected_utc_index(year)]


def preferred_excel_engine() -> str:
    try:
        import xlsxwriter  # noqa: F401

        return "xlsxwriter"
    except ImportError:
        import openpyxl  # noqa: F401

        return "openpyxl"


def extract_year_series(
    df: Optional[pd.DataFrame],
    year: int,
    country: str,
    variable: str,
    missing_details: List[dict],
    duplicate_details: List[dict],
) -> Tuple[pd.Series, dict]:
    expected = expected_utc_index(year)
    base_record = {
        "country": country,
        "variable": variable,
        "year": year,
        "start_time": "",
        "end_time": "",
        "raw_rows": 0,
        "rows_after_remove_feb29": 0,
        "expected_hours": len(expected),
        "actual_hours": 0,
        "missing_hours": len(expected),
        "duplicate_hours": 0,
        "nan_count": len(expected),
        "status": "MISSING_FILE",
        "notes": "source file missing or failed to read",
    }
    if df is None:
        series = pd.Series(index=expected, dtype="float64")
        for missing_time in expected:
            missing_details.append({
                "country": country,
                "variable": variable,
                "year": year,
                "missing_time": missing_time.strftime("%Y-%m-%d %H:%M:%S"),
            })
        return series, base_record

    start = pd.Timestamp(f"{year}-01-01 00:00:00", tz="UTC")
    end = pd.Timestamp(f"{year + 1}-01-01 00:00:00", tz="UTC")
    raw_year = df[(df.index >= start) & (df.index < end)]
    no_feb29 = remove_feb29(raw_year)

    duplicate_mask = no_feb29.index.duplicated(keep=False)
    duplicate_times = pd.DatetimeIndex(no_feb29.index[duplicate_mask]).unique().sort_values()
    for duplicate_time in duplicate_times:
        duplicate_details.append({
            "country": country,
            "variable": variable,
            "year": year,
            "duplicate_time": duplicate_time.strftime("%Y-%m-%d %H:%M:%S"),
        })

    if len(duplicate_times):
        log(f"  warning: {variable}_{country} {year} has {len(duplicate_times)} duplicate timestamps; first kept")
    deduped = no_feb29[~no_feb29.index.duplicated(keep="first")]
    actual_index = pd.DatetimeIndex(deduped.index).unique().sort_values()
    missing_times = expected.difference(actual_index)
    for missing_time in missing_times:
        missing_details.append({
            "country": country,
            "variable": variable,
            "year": year,
            "missing_time": missing_time.strftime("%Y-%m-%d %H:%M:%S"),
        })

    series = deduped["value"].reindex(expected)
    nan_count = int(series.isna().sum())
    notes: List[str] = []
    if int(df.attrs.get("invalid_time_rows", 0)):
        notes.append(f"invalid_time_rows_in_file={df.attrs.get('invalid_time_rows')}")
    if len(raw_year) != len(no_feb29):
        notes.append(f"removed_feb29_rows={len(raw_year) - len(no_feb29)}")
    if len(missing_times):
        notes.append(f"missing range {missing_times.min()} to {missing_times.max()}")
    if nan_count:
        notes.append(f"nan_count={nan_count}")

    status = "OK"
    if len(missing_times) or len(duplicate_times) or nan_count:
        status = "WARNING"

    record = {
        "country": country,
        "variable": variable,
        "year": year,
        "start_time": no_feb29.index.min().strftime("%Y-%m-%d %H:%M:%S") if len(no_feb29) else "",
        "end_time": no_feb29.index.max().strftime("%Y-%m-%d %H:%M:%S") if len(no_feb29) else "",
        "raw_rows": int(len(raw_year)),
        "rows_after_remove_feb29": int(len(no_feb29)),
        "expected_hours": int(len(expected)),
        "actual_hours": int(len(actual_index.intersection(expected))),
        "missing_hours": int(len(missing_times)),
        "duplicate_hours": int(len(duplicate_times)),
        "nan_count": nan_count,
        "status": status,
        "notes": "; ".join(notes),
    }
    if status == "OK":
        log(f"  OK: {variable}_{country} {year} has 8760 hours")
    else:
        log(
            f"  warning: {variable}_{country} {year} "
            f"missing={record['missing_hours']}, duplicate={record['duplicate_hours']}, nan={nan_count}"
        )
    return series, record


def build_year_sheet(
    year: int,
    all_data: Dict[str, Dict[str, Optional[pd.DataFrame]]],
    yearly_check: List[dict],
    missing_details: List[dict],
    duplicate_details: List[dict],
) -> pd.DataFrame:
    log(f"Building sheet {year}")
    rows: List[List[object]] = []
    for variable in VARIABLES:
        for country in COUNTRIES:
            series, record = extract_year_series(
                all_data[variable].get(country),
                year,
                country,
                variable,
                missing_details,
                duplicate_details,
            )
            yearly_check.append(record)
            series_id = f"{variable}_{country}" if variable != "PV" else f"PV_{country}"
            rows.append([series_id] + series.tolist())
    columns = ["series_id"] + hour_labels(year)
    return pd.DataFrame(rows, columns=columns)


def write_result_excel(
    all_data: Dict[str, Dict[str, Optional[pd.DataFrame]]],
    yearly_check: List[dict],
    missing_details: List[dict],
    duplicate_details: List[dict],
) -> None:
    log(f"Writing result workbook: {RESULT_PATH}")
    engine = preferred_excel_engine()
    if engine == "openpyxl":
        write_result_excel_openpyxl_stream(
            all_data,
            yearly_check,
            missing_details,
            duplicate_details,
        )
        return

    with pd.ExcelWriter(RESULT_PATH, engine=engine) as writer:
        for year in range(START_YEAR, END_YEAR + 1):
            sheet_df = build_year_sheet(
                year,
                all_data,
                yearly_check,
                missing_details,
                duplicate_details,
            )
            sheet_df.to_excel(writer, sheet_name=str(year), index=False)
            worksheet = writer.sheets[str(year)]
            worksheet.freeze_panes(1, 1)
            worksheet.set_column(0, 0, 12)
            worksheet.set_column(1, len(sheet_df.columns) - 1, 11)


def write_result_excel_openpyxl_stream(
    all_data: Dict[str, Dict[str, Optional[pd.DataFrame]]],
    yearly_check: List[dict],
    missing_details: List[dict],
    duplicate_details: List[dict],
) -> None:
    from openpyxl import Workbook

    wb = Workbook(write_only=True)
    for year in range(START_YEAR, END_YEAR + 1):
        sheet_df = build_year_sheet(
            year,
            all_data,
            yearly_check,
            missing_details,
            duplicate_details,
        )
        ws = wb.create_sheet(str(year))
        ws.append(list(sheet_df.columns))
        for row in sheet_df.itertuples(index=False, name=None):
            ws.append(list(row))
    wb.save(RESULT_PATH)


def write_check_summary(
    file_matching: List[dict],
    yearly_check: List[dict],
    missing_details: List[dict],
    duplicate_details: List[dict],
    read_errors: List[dict],
) -> None:
    log(f"Writing check summary: {CHECK_SUMMARY_PATH}")
    engine = preferred_excel_engine()
    with pd.ExcelWriter(CHECK_SUMMARY_PATH, engine=engine) as writer:
        pd.DataFrame(
            file_matching,
            columns=["country", "wind_file", "pv_file", "price_file", "notes"],
        ).to_excel(writer, sheet_name="file_matching", index=False)
        pd.DataFrame(
            yearly_check,
            columns=[
                "country", "variable", "year", "start_time", "end_time",
                "raw_rows", "rows_after_remove_feb29", "expected_hours",
                "actual_hours", "missing_hours", "duplicate_hours", "nan_count",
                "status", "notes",
            ],
        ).to_excel(writer, sheet_name="yearly_check", index=False)
        pd.DataFrame(
            missing_details,
            columns=["country", "variable", "year", "missing_time"],
        ).to_excel(writer, sheet_name="missing_hours_detail", index=False)
        pd.DataFrame(
            duplicate_details,
            columns=["country", "variable", "year", "duplicate_time"],
        ).to_excel(writer, sheet_name="duplicate_hours_detail", index=False)
        pd.DataFrame(
            read_errors,
            columns=["country", "variable", "file", "error_message"],
        ).to_excel(writer, sheet_name="read_errors", index=False)

        if engine == "xlsxwriter":
            for sheet_name, width in {
                "file_matching": 45,
                "yearly_check": 20,
                "missing_hours_detail": 20,
                "duplicate_hours_detail": 20,
                "read_errors": 45,
            }.items():
                worksheet = writer.sheets[sheet_name]
                worksheet.freeze_panes(1, 0)
                worksheet.set_column(0, 20, width)
        else:
            from openpyxl.utils import get_column_letter

            for sheet_name, width in {
                "file_matching": 45,
                "yearly_check": 20,
                "missing_hours_detail": 20,
                "duplicate_hours_detail": 20,
                "read_errors": 45,
            }.items():
                worksheet = writer.sheets[sheet_name]
                worksheet.freeze_panes = "A2"
                for col_idx in range(1, min(21, worksheet.max_column) + 1):
                    worksheet.column_dimensions[get_column_letter(col_idx)].width = width


def read_all_data(matched: Dict[str, Dict[str, Optional[Path]]], read_errors: List[dict]):
    all_data: Dict[str, Dict[str, Optional[pd.DataFrame]]] = {
        variable: {country: None for country in COUNTRIES} for variable in VARIABLES
    }
    for variable in VARIABLES:
        for country in COUNTRIES:
            file_path = matched[variable][country]
            if file_path is None:
                log(f"warning: no file matched for {variable}_{country}")
                continue
            try:
                if variable in {"Wind", "PV"}:
                    df = read_wind_solar_file(file_path)
                else:
                    df = read_price_file(file_path)
                all_data[variable][country] = df
                log(f"Read: {variable}_{country}, rows={len(df)}")
            except Exception as exc:
                read_errors.append({
                    "country": country,
                    "variable": variable,
                    "file": str(file_path),
                    "error_message": repr(exc),
                })
                log(f"error: failed to read {variable}_{country}: {exc}")
    return all_data


def main() -> None:
    output_dir = Path(OUTPUT_DIR)
    output_dir.mkdir(parents=True, exist_ok=True)

    matched, file_matching, read_errors = find_input_files()
    all_data = read_all_data(matched, read_errors)

    yearly_check: List[dict] = []
    missing_details: List[dict] = []
    duplicate_details: List[dict] = []

    write_result_excel(all_data, yearly_check, missing_details, duplicate_details)
    write_check_summary(
        file_matching,
        yearly_check,
        missing_details,
        duplicate_details,
        read_errors,
    )

    yearly_df = pd.DataFrame(yearly_check)
    problem_df = yearly_df[yearly_df["status"] != "OK"] if not yearly_df.empty else yearly_df
    log("")
    log("Done")
    log(f"result.xlsx: {RESULT_PATH}")
    log(f"data_check_summary.xlsx: {CHECK_SUMMARY_PATH}")
    log(f"yearly_check rows: {len(yearly_check)}")
    log(f"missing_hours_detail rows: {len(missing_details)}")
    log(f"duplicate_hours_detail rows: {len(duplicate_details)}")
    log(f"read_errors rows: {len(read_errors)}")
    if problem_df.empty:
        log("All countries, variables and years have 8760 hours, with no duplicate timestamps or missing values.")
    else:
        summary = (
            problem_df.groupby(["variable", "country"], dropna=False)
            .agg(
                years=("year", lambda values: ",".join(str(int(v)) for v in values)),
                missing_hours=("missing_hours", "sum"),
                duplicate_hours=("duplicate_hours", "sum"),
                nan_count=("nan_count", "sum"),
            )
            .reset_index()
        )
        log("Issues to check:")
        for _, row in summary.iterrows():
            log(
                f"  {row['variable']}_{row['country']} years={row['years']} "
                f"missing={row['missing_hours']} duplicate={row['duplicate_hours']} nan={row['nan_count']}"
            )


if __name__ == "__main__":
    main()
