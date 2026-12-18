"""Answers and tables for one case, shared by the app and the downloadable reports.

Nothing here depends on Streamlit. Amounts come from the model in local currency
thousands (pula for the built-in case) and are converted by Fmt for display.
"""
from dataclasses import dataclass

import numpy as np

from model import REG, STRUCTURES, tvar, var


@dataclass
class Fmt:
    sym: str = "P"      # currency symbol shown
    fx: float = 13.0    # model currency per US$ (the case's own rate)
    rate: float = 13.0  # display currency per US$

    def cur(self, x):
        """Model thousands -> display currency units."""
        return x * 1000 / self.fx * self.rate

    @property
    def unit(self):
        return f"{self.sym.strip()}'000"

    def m(self, x):
        v = self.cur(x)
        sign = "-" if v < 0 else ""
        if abs(v) < 1e6:
            return f"{sign}{self.sym}{abs(v) / 1e3:,.0f}k"
        return f"{sign}{self.sym}{abs(v) / 1e6:,.1f}m"

    def k(self, x):
        """Display thousands for tables."""
        return self.cur(x) / 1000


def pc(x):
    return f"{x * 100:,.0f}%"


def a_an(pct_text):
    """'a' or 'an' before a percentage written as digits (an 8%, an 11%, an 18%, an 80%)."""
    d = pct_text.lstrip("-")
    return "an" if d.startswith("8") or d.startswith("11%") or d.startswith("18") else "a"


def join_and(items, word="and"):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + f" {word} " + items[-1]


def usd(x):
    if x is None:
        return None
    return f"US${x / 1e6:,.1f}m" if abs(x) >= 1e6 else f"US${x / 1e3:,.0f}k"


def headline_metrics(p, y0, det, sim):
    """Numbers used across answers, comparison and reports."""
    minc = (p.reg or REG)["MINC"]
    covers = [o["cover"] for o in det]
    return dict(
        minc=minc, covers=covers, cover0=y0["cover"],
        p_any=float((sim["min_cover"] < minc).mean()),
        cap200=[max(0.0, -float(np.quantile(s, 0.005))) for s in sim["surplus"]],
        cap20=[max(0.0, -float(np.quantile(s, 0.05))) for s in sim["surplus"]],
        scr=var(sim["NAA"][0], 0.005), v20=var(sim["NAA"][0], 0.05), tv=tvar(sim["NAA"][0], 0.005),
        pat_var=var(sim["PAT"][0], 0.005), p_loss=float((sim["PAT"][0] < 0).mean()),
        pct1=det[0]["PCT"], pat1=det[0]["PAT"], naa0=y0["NAA"],
    )


