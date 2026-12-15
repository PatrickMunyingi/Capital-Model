"""Excel template for the opening position: P&L, balance sheet and GR1 figures.

make_template() writes the template (pre-filled with the built-in Emeritus 2025
figures). read_template() reads a filled-in copy back and returns the opening
position the model uses, with any errors and warnings.
"""
from io import BytesIO
import math

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from model import REG

# (sheet, key, label, default, note, required)
FIELDS = [
    ("About", "company", "Company name", "Emeritus Reinsurance Botswana", "Shown at the top of the app.", True),
    ("About", "year_end", "Financial year end (year)", 2025, "The projection runs for the three years after this.", True),

    ("P&L", "GWP0", "Gross written premium", REG["GWP0"], "Year just ended.", True),
    ("P&L", "NWP0", "Net written premium", REG["NWP0"], "After proportional reinsurance, before XoL.", True),
    ("P&L", "NEP0", "Net earned premium", REG["NEP0"], "", True),
    ("P&L", "UPRg0", "Unearned premium reserve used to earn premium", REG["UPRg0"],
     "The year-end UPR in the premium earning calculation (GR1 Statement 2.1). If you only have one UPR figure, use the balance sheet UPR.", True),
    ("P&L", "CLM", "Net claims incurred", 22007, "Includes large losses retained in the year.", True),
    ("P&L", "LRo", "Loss ratio to project (optional)", REG["LR"],
     "Leave blank to use net claims / net earned premium. The built-in 37.77% is the class-weighted ratio from the workbook.", False),
    ("P&L", "COMM", "Commission (net)", 17340, "Projected as a % of net written premium.", True),
    ("P&L", "EXP0", "Management expenses", REG["EXP0"], "Grows with inflation and with volume (elasticity 0.5).", True),
    ("P&L", "subPr", "Share of subsidiaries' profit", REG["subPr"], "Added to equity and to subsidiary value each year; not cash.", True),

    ("Balance sheet", "cash", "Cash and deposits", REG["cash"], "", True),
    ("Balance sheet", "admD", "Premium debtors, admissible", REG["admD"], "Debtors the regulator admits (usually under 90 days).", True),
    ("Balance sheet", "inD", "Premium debtors, inadmissible", REG["inD"], "Aged debtors not admitted for solvency.", True),
    ("Balance sheet", "rec", "Reinsurers' share of technical provisions", REG["rec"], "", True),
    ("Balance sheet", "oth", "Other assets", REG["oth"], "Held flat in the projection.", True),
    ("Balance sheet", "ico", "Intercompany balances", REG["ico"], "Held flat.", True),
    ("Balance sheet", "eqp", "Property and equipment", REG["eqp"], "Held flat.", True),
    ("Balance sheet", "sub", "Investment in subsidiaries", REG["sub"], "", True),
    ("Balance sheet", "zep", "Other strategic investments (e.g. ZEP-Re)", REG["zep"], "Not admitted for solvency in the built-in case.", True),
    ("Balance sheet", "UPR", "Unearned premium reserve", REG["UPR"], "Liability side, as on the balance sheet.", True),
    ("Balance sheet", "OCR", "Outstanding claims and IBNR", REG["OCR"], "", True),
    ("Balance sheet", "due", "Due to reinsurers", REG["due"], "", True),
    ("Balance sheet", "pay", "Other payables", REG["pay"], "Held flat.", True),

    ("Regulatory (GR1)", "recA", "Admitted reinsurers' share of technical provisions", 13392, "Amount admitted in the solvency return.", True),
    ("Regulatory (GR1)", "othA", "Admitted other assets", 145, "", True),
    ("Regulatory (GR1)", "icoA", "Admitted intercompany balances", 45.65, "", True),
    ("Regulatory (GR1)", "subAdm", "Share of subsidiaries admitted", REG["subAdm"], "As a fraction, e.g. 0.30 for 30%.", True),
    ("Regulatory (GR1)", "ADJ", "Other admissibility adjustment", REG["ADJ"], "Negative reduces admissible assets.", True),
    ("Regulatory (GR1)", "IRC0", "Insurance risk capital, next year", REG["IRC0"],
     "IRC for the first projection year at plan volume; scaled with NWP after that.", True),
    ("Regulatory (GR1)", "MER0", "Maximum event retention, year just ended", REG["MER0"], "", True),
    ("Regulatory (GR1)", "MERo", "MER other components", REG["MERo"],
     "MER less the net retention in local currency. The app adds the chosen retention back.", True),
    ("Regulatory (GR1)", "FLOOR", "Minimum PCT", REG["FLOOR"], "", True),
    ("Regulatory (GR1)", "MINC", "Minimum PCT cover", REG["MINC"], "As a fraction, e.g. 1.25.", True),
    ("Regulatory (GR1)", "mO", "Market risk charge on non-cash assets", REG["mO"], "As a fraction, e.g. 0.35.", True),
    ("Regulatory (GR1)", "mC", "Market risk charge on cash", REG["mC"], "", True),
    ("Regulatory (GR1)", "coverRep", "PCT cover reported (optional, check only)", 1.662,
     "If filled in, the app warns when its own year-end cover differs by more than 1 point.", False),
]
LABELS = {f[1]: f[2] for f in FIELDS}
SHEETS = ["About", "P&L", "Balance sheet", "Regulatory (GR1)"]
HEAD = Font(bold=True, color="FFFFFF")
FILL = PatternFill("solid", fgColor="101418")
INPUT = PatternFill("solid", fgColor="FFF4C2")


