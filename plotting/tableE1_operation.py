"""Table E1: cross-market operational mechanisms at the hybrid design C_h* (formatted xlsx).

Per market: PSH pumping and generation prices, efficiency-adjusted spread, export capture prices of
the same-capacity wind-PV-only reference and of the hybrid, the export price premium and the
curtailment reduction. Market values are ratios of six-year totals (energy-weighted, as in Fig. 9); cross-market means and statistics give each market equal weight.

Data: results/05_mechanism.xlsx (summary). Output: figures/tableE1_operation.xlsx.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd   # noqa: E402
from openpyxl import Workbook   # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side   # noqa: E402
from openpyxl.utils import get_column_letter   # noqa: E402
from openpyxl.worksheet.page import PageMargins   # noqa: E402

from core import config   # noqa: E402
from plotting import common   # noqa: E402

OUTPUT = common.FIGURES_DIR / "tableE1_operation.xlsx"
# Styling: export_table_E1_workbook.py:22-104
INK, NAVY, PALE, LINE = "202B36", "263E55", "EDF2F6", "C5CDD5"
NUM = "0.00"
HEADERS = [
    "Country", "Abbreviation", "Mean PSH pumping purchase price (EUR/MWh)",
    "Mean PSH generation capture price (EUR/MWh)",
    "Mean efficiency-adjusted spread (EUR/MWh)",
    "Mean same-capacity wind–PV-only export capture price (EUR/MWh)",
    "Mean wind–PV–PSH export capture price (EUR/MWh)",
    "Export capture-price premium (EUR/MWh)",
    "Mean curtailment reduction (percentage points)",
]
SHORT_HEADERS = ["Country", "Code", "PSH pumping price\n(EUR/MWh)", "PSH generation price\n(EUR/MWh)",
                 "Efficiency-\nadjusted spread\n(EUR/MWh)", "Same-capacity wind–PV-only\nexport price (EUR/MWh)",
                 "Wind–PV–PSH export price\n(EUR/MWh)", "Export price premium\n(EUR/MWh)", "Curtailment reduction\n(pp)"]
STATISTICS = [("Efficiency-adjusted spread", 4, "EUR/MWh"), ("Export capture-price premium", 7, "EUR/MWh"),
              ("Curtailment reduction", 8, "pp")]
NOTES = [
    "1. Pumping price is weighted by total pumping energy, including grid purchases and on-site VRE pumping.",
    "2. Efficiency-adjusted spread = (Σ p × PSH generation − Σ p × PSH pumping) / Σ PSH generation; with annual storage",
    "   cycles (reservoir full at the start and end of each year) this equals generation price − pumping price / η_rt (η_rt = 0.75).",
    "3. The same-capacity wind–PV-only reference keeps the optimized wind/PV capacities and the 1 MW export connection. Export occurs at p ≥ 0.",
    "4. Market values are ratios of 2019–2024 totals (energy-weighted), as in Fig. 9.",
    "5. Export premium = hybrid − reference export price. Curtailment reduction = reference − hybrid curtailment rate, in percentage points.",
    "   The final row gives each market equal weight. PSH, pumped-storage hydropower. VRE, variable renewable energy.",
]
METHODS = [
    ["Scope", "28 optimized wind–PV–PSH designs C_h* behind the existing PSH connection; dispatch 2019–2024 with annual storage cycles."],
    ["Time aggregation", "Each market value is a ratio of six-year totals (numerator and denominator summed over 2019–2024), i.e. energy-weighted. Cross-market statistics give each market equal weight."],
    ["Pumping purchase price", "Σ(p_t Pp_t Δt) / Σ(Pp_t Δt). Pp is total PSH pumping, including on-site VRE pumping; a market-price-weighted pumping valuation, not a grid-import-only cash price."],
    ["Generation capture price", "Σ(p_t Pg_t Δt) / Σ(Pg_t Δt), using total PSH generation."],
    ["Efficiency-adjusted spread", "[Σ(p_t Pg_t Δt) − Σ(p_t Pp_t Δt)] / Σ(Pg_t Δt)."],
    ["Export capture price", "Σ(p_t Export_t Δt) / Σ(Export_t Δt), separately for the same-capacity wind–PV-only reference and the wind–PV–PSH system (gross export value, pumping cost excluded)."],
    ["Export capture-price premium", "Wind–PV–PSH export capture price minus same-capacity wind–PV-only export capture price."],
    ["Curtailment reduction", "100 × (reference curtailed − hybrid curtailed) / available wind/PV energy, in percentage points (six-year totals)."],
    ["Reference rule", "Same market-specific capacities C_h* and hourly availability, no PSH, no reoptimization. Export = min(available VRE, 1 MW) when price ≥ 0, else 0. Curtailment = availability − export."],
    ["Source", "results/05_mechanism.xlsx, sheet summary (run/05_mechanism.py). Annual values are in its sheet annual."],
]


def load():
    """Market rows: [name, code, 7 indicators] in config order."""
    s = common.read_result("05_mechanism", "summary").set_index("market").reindex(config.MARKETS)
    t = pd.DataFrame({
        "pump": s.psh_pumping_price_hybrid, "gen": s.psh_generation_price_hybrid, "spread": s.psh_captured_spread_hybrid,
        "ref": s.export_capture_price_ref, "hyb": s.export_capture_price_hybrid})
    t["premium"] = t.hyb - t.ref
    t["curt_pp"] = 100 * (s.curtailment_rate_ref - s.curtailment_rate_hybrid)
    return [[config.MARKET_NAMES[m], m, *map(float, t.loc[m])] for m in config.MARKETS]


def _write(ws, start, rows):
    for i, values in enumerate(rows, start):
        for j, value in enumerate(values, 1):
            cell = ws.cell(i, j, value)
            cell.font = Font(name="Arial", size=10, color=INK)
            cell.alignment = Alignment(vertical="center", horizontal="right" if isinstance(value, (int, float)) else "left")
        ws.row_dimensions[i].height = 22


def _base(ws, widths):
    ws.sheet_view.showGridLines = False
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A3
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins = PageMargins(left=.3, right=.3, top=.4, bottom=.4, header=.15, footer=.15)
    for col, width in widths.items():
        ws.column_dimensions[col].width = width
    ws.sheet_view.zoomScale = 85


def _header(ws, row, first, last, height=70):
    ws.row_dimensions[row].height = height
    for cells in ws.iter_rows(min_row=row, max_row=row, min_col=first, max_col=last):
        for cell in cells:
            cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor=NAVY)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = Border(right=Side(style="thin", color="FFFFFF"), bottom=Side(style="thin", color=NAVY))


def _title(ws, text, last):
    ws["A2"] = text
    ws["A2"].font = Font(name="Arial", size=14, bold=True, color=NAVY)
    ws["A2"].alignment = Alignment(vertical="center")
    ws.row_dimensions[2].height = 28
    for row in ws.iter_rows(min_row=2, max_row=2, max_col=last):
        for cell in row:
            cell.border = Border(bottom=Side(style="thin", color=NAVY))


def _band(ws, start, end, last):
    for row in ws.iter_rows(min_row=start, max_row=end, max_col=last):
        if (row[0].row - start) % 2:
            for cell in row:
                cell.fill = PatternFill("solid", fgColor="F5F7F9")
    for cell in ws[end][:last]:
        cell.border = Border(bottom=Side(style="thin", color=LINE))


def _note_lines(ws, start, lines):
    ws.cell(start, 1, "Notes").font = Font(name="Arial", size=10, bold=True, color=INK)
    ws.row_dimensions[start].height = 22
    for row, text in enumerate(lines, start + 1):
        ws.cell(row, 1, text).font = Font(name="Arial", size=10, color="465361")
        ws.cell(row, 1).alignment = Alignment(vertical="center", wrap_text=False)
        ws.row_dimensions[row].height = 20


def statistics(rows):
    out = []
    for label, col, unit in STATISTICS:
        values = pd.Series([r[col] for r in rows], index=[r[0] for r in rows])
        out.append([label, unit, values.mean(), values.median(), values.min(),
                    ", ".join(values.index[values == values.min()]), values.max(),
                    ", ".join(values.index[values == values.max()])])
    return out


def write(rows, path=OUTPUT):
    n = len(rows)
    wb = Workbook()
    wb.remove(wb.active)
    market, stats, manuscript, methods = [wb.create_sheet(s) for s in
                                          ("market_level_table", "summary_statistics", "manuscript_ready", "methods")]
    wb.properties.title = "Table E1. Cross-market operational mechanisms"
    for ws in (market, stats, manuscript):
        ws.sheet_properties.tabColor = NAVY
    methods.sheet_properties.tabColor = "8A98A5"

    last = n + 1
    _base(market, {"A": 22, "B": 13, **{get_column_letter(c): 23 for c in range(3, 10)}})
    _write(market, 1, [HEADERS] + rows)
    _header(market, 1, 1, 9, 88)
    _band(market, 2, last, 9)
    for row in market.iter_rows(min_row=2, max_row=last, min_col=3, max_col=9):
        for cell in row:
            cell.number_format = NUM
    market.freeze_panes = "C2"
    market.auto_filter.ref = f"A1:I{last}"
    market.print_title_rows = "1:1"
    market.print_area = f"A1:I{last}"

    _base(stats, {"A": 36, "B": 16, "C": 14, "D": 14, "E": 14, "F": 22, "G": 14, "H": 22})
    _title(stats, "Cross-market summary statistics", 8)
    _write(stats, 3, [[f"Unweighted statistics across {n} market-level values, 2019–2024"]])
    stats["A3"].font = Font(name="Arial", size=10, italic=True, color=INK)
    _write(stats, 5, [["Indicator", "Unit", "Mean", "Median", "Minimum", "Country at minimum", "Maximum",
                       "Country at maximum"]] + statistics(rows))
    _header(stats, 5, 1, 8, 43)
    _band(stats, 6, 8, 8)
    for r in range(6, 9):
        for c in (3, 4, 5, 7):
            stats.cell(r, c).number_format = NUM
    _note_lines(stats, 10, ["Each market has equal weight. Country labels identify extrema before rounding.",
                            "Exact ties are listed together. pp = percentage points."])
    stats.print_area = "A1:H13"

    _base(manuscript, {"A": 22, "B": 9, **{get_column_letter(c): 18 for c in range(3, 10)}})
    manuscript.page_setup.fitToHeight = 1
    _title(manuscript, "Table E1. Cross-market operational mechanisms", 9)
    _write(manuscript, 3, [["Optimized wind–PV–PSH designs behind the existing PSH connection, 2019–2024."]])
    manuscript["A3"].font = Font(name="Arial", size=10, italic=True, color=INK)
    _write(manuscript, 5, [SHORT_HEADERS] + rows)
    _header(manuscript, 5, 1, 9, 76)
    mean_row = 6 + n
    _band(manuscript, 6, mean_row - 1, 9)
    means = [sum(r[j] for r in rows) / n for j in range(2, 9)]
    _write(manuscript, mean_row, [["Mean across markets", None] + means])
    manuscript.merge_cells(f"A{mean_row}:B{mean_row}")
    for row in manuscript.iter_rows(min_row=6, max_row=mean_row, min_col=3, max_col=9):
        for cell in row:
            cell.number_format = NUM
    for cell in manuscript[mean_row][:9]:
        cell.font = Font(name="Arial", size=10, bold=True, color=INK)
        cell.fill = PatternFill("solid", fgColor=PALE)
        cell.border = Border(top=Side(style="thin", color=NAVY), bottom=Side(style="double", color=NAVY))
    manuscript.row_dimensions[mean_row].height = 26
    _note_lines(manuscript, mean_row + 2, NOTES)
    manuscript.freeze_panes = "C6"
    manuscript.print_title_rows = "1:5"
    manuscript.print_area = f"A1:I{mean_row + 2 + len(NOTES)}"

    _base(methods, {"A": 34, "B": 120})
    _title(methods, "Definitions and source", 2)
    _write(methods, 4, [["Topic", "Definition"]] + METHODS)
    _header(methods, 4, 1, 2, 27)
    for r, (_, text) in enumerate(METHODS, 5):
        for cell in methods[r][:2]:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        methods.row_dimensions[r].height = max(22, -(-len(text) // 118) * 15 + 8)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path, means


def main():
    rows = load()
    path, means = write(rows)
    print(f"{path}: {len(rows)} markets")
    print("means:", ", ".join(f"{h.split(' (')[0]} {v:.2f}" for h, v in zip(HEADERS[2:], means)))


if __name__ == "__main__":
    main()
