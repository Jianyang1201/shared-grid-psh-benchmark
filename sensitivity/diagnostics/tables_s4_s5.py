"""Retention and gain G for the rolling-horizon and daily-cyclic experiments (Supplementary Table S7).

Table S7 combines the two tables written here, which were Tables S4 and S5 in the first revision; the file names
and the captions in the Word output keep those numbers.

Reads only existing results (no optimisation):
  results/rolling_horizon.xlsx, sheet summary   S0, S1, S2, S3: six-year means of pi_PSH, NAB_h(C_h*), NAB_v(C_v*)
  results/daily_cyclic_soc.xlsx, sheet summary  S0-D: six-year means pi_psh_s0d, nab_hybrid_s0d
                                     sheet market_year  optimal L / E_max per market-year
Retention = six-year mean under Sk / six-year mean under S0 (as in both scripts).
G_Sk = NAB_h^Sk - max(pi_PSH^Sk, NAB_v); NAB_v has no storage and is the same in every experiment.

Output (results/tables/): table_S4_retention.csv, table_S5_G.csv, Tables_S4_S5.docx (needs python-docx),
and the key numbers printed to stdout.
Usage: python sensitivity/diagnostics/tables_s4_s5.py [--no-docx]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np   # noqa: E402
import pandas as pd   # noqa: E402

from core import config   # noqa: E402

OUT = config.RESULTS_DIR / "tables"
EXP = ("S0", "S0-D", "S1", "S2", "S3")
RET = EXP[1:]


def load():
    """Wide table, one row per market (config.MARKETS order), money in kEUR/yr."""
    rh = pd.read_excel(config.RESULTS_DIR / "rolling_horizon.xlsx", sheet_name="summary")
    dc = pd.read_excel(config.RESULTS_DIR / "daily_cyclic_soc.xlsx", sheet_name="summary").set_index("market")
    w = pd.DataFrame(index=pd.Index(config.MARKETS, name="market"))
    for e in ("S0", "S1", "S2", "S3"):
        g = rh[rh.experiment == e].set_index("market")
        w[f"pi_{e}"], w[f"nab_{e}"] = g.pi_psh / 1000, g.nab_hybrid / 1000
    w["nab_v"] = rh[rh.experiment == "S0"].set_index("market").nab_vre_only / 1000
    w["pi_S0-D"], w["nab_S0-D"] = dc.pi_psh_s0d / 1000, dc.nab_hybrid_s0d / 1000
    # the S0 values used by daily_cyclic_soc.py must be the same as in rolling_horizon.xlsx
    assert np.allclose(dc.pi_psh_s0 / 1000, w.pi_S0) and np.allclose(dc.nab_hybrid_s0 / 1000, w.nab_S0)
    assert np.allclose(dc.nab_vre_only / 1000, w.nab_v)
    for e in RET:
        w[f"ret_pi_{e}"] = w[f"pi_{e}"] / w.pi_S0
        w[f"ret_nab_{e}"] = w[f"nab_{e}"] / w.nab_S0
    for e in EXP:
        w[f"G_{e}"] = w[f"nab_{e}"] - np.maximum(w[f"pi_{e}"], w.nab_v)
    return w


def table_s4(w):
    rows = []
    for m, r in w.iterrows():
        rows.append([m, f"{r.pi_S0:.1f}"] + [f"{r[f'ret_pi_{e}']:.2f}" for e in RET]
                    + [f"{r.nab_S0:.1f}"] + [f"{r[f'ret_nab_{e}']:.2f}" for e in RET])
    rows.append(["Median", ""] + [f"{w[f'ret_pi_{e}'].median():.2f}" for e in RET]
                + [""] + [f"{w[f'ret_nab_{e}'].median():.2f}" for e in RET])
    cols = (["Market", "Standalone: Pi_PSH S0 (kEUR/yr)"] + [f"Standalone: {e}" for e in RET]
            + ["Hybrid: NAB_h S0 (kEUR/yr)"] + [f"Hybrid: {e}" for e in RET])
    return pd.DataFrame(rows, columns=cols)


def table_s5(w):
    rows = [[m] + [f"{r[f'G_{e}']:.1f}" for e in EXP] for m, r in w.iterrows()]
    rows.append(["Mean"] + [f"{w[f'G_{e}'].mean():.1f}" for e in EXP])
    rows.append(["Minimum"] + [f"{w[f'G_{e}'].min():.1f} ({w[f'G_{e}'].idxmin()})" for e in EXP])
    rows.append(["Markets with G > 0"] + [f"{int((w[f'G_{e}'] > 0).sum())}/{len(w)}" for e in EXP])
    return pd.DataFrame(rows, columns=["Market"] + [f"G {e} (kEUR/yr)" for e in EXP])


# ---------------------------------------------------------------- docx (three-line tables)
def _docx():
    import docx   # noqa: F401  (python-docx)
    from docx.enum.section import WD_ORIENT
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt
    return docx, WD_ORIENT, WD_TABLE_ALIGNMENT, WD_ALIGN_PARAGRAPH, OxmlElement, qn, Cm, Pt


def write_docx(s4, s5, path, header_pt=9, body_pt=8):
    docx, WD_ORIENT, WD_TABLE_ALIGNMENT, WD_ALIGN_PARAGRAPH, OxmlElement, qn, Cm, Pt = _docx()
    doc = docx.Document()
    st = doc.styles["Normal"]
    st.font.name = "Times New Roman"
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    st.font.size = Pt(body_pt)
    sec = doc.sections[0]
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = sec.page_height, sec.page_width
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Cm(2.0))

    def run(p, text, size, bold=False, italic=False, sub=False, sup=False):
        r = p.add_run(text)
        r.font.name, r.font.size, r.bold, r.italic = "Times New Roman", Pt(size), bold, italic
        r._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        r.font.subscript, r.font.superscript = sub, sup
        return r

    def rich(p, parts, size, bold=False):
        """parts: str or list of (text, kind) with kind in '', 'i', 'sub', 'sup', 'isub'."""
        for text, kind in ([(parts, "")] if isinstance(parts, str) else parts):
            run(p, text, size, bold=bold, italic="i" in kind, sub="sub" in kind, sup="sup" in kind)

    def border(cell, **edges):
        tcPr = cell._tc.get_or_add_tcPr()
        b = tcPr.find(qn("w:tcBorders"))
        if b is None:
            b = OxmlElement("w:tcBorders")
            tcPr.append(b)
        for edge, sz in edges.items():
            e = OxmlElement(f"w:{edge}")
            e.set(qn("w:val"), "single")
            e.set(qn("w:sz"), str(sz))
            e.set(qn("w:space"), "0")
            e.set(qn("w:color"), "000000")
            b.append(e)

    def no_borders(table):
        tblPr = table._tbl.tblPr
        b = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            e = OxmlElement(f"w:{edge}")
            e.set(qn("w:val"), "nil")
            b.append(e)
        tblPr.append(b)

    def caption(parts):
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(3)
        rich(p, parts, header_pt + 1)

    def note(parts):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(3)
        rich(p, parts, body_pt)

    def table(header_rows, body, widths, group_rule_cells=(), bold_last=0):
        n_rows, n_cols = len(header_rows) + len(body), len(widths)
        t = doc.add_table(rows=n_rows, cols=n_cols)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        no_borders(t)
        for i, hr in enumerate(header_rows):
            j = 0
            for text, span in hr:
                cell = t.cell(i, j)
                if span > 1:
                    cell = cell.merge(t.cell(i, j + span - 1))
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER
                rich(p, text, header_pt, bold=False)
                j += span
        for i, row in enumerate(body, start=len(header_rows)):
            for j, text in enumerate(row):
                p = t.cell(i, j).paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT if j == 0 else WD_ALIGN_PARAGRAPH.CENTER
                rich(p, "−" + text[1:] if text[:1] == "-" else text, body_pt)   # typographic minus
        for row in t.rows:
            for j, cell in enumerate(row.cells):
                cell.width = Cm(widths[j])
                for p in cell.paragraphs:
                    p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(0.5)
        last_header = len(header_rows) - 1
        for j in range(n_cols):
            border(t.cell(0, j), top=12)                          # top rule 1.5 pt
            border(t.cell(last_header, j), bottom=6)              # header rule 0.75 pt
            border(t.cell(n_rows - 1, j), bottom=12)              # bottom rule 1.5 pt
        for j in group_rule_cells:                                # thin rule under the group labels
            border(t.cell(0, j), bottom=4)
        if bold_last:                                             # thin rule above the summary rows
            for j in range(n_cols):
                border(t.cell(n_rows - bold_last, j), top=4)
        return t

    PI = [("Π̄", ""), ("PSH", "sup")]          # upright, as in Fig. 3 and Fig. 7
    NAB = [("NAB", ""), ("h", "isub")]

    # ---- retention (Table S7)
    caption([("Table S4. ", ""), ("Retention of the standalone PSH profit ", ""), *PI,
             (" and of the hybrid net annualized benefit ", ""), *NAB,
             (" under daily-cyclic and rolling-horizon operation, relative to annual perfect foresight (S0); "
              "2019–2024 means.", "")])
    hdr1 = [("Market", 1), ([("Standalone PSH, ", ""), *PI], 5), ([("Wind–PV behind existing PSH, ", ""), *NAB], 5)]
    hdr2 = [("", 1), ("S0 (kEUR/yr)", 1), ("S0-D", 1), ("S1", 1), ("S2", 1), ("S3", 1),
            ("S0 (kEUR/yr)", 1), ("S0-D", 1), ("S1", 1), ("S2", 1), ("S3", 1)]
    t = table([hdr1, hdr2], s4.values.tolist(), [1.4] + [1.9, 1.3, 1.3, 1.3, 1.3] * 2,
              group_rule_cells=range(1, 11), bold_last=1)
    note([("S0: annual perfect foresight (main results). S0-D: perfect foresight with a daily storage cycle, the "
           "level at every midnight equal to one free level ", ""), ("L", "i"),
          (" per market-year. S1: each day optimised separately with actual prices, midnight level 0.5 ", ""),
          ("E", "i"), ("max", "sub"), (". S2: 48 h rolling window with actual prices, first 24 h executed. "
           "S3: as S2 with naive price forecasts. S0 columns are six-year means in kEUR/yr; the other columns are "
           "the ratio of the six-year mean under that experiment to the S0 value. Hybrid at fixed ", ""),
          ("C", "i"), ("h", "isub"), ("*", "sup"), (". Median row: medians over the 28 markets.", "")])
    doc.add_page_break()

    # ---- G (Table S7)
    caption([("Table S5. ", ""), ("Gain over the best alternative use of the connection, ", ""), ("G", "i"),
             (" = ", ""), *NAB, (" − max(", ""), *PI, (", NAB", ""), ("v", "isub"),
             ("), by operating experiment (kEUR/yr, 2019–2024 means).", "")])
    hdr = [("Market", 1)] + [(e, 1) for e in EXP]
    table([hdr], s5.values.tolist(), [3.2] + [2.2] * 5, bold_last=3)
    note([*PI, (" and ", ""), *NAB, (" are taken from the same experiment; NAB", ""), ("v", "isub"),
          (" (wind–PV only at ", ""), ("C", "i"), ("v", "isub"), ("*", "sup"),
          (") has no storage and is the same in every experiment.", "")])
    doc.save(path)


def numbers(w):
    """Values for the consistency checks in rolling_check_report.md."""
    out = {}
    for case, key in (("standalone", "pi"), ("hybrid", "nab")):
        for e in RET:
            c = w[f"ret_{key}_{e}"]
            out[f"ret {case} {e}"] = (round(c.median(), 3), round(c.min(), 3), c.idxmin(), round(c.max(), 3), c.idxmax())
    for e in EXP:
        g = w[f"G_{e}"]
        out[f"G {e}"] = (round(g.mean(), 2), round(g.min(), 2), g.idxmin(), int((g > 0).sum()))
    out["S0-D minus S1 retention, standalone median"] = round((w["ret_pi_S0-D"] - w.ret_pi_S1).median(), 4)
    out["S0-D minus S1 retention, hybrid median"] = round((w["ret_nab_S0-D"] - w.ret_nab_S1).median(), 4)
    my = pd.read_excel(config.RESULTS_DIR / "daily_cyclic_soc.xlsx", sheet_name="market_year")
    for case in ("standalone", "hybrid"):
        lf = my[f"level_frac_{case}"]
        out[f"L/E_max {case} (market-years)"] = (round(lf.median(), 3), round(lf.min(), 3), round(lf.max(), 3))
        out[f"L/E_max {case} (median of market six-year means)"] = round(
            my.groupby("market")[f"level_frac_{case}"].mean().median(), 3)
    s3 = w.pi_S3 < w.nab_v
    out["S3 pi_PSH < NAB_v"] = f"{int(s3.sum())}/{len(w)}; exceptions: {','.join(w.index[~s3]) or 'none'}"
    out["SE S0/S0-D/S1/S2/S3 pi_PSH vs NAB_v"] = [(e, round(w.loc['SE', f'pi_{e}'], 1), round(w.loc['SE', 'nab_v'], 1))
                                                   for e in EXP]
    return out


def main():
    w = load()
    s4, s5 = table_s4(w), table_s5(w)
    OUT.mkdir(parents=True, exist_ok=True)
    s4.to_csv(OUT / "table_S4_retention.csv", index=False, encoding="utf-8-sig")
    s5.to_csv(OUT / "table_S5_G.csv", index=False, encoding="utf-8-sig")
    if "--no-docx" not in sys.argv:
        write_docx(s4, s5, OUT / "Tables_S4_S5.docx")
    for k, v in numbers(w).items():
        print(f"{k}: {v}")
    return w


if __name__ == "__main__":
    main()