def make_template():
    wb = Workbook()
    wb.remove(wb.active)
    for name in SHEETS:
        ws = wb.create_sheet(name)
        ws.append(["Key", "Item", "Value" if name == "About" else "Amount (local currency '000)", "Notes"])
        for c in ws[1]:
            c.font, c.fill = HEAD, FILL
        for sheet, key, label, default, note, req in FIELDS:
            if sheet != name:
                continue
            ws.append([key, label, default, note])
            ws.cell(ws.max_row, 3).fill = INPUT
            if isinstance(default, (int, float)) and name != "About":
                ws.cell(ws.max_row, 3).number_format = "#,##0.00" if abs(default) < 10 else "#,##0"
        ws.column_dimensions["A"].hidden = True
        ws.column_dimensions["B"].width = 52
        ws.column_dimensions["C"].width = 26
        ws.column_dimensions["D"].width = 90
        for row in ws.iter_rows(min_row=2):
            row[3].alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "B2"
        if name != "About":
            dv = DataValidation(type="decimal", operator="between", formula1=-1e12, formula2=1e12, allow_blank=True)
            dv.error = "Enter a number."
            ws.add_data_validation(dv)
            dv.add(f"C2:C{ws.max_row}")
    ws = wb.create_sheet("Read me", 0)
    for line in [
        "How to use this template",
        "",
        "1. Fill in the yellow cells on the About, P&L, Balance sheet and Regulatory (GR1) sheets.",
        "2. Amounts are in thousands of the model currency (pula for the built-in case). Fractions are decimals: 0.30 = 30%.",
        "3. Do not change the hidden Key column or rename the sheets. You can add rows anywhere; extra rows are ignored.",
        "4. Upload the file in the app under 'Use your own financial statements'.",
        "",
        "Why there is no cash flow sheet: the app builds cash from profit and balance sheet movements each year,",
        "and shows the projected cash flow statement under 'See the full numbers'.",
        "",
        "The solvency rules are Botswana's NBFIRA IPR3G method. Reinsurance structures and large-loss",
        "assumptions are set in the app, not here.",
        "The template comes pre-filled with the built-in Emeritus 31 Dec 2025 figures.",
    ]:
        ws.append([line])
    ws["A1"].font = Font(bold=True, size=14)
    ws.column_dimensions["A"].width = 110
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _num(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, str):
        v = v.replace(",", "").replace("%", "").strip()
    try:
        x = float(v)
    except (TypeError, ValueError):
        return "bad"
    return x if math.isfinite(x) else "bad"