def build_answers(p, y0, det, sim, opts, rv, sens, years, fmt):
    """The eight questions: list of dicts with question, sub, headline, tone (None/'bad'), text."""
    Y0, Y1, Y3 = years[0], years[1], years[3]
    h = headline_metrics(p, y0, det, sim)
    minc, covers = h["minc"], h["covers"]
    mp = f"{minc:.0%}"
    out = []

    low_i = int(np.argmin(covers))
    passed = covers[low_i] >= minc
    risk = "high risk" if h["p_any"] >= 0.25 else "some risk" if h["p_any"] >= 0.05 else "low risk"
    if passed:
        lowest = f", lowest {pc(covers[low_i])} in {years[low_i + 1]}" if low_i < 2 else ""
        text = (f"Cover moves from {pc(h['cover0'])} today to {pc(covers[2])} in {Y3}{lowest}. "
                f"But in {pc(h['p_any'])} of simulated futures it drops below {mp} at least once.")
    else:
        text = (f"Cover falls to {pc(covers[low_i])} in {years[low_i + 1]}, below the {mp} minimum. "
                f"{pc(h['p_any'])} of simulated futures breach at least once.")
    out.append(dict(key="minimum", question=f"Do we stay above the {mp} minimum?",
                    sub="PCT cover is net admissible assets divided by the prescribed capital target.",
                    headline=f"{'Yes' if passed else 'No'}, on the expected path ({risk})",
                    tone=None if passed else "bad", text=text))

    cap, short = h["cap200"], max(0.0, -min(o["surplus"] for o in det))
    out.append(dict(key="capital", question="How much capital do we need?",
                    sub=f"Extra net admissible assets so that cover stays at {mp} in a 1-in-200 year.",
                    headline=f"{fmt.m(cap[0])} in {Y1}" if cap[0] > 0 else f"None in {Y1}", tone=None,
                    text=(f"The regulatory requirement (PCT) is {fmt.m(h['pct1'])} in {Y1}. Holding {mp} of it through a "
                          f"1-in-200 year needs {fmt.m(cap[0])} more in {Y1}, rising to {fmt.m(cap[2])} by {Y3}. "
                          + (f"Even in an average year the shortfall reaches {fmt.m(short)}." if short > 0
                             else "In an average year no extra capital is needed."))))

    out.append(dict(key="scr", question="What is our SCR?",
                    sub="The fall in net admissible assets in a 1-in-200 year against an average year "
                        "(Solvency II style, not a Botswana rule).",
                    headline=fmt.m(h["scr"]), tone=None,
                    text=(f"Net admissible assets today ({fmt.m(h['naa0'])}) cover this {h['naa0'] / h['scr']:.1f} times. "
                          f"For comparison, the regulator's PCT is {fmt.m(h['pct1'])}.")))

    out.append(dict(key="var", question="How bad is a bad year?", sub="Value at Risk: how far below average results fall.",
                    headline=f"{fmt.m(h['v20'])} to {fmt.m(h['scr'])}", tone=None,
                    text=(f"In {Y1} a 1-in-20 year leaves net admissible assets {fmt.m(h['v20'])} below average, and a "
                          f"1-in-200 year {fmt.m(h['scr'])} below. The worst 0.5% of years average {fmt.m(h['tv'])} below. "
                          f"Botswana profit can fall {fmt.m(h['pat_var'])} short of average in a 1-in-200 year.")))

    pat = h["pat1"]
    out.append(dict(key="profit", question="Do we make money?", sub="Botswana underwriting and investment result after tax.",
                    headline=(f"Yes, {fmt.m(pat)} expected in {Y1}" if pat >= 0 else f"No, a {fmt.m(-pat)} loss expected in {Y1}"),
                    tone=None if pat >= 0 else "bad",
                    text=(f"There is {a_an(pc(h['p_loss']))} {pc(h['p_loss'])} chance of an operating loss in {Y1}. The reinsurance costs "
                          f"{fmt.m(det[0]['xol'])} a year, against an underwriting result of {fmt.m(det[0]['UW'] + det[0]['xol'])} "
                          f"before it." + ("" if p.xol_in_2025 else f" This assumes the {Y0} figures do not already include "
                                                                    "the XoL cost; check that before relying on it."))))

    best = min(opts, key=lambda r: r["capital_1in200"])
    cheap = max(opts, key=lambda r: r["mean_result"])
    if best["structure"] == cheap["structure"]:
        t6 = f"It needs the least extra capital ({fmt.m(best['capital_1in200'])} at 1-in-200) and also has the best average result."
    else:
        t6 = (f"It needs the least extra capital ({fmt.m(best['capital_1in200'])} at 1-in-200). The cheapest on average is "
              f"{cheap['structure']}, {fmt.m(cheap['mean_result'] - best['mean_result'])} a year better but riskier in bad years.")
    out.append(dict(key="structures", question="Which reinsurance works best?",
                    sub=f"All six structures face the same simulated {Y1} losses. Shorter bar means less capital needed.",
                    headline=best["structure"], tone=None, text=t6))

    out.append(break_answer(rv, years, mp))

    rows = sens["rows"]
    top = rows[0]
    others = join_and(r["label"].lower() for r in rows[1:3])
    out.append(dict(key="sensitivity", question="How sure are we?",
                    sub=f"How the {Y1} SCR moves when one assumption at a time is set low or high, everything else unchanged.",
                    headline=f"Most sensitive to {top['label'].lower()}", tone=None,
                    text=(f"The SCR of {fmt.m(sens['base_scr'])} ranges from {fmt.m(min(top['scr_low'], top['scr_high']))} to "
                          f"{fmt.m(max(top['scr_low'], top['scr_high']))} as {top['label'].lower()} moves between "
                          f"{_val(top['low_value'])} and {_val(top['high_value'])}. The next biggest drivers are {others}. "
                          "Assumptions near the top of the chart are the ones worth evidence before relying on the answers.")))
    return out


