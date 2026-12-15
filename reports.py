"""Downloadable reports for the current case: Excel (all tables) and a short PDF."""
from dataclasses import asdict
from datetime import date
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from results import table_strings

TABLE_ORDER = ["capital", "projection", "cashflow", "balance", "structures", "break", "sensitivity"]
SHEET_NAMES = {"capital": "Capital and VaR", "projection": "Projection", "cashflow": "Cash flow",
               "balance": "Balance sheet", "structures": "Reinsurance options", "break": "Break points",
               "sensitivity": "Sensitivity"}
NUMFMT = {"money": "#,##0", "pct": "0%", "prob": "0.0%", "usd": "#,##0", "num": "#,##0.00"}
HEAD = Font(bold=True, color="FFFFFF")
FILL = PatternFill("solid", fgColor="101418")


def excel_report(company, case_line, years, answers, tables, fmt, params):
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append([f"{company} solvency stress test"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Case: {case_line}"])
    ws.append([f"Prepared {date.today():%d %b %Y}. Amounts in {fmt.unit} unless stated."])
    ws.append([])
    for a in answers:
        ws.append([a["question"]])
        ws.cell(ws.max_row, 1).font = Font(bold=True, size=12)
        ws.append([a["headline"]])
        ws.cell(ws.max_row, 1).font = Font(bold=True, color="E5533D" if a["tone"] == "bad" else "101418")
        ws.append([a["text"]])
        ws.cell(ws.max_row, 1).alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[ws.max_row].height = 15 * (1 + len(a["text"]) // 120)
        ws.append([])
    ws.column_dimensions["A"].width = 130

    for key in TABLE_ORDER:
        t = tables[key]
        sh = wb.create_sheet(SHEET_NAMES[key])
        sh.append([t["title"] + (f" ({fmt.unit})" if key not in ("break",) else "")])
        sh["A1"].font = Font(bold=True, size=12)
        sh.append([""] + list(t["columns"]))
        for c in sh[2]:
            c.font, c.fill = HEAD, FILL
        for lab, vals, kind in t["rows"]:
            kinds = kind if isinstance(kind, list) else [kind] * len(vals)
            row = [lab]
            for v, k in zip(vals, kinds):
                row.append(None if v is None else (fmt.k(v) if k == "money" else v))
            sh.append(row)
            for j, k in enumerate(kinds, start=2):
                sh.cell(sh.max_row, j).number_format = NUMFMT.get(k, "General")
        sh.column_dimensions["A"].width = 58
        for col in "BCDEFGH":
            sh.column_dimensions[col].width = 16
        sh.freeze_panes = "B3"

    sh = wb.create_sheet("Assumptions")
    sh.append(["Input", "Value"])
    for c in sh[1]:
        c.font, c.fill = HEAD, FILL
    for k, v in params.items():
        if k == "reg":
            sh.append(["Opening position", "Uploaded template" if v else "Built-in Emeritus 31 Dec 2025"])
        elif k == "layers":
            for i, (a, l, r) in enumerate(v, 1):
                sh.append([f"Layer {i}: attachment / limit (US$) / rate", f"{a:,.0f} / {l:,.0f} / {r:.4%}"])
        else:
            sh.append([k, v if isinstance(v, (int, float, str, bool)) else str(v)])
    sh.column_dimensions["A"].width = 44
    sh.column_dimensions["B"].width = 40
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _clean(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def pdf_report(company, case_line, years, answers, tables, fmt):
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                            bottomMargin=14 * mm, title=f"{company} solvency stress test")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=17, leading=21, alignment=0, spaceAfter=2)
    small = ParagraphStyle("small", parent=ss["Normal"], fontSize=8.5, leading=11, textColor=colors.HexColor("#5b6670"))
    q = ParagraphStyle("q", parent=ss["Normal"], fontSize=10, leading=13, fontName="Helvetica-Bold", spaceBefore=6)
    hl = ParagraphStyle("hl", parent=ss["Normal"], fontSize=13, leading=16, fontName="Helvetica-Bold")
    body = ParagraphStyle("body", parent=ss["Normal"], fontSize=9, leading=12)
    story = [Paragraph(_clean(f"{company} solvency stress test"), h1),
             Paragraph(_clean(f"Case: {case_line}. Prepared {date.today():%d %b %Y}. Amounts in {fmt.unit} unless stated."), small),
             Spacer(1, 4)]
    for a in answers:
        colour = "#e5533d" if a["tone"] == "bad" else "#101418"
        story.append(KeepTogether([
            Paragraph(_clean(a["question"]), q),
            Paragraph(f'<font color="{colour}">{_clean(a["headline"])}</font>', hl),
            Paragraph(_clean(a["text"]), body)]))
    t = dict(tables["capital"])
    keep = ("PCT (IRC", "Net admissible assets, expected", "PCT cover, expected", "PCT cover, 1-in-200", "P(cover below 1",
            "at 1-in-200", "SCR:", "TVaR 99.5% of NAA")
    t["rows"] = [r for r in t["rows"] if any(r[0].startswith(k) or k in r[0] for k in keep)]
    rows = [[""] + list(t["columns"])] + table_strings(t, fmt)
    tbl = Table(rows, colWidths=[86 * mm] + [30 * mm] * len(t["columns"]), repeatRows=1)
    tbl.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8),
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#101418")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#e2e6ea")),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story += [Spacer(1, 8), Paragraph(_clean(f"Key figures by year ({fmt.unit})"), q), Spacer(1, 3), tbl,
              Spacer(1, 6), Paragraph("SCR here is a model-based 1-in-200 one-year measure, not a Botswana regulatory figure. "
                                      "The full tables are in the Excel report.", small)]
    doc.build(story)
    return buf.getvalue()


def params_dict(p):
    d = asdict(p)
    return d