def read_template(data):
    """Return (reg, meta, errors, warnings). reg is None when there are errors."""
    errors, warnings = [], []
    try:
        wb = load_workbook(BytesIO(data), data_only=True, read_only=True)
    except Exception:
        return None, {}, ["The file could not be opened as an Excel workbook (.xlsx)."], []
    found = {}
    for name in SHEETS:
        if name not in wb.sheetnames:
            errors.append(f"Sheet '{name}' is missing. Download a fresh template and copy your figures in.")
            continue
        for row in wb[name].iter_rows(min_row=2, values_only=True):
            if row and row[0]:
                found[str(row[0]).strip()] = row[2] if len(row) > 2 else None
    if errors:
        return None, {}, errors, warnings

    vals, meta = {}, {}
    for sheet, key, label, default, note, req in FIELDS:
        v = found.get(key)
        if sheet == "About":
            meta[key] = v
            continue
        x = _num(v)
        if x == "bad":
            errors.append(f"{sheet}: '{label}' is not a number ({v!r}).")
        elif x is None and req:
            errors.append(f"{sheet}: '{label}' is empty.")
        else:
            vals[key] = x
    company = str(meta.get("company") or "").strip() or "Uploaded company"
    ye = _num(meta.get("year_end"))
    if ye in (None, "bad") or not 1990 <= ye <= 2100:
        errors.append("About: 'Financial year end' should be a year such as 2025.")
        ye = 2025
    if errors:
        return None, {}, errors, warnings

    for k in ("GWP0", "NWP0", "NEP0"):
        if vals[k] <= 0:
            errors.append(f"P&L: '{LABELS[k]}' must be above zero.")
    if errors:
        return None, {}, errors, warnings
    if vals["GWP0"] < vals["NWP0"]:
        warnings.append("Gross written premium is below net written premium; check the figures.")
    lr = vals["LRo"] if vals.get("LRo") is not None else vals["CLM"] / vals["NEP0"]
    if not 0 <= lr <= 1.5:
        warnings.append(f"The loss ratio used ({lr:.1%}) looks unusual.")

    def share(adm, bal, label):
        if bal == 0:
            return 0.0
        s = adm / bal
        if not 0 <= s <= 1:
            warnings.append(f"Admitted {label} ({adm:,.0f}) is outside 0 to 100% of the balance ({bal:,.0f}); capped.")
        return min(max(s, 0.0), 1.0)

    for k, lab in (("subAdm", "share of subsidiaries"), ("MINC", "minimum cover"), ("mO", "market risk charge"), ("mC", "market risk charge on cash")):
        if vals[k] > 3 or vals[k] < 0:
            warnings.append(f"'{lab}' is {vals[k]}; fractions should be decimals (0.30, not 30).")

    reg = dict(REG)
    for k in ("GWP0", "NWP0", "NEP0", "UPRg0", "EXP0", "subPr", "cash", "admD", "inD", "rec", "oth", "ico", "eqp",
              "sub", "zep", "UPR", "OCR", "due", "pay", "subAdm", "ADJ", "IRC0", "MER0", "MERo", "FLOOR", "MINC", "mO", "mC"):
        reg[k] = vals[k]
    reg.update(LR=lr, COM=vals["COMM"] / vals["NWP0"], NWPplan1=vals["NWP0"],
               recAdm=share(vals["recA"], vals["rec"], "reinsurers' share"),
               othAdm=share(vals["othA"], vals["oth"], "other assets"),
               icoAdm=share(vals["icoA"], vals["ico"], "intercompany balances"))
    meta = dict(company=company, year_end=int(ye), cover_reported=vals.get("coverRep"))
    return reg, meta, errors, warnings