def _val(v):
    return f"{v:.0%}" if abs(v) < 1 and v != 0 else (f"{v:,.2f}" if abs(v) < 100 else f"{v:,.0f}")


def break_answer(rv, years, mp):
    Y1 = years[1]

    def shocks(tag):
        found = []
        if rv[f"loss_{tag}"] is not None:
            found.append(f"a single large loss of {usd(rv[f'loss_{tag}'])}")
        if rv[f"lr_{tag}"] is not None:
            found.append(f"a loss ratio rise of {rv[f'lr_{tag}'] * 100:.1f} points")
        if rv[f"rate_{tag}"] is not None:
            found.append(f"a premium rate fall of {rv[f'rate_{tag}']:.0%}")
        return found

    minc = rv.get("minc", 1.25)
    if rv["start_y1"] < minc:
        head, t1 = f"Already below {mp} in {Y1}", f"Cover is already below the minimum in {Y1} on the expected path."
    else:
        f1 = shocks("y1")
        head = f"A {usd(rv['loss_y1'])} loss in {Y1}" if rv["loss_y1"] is not None else f"No single loss breaks {Y1}"
        t1 = (f"On the expected path, any one of these takes {Y1} cover below {mp}: {join_and(f1, 'or')}." if f1
              else f"No single shock tested takes {Y1} cover below {mp}.")
        if rv["rate_y1"] is None:
            t1 += " A rate fall on its own does not, because the PCT shrinks with premium."
    if rv["start_y1"] < minc:
        t2 = ""
    elif rv["start_all"] < minc:
        t2 = f" Over all three years cover already dips below {mp} on the expected path."
    else:
        f3 = shocks("all")
        t2 = (f" Over all three years the margin is thinner (lowest cover {pc(rv['start_all'])}), so {join_and(f3, 'or')} "
              "would be enough." if f3 else "")
    c = rv["conf"]
    i1 = "nothing" if rv["inj_y1"] == 0 else (usd(rv["inj_y1"]) or "more than US$200m")
    i3 = "nothing" if rv["inj_all"] == 0 else (usd(rv["inj_all"]) or "more than US$200m")
    t3 = (f" To stay at or above {mp} with {c:.0%} confidence, inject {i1} now to cover {Y1}, "
          f"or {i3} to cover all three years.")
    return dict(key="break", question="What would break us?",
                sub="Reverse stress test: the smallest shock that takes cover below the minimum on the expected path.",
                headline=head, tone=None, text=t1 + t2 + t3)


