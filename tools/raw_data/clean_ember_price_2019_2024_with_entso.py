from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import mean
from typing import Any

import numpy as np
import pandas as pd
from openpyxl import load_workbook


# Inputs (result_EMBER*.xlsx, result_ENTSO*.xlsx) and outputs are expected next to this script.
BASE_DIR = Path(__file__).resolve().parent
EMBER_FILE = None
ENTSO_FILE = None

START_YEAR = 2019
END_YEAR = 2024
COUNTRIES = [
    "AT", "BE", "BG", "CH", "CZ", "DE", "DK", "EE", "ES", "FI", "FR",
    "GR", "HR", "HU", "IE", "IT", "LT", "LU", "LV", "NL", "NO", "PL",
    "PT", "RO", "SE", "SI", "SK", "UK",
]

EMBER_PRICE_ROWS = (58, 85)  # Excel row numbers, inclusive
ENTSO_PRICE_ROWS = (2, 29)  # Excel row numbers, inclusive
EXPECTED_HOURS = 8760
SHIFT_WINDOW_HOURS = 72
CONTEXT_HOURS = 24
CONTEXT_MAE_THRESHOLD = 25.0
CLEAR_SHIFT_IMPROVEMENT_RATIO = 0.75

OUTPUT_FILE = BASE_DIR / "result_EMBER_cleaned_2019_2024_by_ENTSO.xlsx"
TXT_LOG_FILE = BASE_DIR / "correction_log_2019_2024.txt"
XLSX_LOG_FILE = BASE_DIR / "correction_log_2019_2024.xlsx"

DIRECT_FULL_YEAR_REPLACE = {("IE", 2023)}
CHECK_FULL_OR_SEGMENT = {("IE", 2022), ("IE", 2024)}
MISSING_ONLY = {("SK", 2019), ("SK", 2020), ("SK", 2021)}
CHECK_ONLY = {("BG", 2019), ("CH", 2024), ("GR", 2024)}


@dataclass
class Candidate:
    shift: int
    entso_start: int
    entso_end: int
    values: np.ndarray
    score: float
    reason: str


def find_input_files() -> tuple[Path, Path]:
    base = Path(BASE_DIR)
    ember = Path(EMBER_FILE) if EMBER_FILE else _find_file(base, "result_EMBER", "EMBER")
    entso = Path(ENTSO_FILE) if ENTSO_FILE else _find_file(base, "result_ENTSO", "ENTSO")
    if not ember.exists():
        raise FileNotFoundError(f"EMBER file not found: {ember}")
    if not entso.exists():
        raise FileNotFoundError(f"ENTSO file not found: {entso}")
    return ember, entso


def _find_file(base: Path, keyword: str, label: str) -> Path:
    candidates = [
        path
        for path in base.glob("*.xls*")
        if keyword.lower() in path.name.lower() and not path.name.startswith("~$")
    ]
    if not candidates:
        raise FileNotFoundError(f"No {label} Excel file containing {keyword!r} found in {base}")
    candidates = sorted(candidates, key=lambda p: (keyword.lower() == p.stem.lower(), p.stat().st_mtime), reverse=True)
    if len(candidates) > 1:
        print(f"Multiple {label} candidates found. Using: {candidates[0]}")
        for candidate in candidates:
            print(f"  candidate: {candidate}")
        print(f"If this is wrong, set {label}_FILE at the top of this script.")
    return candidates[0]


def load_workbooks(ember_file: Path, entso_file: Path):
    ember_wb = load_workbook(ember_file)
    entso_wb = load_workbook(entso_file, data_only=True, read_only=True)
    return ember_wb, entso_wb


def _is_numeric(value: Any) -> bool:
    if value is None:
        return False
    try:
        float(value)
        return True
    except (TypeError, ValueError):
        return False


def detect_price_data_columns(ws, data_rows: tuple[int, int]) -> list[int]:
    if ws.max_column >= EXPECTED_HOURS + 1:
        first_header = str(ws.cell(1, 1).value).lower()
        if any(token in first_header for token in ("series", "country", "price_country")):
            return list(range(2, EXPECTED_HOURS + 2))

    start_row, end_row = data_rows
    candidate_cols: list[int] = []
    for col in range(1, ws.max_column + 1):
        values = [ws.cell(row, col).value for row in range(start_row, end_row + 1)]
        numeric_count = sum(_is_numeric(value) for value in values)
        non_empty_count = sum(value is not None for value in values)
        header = ws.cell(1, col).value
        header_text = str(header).lower() if header is not None else ""
        header_is_series = any(token in header_text for token in ("series", "country", "price_country"))
        if col == 1 and header_is_series:
            continue
        if numeric_count >= max(1, non_empty_count * 0.2) or col > 1:
            candidate_cols.append(col)
    if len(candidate_cols) > EXPECTED_HOURS:
        candidate_cols = candidate_cols[:EXPECTED_HOURS]
    return candidate_cols


def to_float_array(values: list[Any]) -> np.ndarray:
    out = []
    for value in values:
        if value is None or value == "":
            out.append(np.nan)
            continue
        try:
            out.append(float(value))
        except (TypeError, ValueError):
            out.append(np.nan)
    return np.array(out, dtype=float)


def extract_price_matrix(ws, rows_by_country: dict[str, int], price_cols: list[int]) -> dict[str, np.ndarray]:
    matrix = {}
    min_row = min(rows_by_country.values())
    max_row = max(rows_by_country.values())
    min_col = min(price_cols)
    max_col = max(price_cols)
    rows = list(ws.iter_rows(min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col, values_only=True))
    for country, row in rows_by_country.items():
        matrix[country] = to_float_array(list(rows[row - min_row]))
    return matrix