# ---------------------------------------------------------------- tables
# Each table: dict(title, columns, rows=[(label, [values], kind)]); kind in money / pct / prob / usd / text / num
def build_tables(p, y0, det, sim, opts, rv, sens, years, fmt):
    R = p.reg or REG
    minc = R["MINC"]
    Y0, ys = years[0], years[1:]
    q = lambda arr, a: float(np.quantile(arr, a))
    T = {}
    T["capital"] = dict(title="Capital, SCR and VaR by year", columns=ys, rows=[
        ("PCT (IRC + MER + market risk, IPR3G)", [o["PCT"] for o in det], "money"),
        ("Insurance risk capital", [o["IRC"] for o in det], "money"),
        ("Maximum event retention", [o["MER"] for o in det], "money"),
        ("Market risk capital", [o["MRC"] for o in det], "money"),
        ("Net admissible assets, expected", [o["NAA"] for o in det], "money"),
        ("PCT cover, expected", [o["cover"] for o in det], "pct"),
        ("PCT cover, 1-in-20", [q(c, 0.05) for c in sim["cover"]], "pct"),
        ("PCT cover, 1-in-200", [q(c, 0.005) for c in sim["cover"]], "pct"),
        (f"P(cover below {minc:.0%})", [float((c < minc).mean()) for c in sim["cover"]], "prob"),
        ("P(cover below 100%)", [float((c < 1).mean()) for c in sim["cover"]], "prob"),
        (f"Capital to hold {minc:.0%} at 1-in-20", [max(0, -q(s, 0.05)) for s in sim["surplus"]], "money"),
        (f"Capital to hold {minc:.0%} at 1-in-200", [max(0, -q(s, 0.005)) for s in sim["surplus"]], "money"),
        ("Capital to reach the management target, expected", [o["to_target"] for o in det], "money"),
        ("SCR: VaR 99.5% of NAA", [var(a, 0.005) for a in sim["NAA"]], "money"),
        ("VaR 95% of NAA", [var(a, 0.05) for a in sim["NAA"]], "money"),
        ("TVaR 99.5% of NAA", [tvar(a, 0.005) for a in sim["NAA"]], "money"),
        ("VaR 99.5% of IFRS equity", [var(a, 0.005) for a in sim["eq"]], "money"),
        ("VaR 99.5% of Botswana PAT", [var(a, 0.005) for a in sim["PAT"]], "money"),
    ])
    start = {"eq": y0["eq"], "NAA": y0["NAA"], "PCT": y0["PCT"], "cover": y0["cover"], "surplus": y0["NAA"] - minc * y0["PCT"]}
    lines = [("Net earned premium", "NEP"), ("Net claims", "claims"), ("Commission", "com"), ("Expenses", "exp"),
             ("XoL and buy-down premium", "xol"), ("Retained large losses", "kept"), ("Reinstatement premiums", "rp"),
             ("Net underwriting result", "UW"), ("Investment income", "inv"), ("Tax", "tax"),
             ("Botswana profit after tax", "PAT"), ("Dividends", "div"), ("IFRS equity", "eq"),
             ("Net admissible assets", "NAA"), ("PCT", "PCT"), ("PCT cover", "cover"), (f"Surplus vs {minc:.0%}", "surplus")]
    T["projection"] = dict(title="Projection for the chosen case", columns=[Y0] + ys, rows=[
        (lab, [start.get(k)] + [o[k] for o in det], "pct" if k == "cover" else "money") for lab, k in lines])
    T["cashflow"] = dict(title="Projected cash flow statement", columns=ys, rows=[
        ("Opening cash", [o["cf_open"] for o in det], "money"),
        ("Profit after tax", [o["PAT"] for o in det], "money"),
        ("(Increase) / decrease in premium debtors", [o["cf_debtors"] for o in det], "money"),
        ("(Increase) / decrease in reinsurers' share of provisions", [o["cf_rec"] for o in det], "money"),
        ("Increase / (decrease) in technical provisions", [o["cf_tp"] for o in det], "money"),
        ("Increase / (decrease) in due to reinsurers", [o["cf_due"] for o in det], "money"),
        ("Capital injections", [o["cf_inj"] for o in det], "money"),
        ("Dividends paid", [o["cf_div"] for o in det], "money"),
        ("Net change in cash", [o["cash"] - o["cf_open"] for o in det], "money"),
        ("Closing cash", [o["cash"] for o in det], "money"),
    ])
    fixed = R["oth"] + R["ico"] + R["eqp"]

    def bs(c, d, i, r, s, z, u, oc, du, eq):
        return [c, d, i, r, fixed, s, z, c + d + i + r + fixed + s + z, u, oc, du, R["pay"], u + oc + du + R["pay"], eq]
    cols = [bs(R["cash"], R["admD"], R["inD"], R["rec"], R["sub"], R["zep"], R["UPR"], R["OCR"], R["due"], y0["eq"])]
    cols += [bs(o["cash"], o["admD"], o["inD"], o["rec"], o["sub"], o["zep"], o["UPR"], o["OCR"], o["due"], o["eq"]) for o in det]
    labels = ["Cash", "Premium debtors, admissible", "Premium debtors, inadmissible", "Reinsurers' share of provisions",
              "Other assets, intercompany and equipment", "Investment in subsidiaries", "Other strategic investments",
              "Total assets", "Unearned premium reserve", "Outstanding claims and IBNR", "Due to reinsurers",
              "Other payables", "Total liabilities", "Equity"]
    T["balance"] = dict(title="Projected balance sheet", columns=[Y0] + ys,
                        rows=[(lab, [c[i] for c in cols], "money") for i, lab in enumerate(labels)])
    T["structures"] = dict(title=f"Reinsurance structures under the same losses, {ys[0]}",
                           columns=["Net retention", "XoL premium", "Mean result", "Result 1-in-200", "Cover 1-in-200",
                                    "Capital 1-in-200", "SCR"],
                           rows=[(o["structure"], [o["net_retention_usd"], o["xol_premium"], o["mean_result"], o["result_1in200"],
                                                   o["cover_1in200"], o["capital_1in200"], o["scr"]],
                                  ["usd", "money", "money", "money", "pct", "money", "money"]) for o in opts])
    T["sensitivity"] = dict(title=f"Sensitivity of the {ys[0]} SCR and capital need",
                            columns=["Low value", "High value", "SCR low", "SCR high", "Capital low", "Capital high"],
                            rows=[(r["label"], [r["low_value"], r["high_value"], r["scr_low"], r["scr_high"], r["cap_low"], r["cap_high"]],
                                   ["num", "num", "money", "money", "money", "money"]) for r in sens["rows"]])
    T["break"] = dict(title="Break points on the expected path", columns=[f"{ys[0]} only", "All three years"], rows=[
        ("Lowest cover with no extra shock", [rv["start_y1"], rv["start_all"]], "pct"),
        ("Single large loss that breaks the minimum (US$)", [rv["loss_y1"], rv["loss_all"]], "usd"),
        ("Loss ratio rise that breaks it (points)", [None if rv["lr_y1"] is None else rv["lr_y1"] * 100,
                                                      None if rv["lr_all"] is None else rv["lr_all"] * 100], "num"),
        ("Premium rate fall that breaks it", [rv["rate_y1"], rv["rate_all"]], "pct"),
        (f"Injection now for {rv['conf']:.0%} confidence (US$)", [rv["inj_y1"], rv["inj_all"]], "usd"),
    ])
    return T