def _country_from_cell(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    for country in COUNTRIES:
        if text == country or text.endswith(f"_{country}") or text.upper() == f"PRICE_{country}":
            return country
    return None


def map_country_rows(ws, data_rows: tuple[int, int]) -> tuple[dict[str, int], list[str], bool]:
    start_row, end_row = data_rows
    detected: dict[str, int] = {}
    row_names = []
    for row in range(start_row, end_row + 1):
        value = ws.cell(row, 1).value
        country = _country_from_cell(value)
        row_names.append(str(value))
        if country:
            detected[country] = row
    if set(detected) == set(COUNTRIES):
        ordered = {country: detected[country] for country in COUNTRIES}
        order_ok = [ws.cell(ordered[c], 1).value for c in COUNTRIES] == [f"Price_{c}" for c in COUNTRIES]
        return ordered, row_names, order_ok
    fallback = {country: start_row + idx for idx, country in enumerate(COUNTRIES)}
    return fallback, row_names, False


def find_missing_segments(values: np.ndarray) -> list[dict[str, int]]:
    return _segments_from_mask(np.isnan(values))


def find_constant_segments(values: np.ndarray) -> list[dict[str, Any]]:
    segments: list[dict[str, Any]] = []
    start = 0
    while start < len(values):
        current = values[start]
        if np.isnan(current):
            start += 1
            continue
        end = start
        while end + 1 < len(values) and not np.isnan(values[end + 1]) and values[end + 1] == current:
            end += 1
        length = end - start + 1
        if length >= 2:
            segments.append({"start": start, "end": end, "length": length, "value": current})
        start = end + 1
    return segments


def _segments_from_mask(mask: np.ndarray) -> list[dict[str, int]]:
    segments = []
    start = None
    for idx, flag in enumerate(mask):
        if flag and start is None:
            start = idx
        elif not flag and start is not None:
            segments.append({"start": start, "end": idx - 1, "length": idx - start})
            start = None
    if start is not None:
        segments.append({"start": start, "end": len(mask) - 1, "length": len(mask) - start})
    return segments


def _max_segment_len(segments: list[dict[str, Any]]) -> int:
    return max((int(segment["length"]) for segment in segments), default=0)


def quality_metrics(values: np.ndarray, country: str, year: int, stage: str) -> dict[str, Any]:
    missing_segments = find_missing_segments(values)
    constant_segments = find_constant_segments(values)
    finite = values[np.isfinite(values)]
    return {
        "stage": stage,
        "country": country,
        "year": year,
        "missing_count": int(np.isnan(values).sum()),
        "max_missing_gap": _max_segment_len(missing_segments),
        "num_missing_gaps": len(missing_segments),
        "num_constant_segments_len_ge_6": sum(seg["length"] >= 6 for seg in constant_segments),
        "num_constant_segments_len_ge_24": sum(seg["length"] >= 24 for seg in constant_segments),
        "num_constant_segments_len_ge_168": sum(seg["length"] >= 168 for seg in constant_segments),
        "max_constant_segment_len": _max_segment_len(constant_segments),
        "mean_price": float(np.mean(finite)) if finite.size else np.nan,
        "min_price": float(np.min(finite)) if finite.size else np.nan,
        "max_price": float(np.max(finite)) if finite.size else np.nan,
        "status": "ok" if int(np.isnan(values).sum()) == 0 else "has_missing",
        "notes": "",
    }


def summarize_values(values: np.ndarray) -> dict[str, Any]:
    metrics = quality_metrics(values, "", 0, "")
    return {
        "missing_count": metrics["missing_count"],
        "long_constant_segments": metrics["num_constant_segments_len_ge_168"],
        "mean": metrics["mean_price"],
        "min": metrics["min_price"],
        "max": metrics["max_price"],
    }


def segment_reliable(values: np.ndarray, length: int) -> tuple[bool, str]:
    if len(values) != length:
        return False, "candidate_length_mismatch"
    if np.isnan(values).any():
        return False, "candidate_contains_nan"
    finite = values[np.isfinite(values)]
    if len(finite) != length:
        return False, "candidate_contains_non_finite"
    if np.nanmin(values) < -1000 or np.nanmax(values) > 5000:
        return False, "candidate_out_of_reasonable_price_range"
    if length >= 24 and np.all(values == values[0]):
        return False, "candidate_same_long_constant"
    return True, "candidate_reliable"


def evaluate_entso_candidate(
    ember_values: np.ndarray,
    entso_values: np.ndarray,
    start: int,
    end: int,
    shift: int,
) -> tuple[bool, float, str]:
    length = end - start + 1
    entso_start = start + shift
    entso_end = end + shift
    if entso_start < 0 or entso_end >= len(entso_values):
        return False, float("inf"), "candidate_out_of_bounds"
    candidate = entso_values[entso_start : entso_end + 1]
    reliable, reason = segment_reliable(candidate, length)
    if not reliable:
        return False, float("inf"), reason

    diffs = []
    left_len = min(CONTEXT_HOURS, start, entso_start)
    if left_len:
        ember_left = ember_values[start - left_len : start]
        entso_left = entso_values[entso_start - left_len : entso_start]
        mask = np.isfinite(ember_left) & np.isfinite(entso_left)
        diffs.extend(np.abs(ember_left[mask] - entso_left[mask]).tolist())

    right_len = min(CONTEXT_HOURS, len(ember_values) - end - 1, len(entso_values) - entso_end - 1)
    if right_len:
        ember_right = ember_values[end + 1 : end + 1 + right_len]
        entso_right = entso_values[entso_end + 1 : entso_end + 1 + right_len]
        mask = np.isfinite(ember_right) & np.isfinite(entso_right)
        diffs.extend(np.abs(ember_right[mask] - entso_right[mask]).tolist())

    score = float(mean(diffs)) if diffs else 0.0
    return True, score, "candidate_reliable"


def find_best_shifted_entso_segment(
    ember_values: np.ndarray,
    entso_values: np.ndarray,
    start: int,
    end: int,
) -> Candidate | None:
    candidates: list[Candidate] = []
    for shift in range(-SHIFT_WINDOW_HOURS, SHIFT_WINDOW_HOURS + 1):
        ok, score, reason = evaluate_entso_candidate(ember_values, entso_values, start, end, shift)
        if not ok:
            continue
        entso_start = start + shift
        entso_end = end + shift
        values = entso_values[entso_start : entso_end + 1]
        candidates.append(Candidate(shift, entso_start, entso_end, values.copy(), score, reason))
    if not candidates:
        return None
    same = next((candidate for candidate in candidates if candidate.shift == 0), None)
    best = min(candidates, key=lambda candidate: (candidate.score, abs(candidate.shift)))
    if same is None:
        return best if best.score <= CONTEXT_MAE_THRESHOLD else None
    if best.shift != 0 and best.score <= CONTEXT_MAE_THRESHOLD and best.score < same.score * CLEAR_SHIFT_IMPROVEMENT_RATIO:
        return best
    return same if same.score <= max(CONTEXT_MAE_THRESHOLD, best.score) else None


def row_summary_text(values: np.ndarray) -> str:
    summary = summarize_values(values)
    return "; ".join(f"{key}={value}" for key, value in summary.items())


def replace_full_year(
    ws,
    country: str,
    year: int,
    row: int,
    price_cols: list[int],
    ember_values: np.ndarray,
    entso_values: np.ndarray,
    corrections: list[dict[str, Any]],
    txt_lines: list[str],
    reason: str,
) -> np.ndarray:
    for idx, col in enumerate(price_cols):
        ws.cell(row, col).value = float(entso_values[idx])
    after = entso_values.copy()
    record = {
        "country": country,
        "year": year,
        "start_column": price_cols[0],
        "end_column": price_cols[-1],
        "start_time_header": ws.cell(1, price_cols[0]).value,
        "end_time_header": ws.cell(1, price_cols[-1]).value,
        "replacement_method": "replace_full_year_from_entso",
        "replacement_source": "ENTSO",
        "shift_hours": 0,
        "matching_score": 0.0,
        "reason": reason,
        "original_EMBER_summary": row_summary_text(ember_values),
        "replacement_ENTSO_summary": row_summary_text(entso_values),
        "before_after_check": f"missing {np.isnan(ember_values).sum()} -> {np.isnan(after).sum()}",
    }
    corrections.append(record)
    txt_lines.append(str(record))
    return after


def replace_segment(
    ws,
    country: str,
    year: int,
    row: int,
    price_cols: list[int],
    current_values: np.ndarray,
    start: int,
    end: int,
    candidate: Candidate,
    method: str,
    corrections: list[dict[str, Any]],
    txt_lines: list[str],
    reason: str,
) -> np.ndarray:
    before_segment = current_values[start : end + 1].copy()
    for offset, value in enumerate(candidate.values):
        pos = start + offset
        ws.cell(row, price_cols[pos]).value = float(value)
        current_values[pos] = float(value)
    record = {
        "country": country,
        "year": year,
        "start_column": price_cols[start],
        "end_column": price_cols[end],
        "start_time_header": ws.cell(1, price_cols[start]).value,
        "end_time_header": ws.cell(1, price_cols[end]).value,
        "entso_start_column": price_cols[candidate.entso_start] if candidate.entso_start < len(price_cols) else candidate.entso_start,
        "entso_end_column": price_cols[candidate.entso_end] if candidate.entso_end < len(price_cols) else candidate.entso_end,
        "replacement_method": method,
        "replacement_source": "ENTSO",
        "shift_hours": candidate.shift,
        "matching_score": candidate.score,
        "reason": reason,
        "original_EMBER_summary": row_summary_text(before_segment),
        "replacement_ENTSO_summary": row_summary_text(candidate.values),
        "before_after_check": (
            f"segment_missing {np.isnan(before_segment).sum()} -> "
            f"{np.isnan(current_values[start:end + 1]).sum()}"
        ),
    }
    corrections.append(record)
    txt_lines.append(str(record))
    return current_values


def add_manual_review(
    manual_review: list[dict[str, Any]],
    country: str,
    year: int,
    start: int | None,
    end: int | None,
    issue_type: str,
    reason: str,
    price_cols: list[int],
    ws,
    details: str = "",
) -> None:
    manual_review.append(
        {
            "country": country,
            "year": year,
            "issue_type": issue_type,
            "start_column": price_cols[start] if start is not None else None,
            "end_column": price_cols[end] if end is not None else None,
            "start_time_header": ws.cell(1, price_cols[start]).value if start is not None else None,
            "end_time_header": ws.cell(1, price_cols[end]).value if end is not None else None,
            "reason": reason,
            "action": "manual_review_required",
            "details": details,
        }
    )


def entso_full_year_reliable(entso_values: np.ndarray) -> tuple[bool, str]:
    if len(entso_values) != EXPECTED_HOURS:
        return False, "ENTSO length is not 8760"
    if np.isnan(entso_values).any():
        return False, "ENTSO has missing values"
    long_constants = [seg for seg in find_constant_segments(entso_values) if seg["length"] >= 168]
    if long_constants:
        return False, "ENTSO has constant segment >=168 hours"
    if np.nanmin(entso_values) < -1000 or np.nanmax(entso_values) > 5000:
        return False, "ENTSO values outside reasonable range"
    return True, "ENTSO complete and reliable"


def clean_country_year(
    ws,
    country: str,
    year: int,
    row: int,
    price_cols: list[int],
    ember_values: np.ndarray,
    entso_values: np.ndarray,
    corrections: list[dict[str, Any]],
    manual_review: list[dict[str, Any]],
    txt_lines: list[str],
) -> np.ndarray:
    current = ember_values.copy()
    key = (country, year)
    entso_reliable, entso_reason = entso_full_year_reliable(entso_values)

    if key in DIRECT_FULL_YEAR_REPLACE:
        if entso_reliable:
            return replace_full_year(
                ws, country, year, row, price_cols, current, entso_values, corrections, txt_lines,
                "priority_direct_full_year_replacement",
            )
        add_manual_review(
            manual_review,
            country,
            year,
            None,
            None,
            "full_year_replacement_blocked",
            entso_reason,
            price_cols,
            ws,
            details="Full-year replacement blocked; continuing with targeted segment-level cleaning.",
        )

    if key in CHECK_FULL_OR_SEGMENT:
        long_constants = [seg for seg in find_constant_segments(current) if seg["length"] >= 24]
        if long_constants and entso_reliable:
            return replace_full_year(
                ws, country, year, row, price_cols, current, entso_values, corrections, txt_lines,
                "priority_check_full_year_replacement_ember_has_constant_ge_24",
            )
        if long_constants:
            add_manual_review(
                manual_review, country, year, None, None, "full_year_replacement_blocked", entso_reason, price_cols, ws,
                details=f"EMBER constant segments >=24: {len(long_constants)}",
            )

    for segment in find_missing_segments(current):
        candidate = find_best_shifted_entso_segment(current, entso_values, segment["start"], segment["end"])
        if candidate is None:
            add_manual_review(
                manual_review, country, year, segment["start"], segment["end"], "unresolved_missing",
                "No reliable ENTSO candidate within +/-72 hours.", price_cols, ws,
            )
            continue
        method = "replace_missing_from_entso_same_position" if candidate.shift == 0 else "replace_missing_from_entso_shifted"
        current = replace_segment(
            ws, country, year, row, price_cols, current, segment["start"], segment["end"], candidate,
            method, corrections, txt_lines, "EMBER missing values filled from ENTSO",
        )

    if key in MISSING_ONLY:
        return current

    for segment in find_constant_segments(current):
        length = int(segment["length"])
        if length < 6:
            continue
        if 6 <= length <= 23:
            add_manual_review(
                manual_review, country, year, int(segment["start"]), int(segment["end"]),
                "constant_segment_len_6_23", "Recorded only; short repeated prices are not automatically treated as errors.",
                price_cols, ws, details=f"value={segment['value']}",
            )
            continue

        candidate = find_best_shifted_entso_segment(current, entso_values, int(segment["start"]), int(segment["end"]))
        if candidate is None:
            add_manual_review(
                manual_review, country, year, int(segment["start"]), int(segment["end"]),
                "constant_segment_manual_review", "No reliable ENTSO replacement candidate within +/-72 hours.",
                price_cols, ws, details=f"length={length}; value={segment['value']}",
            )
            continue

        ember_segment = current[int(segment["start"]) : int(segment["end"]) + 1]
        entso_same_or_close = np.nanmean(np.abs(ember_segment - candidate.values)) < 1e-9
        if key in CHECK_ONLY and entso_same_or_close:
            add_manual_review(
                manual_review, country, year, int(segment["start"]), int(segment["end"]),
                "keep_ember_after_check", "ENTSO is effectively identical to EMBER for this segment.",
                price_cols, ws, details=f"length={length}; value={segment['value']}",
            )
            continue

        candidate_constants = find_constant_segments(candidate.values)
        candidate_has_variation = not candidate_constants or _max_segment_len(candidate_constants) < min(length, 24)
        should_replace = length >= 168 or (length >= 24 and candidate_has_variation and candidate.score <= CONTEXT_MAE_THRESHOLD)

        if should_replace:
            method = (
                "replace_constant_segment_from_entso_same_position"
                if candidate.shift == 0
                else "replace_constant_segment_from_entso_shifted"
            )
            current = replace_segment(
                ws, country, year, row, price_cols, current, int(segment["start"]), int(segment["end"]),
                candidate, method, corrections, txt_lines,
                f"EMBER constant segment length={length}; ENTSO candidate reliable",
            )
        else:
            add_manual_review(
                manual_review, country, year, int(segment["start"]), int(segment["end"]),
                "constant_segment_manual_review", "Comparison did not justify automatic replacement.",
                price_cols, ws,
                details=f"length={length}; value={segment['value']}; candidate_shift={candidate.shift}; score={candidate.score}",
            )

    return current


def write_cleaned_workbook(ember_wb, output_file: Path) -> Path:
    output_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        ember_wb.save(output_file)
        return output_file
    except OSError as exc:
        fallback = output_file.with_name(f"{output_file.stem}_updated{output_file.suffix}")
        ember_wb.save(fallback)
        print(f"Could not write {output_file}: {exc}")
        print(f"Saved cleaned workbook to fallback path: {fallback}")
        return fallback


def write_txt_log(txt_lines: list[str], txt_log_file: Path) -> None:
    txt_log_file.parent.mkdir(parents=True, exist_ok=True)
    txt_log_file.write_text("\n".join(txt_lines) + "\n", encoding="utf-8")


def write_excel_log(
    corrections: list[dict[str, Any]],
    manual_review: list[dict[str, Any]],
    quality_rows: list[dict[str, Any]],
    structure_rows: list[dict[str, Any]],
    xlsx_log_file: Path,
) -> None:
    xlsx_log_file.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(xlsx_log_file, engine="openpyxl") as writer:
        pd.DataFrame(corrections).to_excel(writer, sheet_name="corrections", index=False)
        pd.DataFrame(manual_review).to_excel(writer, sheet_name="manual_review", index=False)
        pd.DataFrame(quality_rows).to_excel(writer, sheet_name="quality_before_after", index=False)
        pd.DataFrame(structure_rows).to_excel(writer, sheet_name="file_structure_check", index=False)


def _headers(ws, price_cols: list[int]) -> list[Any]:
    return [ws.cell(1, col).value for col in price_cols]


def _country_order(rows_by_country: dict[str, int]) -> list[str]:
    return [country for country, _ in sorted(rows_by_country.items(), key=lambda item: item[1])]


def main() -> None:
    ember_file, entso_file = find_input_files()
    output_file = Path(OUTPUT_FILE)
    txt_log_file = Path(TXT_LOG_FILE)
    xlsx_log_file = Path(XLSX_LOG_FILE)

    print(f"EMBER file: {ember_file}")
    print(f"ENTSO file: {entso_file}")

    ember_wb, entso_wb = load_workbooks(ember_file, entso_file)
    corrections: list[dict[str, Any]] = []
    manual_review: list[dict[str, Any]] = []
    quality_rows: list[dict[str, Any]] = []
    structure_rows: list[dict[str, Any]] = []
    txt_lines = [
        f"Created: {datetime.now().isoformat(timespec='seconds')}",
        f"EMBER input: {ember_file}",
        f"ENTSO input: {entso_file}",
        "",
    ]
    replaced_country_years: set[tuple[str, int]] = set()

    for year in range(START_YEAR, END_YEAR + 1):
        sheet_name = str(year)
        ember_sheet_ok = sheet_name in ember_wb.sheetnames
        entso_sheet_ok = sheet_name in entso_wb.sheetnames
        if not ember_sheet_ok or not entso_sheet_ok:
            structure_rows.append(
                {
                    "year": year,
                    "ember_sheet_exists": ember_sheet_ok,
                    "entso_sheet_exists": entso_sheet_ok,
                    "status": "missing_sheet",
                }
            )
            continue

        ws_edit = ember_wb[sheet_name]
        ws_entso = entso_wb[sheet_name]
        ws_ember_values = ws_edit
        ember_price_cols = detect_price_data_columns(ws_edit, EMBER_PRICE_ROWS)
        entso_price_cols = detect_price_data_columns(ws_entso, ENTSO_PRICE_ROWS)
        ember_rows, ember_names, ember_order_ok = map_country_rows(ws_ember_values, EMBER_PRICE_ROWS)
        entso_rows, entso_names, entso_order_ok = map_country_rows(ws_entso, ENTSO_PRICE_ROWS)

        structure_rows.append(
            {
                "year": year,
                "ember_sheet_exists": True,
                "entso_sheet_exists": True,
                "ember_price_rows": EMBER_PRICE_ROWS[1] - EMBER_PRICE_ROWS[0] + 1,
                "entso_price_rows": ENTSO_PRICE_ROWS[1] - ENTSO_PRICE_ROWS[0] + 1,
                "ember_price_rows_ok": len(ember_names) == len(COUNTRIES),
                "entso_price_rows_ok": len(entso_names) == len(COUNTRIES),
                "ember_country_order": ",".join(_country_order(ember_rows)),
                "entso_country_order": ",".join(_country_order(entso_rows)),
                "country_order_consistent": _country_order(ember_rows) == _country_order(entso_rows) == COUNTRIES,
                "ember_first_col_order_ok": ember_order_ok,
                "entso_first_col_order_ok": entso_order_ok,
                "ember_hourly_length": len(ember_price_cols),
                "entso_hourly_length": len(entso_price_cols),
                "hourly_length_ok": len(ember_price_cols) == EXPECTED_HOURS and len(entso_price_cols) == EXPECTED_HOURS,
                "status": "ok",
            }
        )

        ember_matrix = extract_price_matrix(ws_ember_values, ember_rows, ember_price_cols)
        entso_matrix = extract_price_matrix(ws_entso, entso_rows, entso_price_cols)
        print(f"\nProcessing {year}: EMBER hours={len(ember_price_cols)}, ENTSO hours={len(entso_price_cols)}")

        for country in COUNTRIES:
            before = ember_matrix[country].copy()
            entso = entso_matrix[country]
            quality_rows.append(quality_metrics(before, country, year, "before"))
            cleaned = clean_country_year(
                ws=ws_edit,
                country=country,
                year=year,
                row=ember_rows[country],
                price_cols=ember_price_cols,
                ember_values=before,
                entso_values=entso,
                corrections=corrections,
                manual_review=manual_review,
                txt_lines=txt_lines,
            )
            quality_rows.append(quality_metrics(cleaned, country, year, "after"))
            if not np.array_equal(np.nan_to_num(before, nan=-999999.0), np.nan_to_num(cleaned, nan=-999999.0)):
                replaced_country_years.add((country, year))

    output_file = write_cleaned_workbook(ember_wb, output_file)
    if manual_review:
        txt_lines.extend(["", "Manual review / unchanged issues:"])
        for record in manual_review:
            txt_lines.append(str(record))
    write_txt_log(txt_lines, txt_log_file)
    write_excel_log(corrections, manual_review, quality_rows, structure_rows, xlsx_log_file)

    before_quality = pd.DataFrame([row for row in quality_rows if row["stage"] == "before"])
    after_quality = pd.DataFrame([row for row in quality_rows if row["stage"] == "after"])
    before_missing = int(before_quality["missing_count"].sum()) if not before_quality.empty else 0
    after_missing = int(after_quality["missing_count"].sum()) if not after_quality.empty else 0
    before_long = int(before_quality["num_constant_segments_len_ge_168"].sum()) if not before_quality.empty else 0
    after_long = int(after_quality["num_constant_segments_len_ge_168"].sum()) if not after_quality.empty else 0
    review_pairs = sorted({(row["country"], row["year"]) for row in manual_review})

    print("\nOutputs")
    print(f"  cleaned workbook: {output_file}")
    print(f"  txt log: {txt_log_file}")
    print(f"  xlsx log: {xlsx_log_file}")
    print("\nActual modified country-years:")
    for country, year in sorted(replaced_country_years, key=lambda item: (item[1], item[0])):
        print(f"  {year} {country}")
    print("\nManual review country-years:")
    for country, year in review_pairs:
        print(f"  {year} {country}")
    print("\nQuality change")
    print(f"  missing_count: {before_missing} -> {after_missing}")
    print(f"  constant_segments_len_ge_168: {before_long} -> {after_long}")

    entso_wb.close()


if __name__ == "__main__":
    main()