def cell(v, kind, fmt):
    """Format one table value for display."""
    if v is None:
        return "n/a"
    if kind == "money":
        return f"{fmt.k(v):,.0f}"
    if kind == "pct":
        return f"{v:.0%}"
    if kind == "prob":
        return f"{v:.1%}"
    if kind == "usd":
        return f"{v:,.0f}"
    if kind == "num":
        return f"{v:,.2f}" if abs(v) < 100 else f"{v:,.0f}"
    return str(v)


def table_strings(tbl, fmt):
    """Rows of strings: [[label, v1, v2, ...], ...]."""
    out = []
    for lab, vals, kind in tbl["rows"]:
        kinds = kind if isinstance(kind, list) else [kind] * len(vals)
        out.append([lab] + [cell(v, k, fmt) for v, k in zip(vals, kinds)])
    return out


def case_summary(p, y0, det, sim, years):
    """Key figures for the side-by-side comparison (model currency)."""
    h = headline_metrics(p, y0, det, sim)
    return dict(cover=[y0["cover"]] + h["covers"], p_any=h["p_any"], cap200_y1=h["cap200"][0], cap200_y3=h["cap200"][2],
                scr=h["scr"], pat_y1=h["pat1"], pct_y1=h["pct1"], p_loss=h["p_loss"])


def describe(p, scenario, structure):
    """One line describing a case."""
    bits = [scenario, structure]
    if p.L3 > 0:
        bits.append(f"plus a {usd(p.L3)} loss")
    if p.div_pct > 0:
        bits.append(f"{p.div_pct:.0%} dividend")
    if any(p.inj_mgmt):
        bits.append("injections " + "/".join(usd(x) if x else "0" for x in p.inj_mgmt))
    if p.ri2:
        bits.append(f"{p.ri2} from year 2")
    layers = [n for n in p.reinst_layers if n < 99]
    if layers:
        bits.append("reinstatements " + "/".join("unl." if n >= 99 else str(n) for n in p.reinst_layers))
    elif p.reinst < 99:
        bits.append(f"{p.reinst} reinstatement{'s' if p.reinst != 1 else ''}")
    return ", ".join(bits)
