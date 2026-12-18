"""Emeritus solvency stress tester: Streamlit front end.

Run with:  streamlit run app.py
"""
from dataclasses import asdict, fields

import numpy as np
import pandas as pd
import streamlit as st

import broker_page
from charts import compare_chart, fan_chart, structures_chart, tornado_chart
from model import (REG, SCENARIO_KEYS, SCENARIOS, STRUCTURES, WORKBOOK_MODE, Params, compare_structures,
                   deterministic, reverse_stress, sensitivity, simulate, year0)
from reports import excel_report, pdf_report
from results import Fmt, build_answers, build_tables, case_summary, describe, pc, table_strings
from template import make_template, read_template

st.set_page_config(page_title="Emeritus solvency stress tester", layout="centered")
DEF = Params()
RED, INK = "#e5533d", "#101418"
PLOTLY_CONFIG = {"displaylogo": False}

CURRENCIES = {  # symbol, default units per US$ (None = use the model's own rate)
    "Botswana pula (BWP)": ("P", None),
    "US dollar (USD)": ("US$", 1.0),
    "Kenyan shilling (KES)": ("KSh ", 129.0),
    "South African rand (ZAR)": ("R", 16.5),
    "Euro (EUR)": ("€", 0.92),
}


# ------------------------------------------------------------------ cached work
@st.cache_data(show_spinner=False)
def parse_upload(data):
    return read_template(data)


@st.cache_data(show_spinner=False)
def template_bytes():
    return make_template()


def to_params(pdict):
    d = dict(pdict)
    d["layers"] = [tuple(x) for x in d["layers"]]
    d["inj_mgmt"] = tuple(d["inj_mgmt"])
    d["reinst_layers"] = tuple(d.get("reinst_layers", ()))
    return Params(**d)


@st.cache_data(show_spinner="Simulating…", max_entries=30)
def run_core(pdict):
    p = to_params(pdict)
    y0, det = deterministic(p)
    sim, shocks = simulate(p)
    opts = compare_structures(p, shocks)
    return y0, det, sim, opts


@st.cache_data(show_spinner="Testing break points and sensitivities…", max_entries=30)
def run_extra(pdict):
    p = to_params(pdict)
    return reverse_stress(p), sensitivity(p)


# ------------------------------------------------------------------ opening position
REGU, UP_ERR, UP_WARN = None, [], []
META = dict(company="Emeritus", year_end=2025, cover_reported=None)
_up = st.session_state.get("upload")
if _up is not None:
    _reg, _meta, UP_ERR, UP_WARN = parse_upload(_up.getvalue())
    if _reg is not None:
        REGU, META = _reg, _meta
Y0 = str(META["year_end"])
YEARS = [str(META["year_end"] + i) for i in (1, 2, 3)]
Y1 = YEARS[0]

# ------------------------------------------------------------------ state
SKIP = ("layers", "reg", "inj_mgmt", "ri2", "reinst_layers")
SIMPLE = [f.name for f in fields(Params) if f.name not in SKIP]
INTS = ("shock_year", "n_sim", "seed", "reinst")
SAME = "Same as year 1"


def init_state():
    if "ready" in st.session_state:
        return
    for k in SIMPLE:
        v = getattr(DEF, k)
        st.session_state["w_" + k] = v if k in INTS or isinstance(v, bool) else float(v)
    for i in (1, 2, 3):
        st.session_state[f"w_inj{i}"] = 0.0
    for i in (1, 2, 3, 4):
        st.session_state[f"w_reinst_l{i}"] = 99
    st.session_state["ri2_choice"] = SAME
    load_structure_values(list(STRUCTURES)[0])
    st.session_state["scenario"] = list(SCENARIOS)[0]
    st.session_state["structure"] = list(STRUCTURES)[0]
    st.session_state.setdefault("saved", {})
    st.session_state["ready"] = True


def load_structure_values(name):
    terms, _ = STRUCTURES[name]
    for k in ("ret", "bdL", "bdP"):
        st.session_state["w_" + k] = float(terms[k])
    for i, (a, l, r) in enumerate(terms["layers"], 1):
        st.session_state[f"w_a{i}"] = float(a)
        st.session_state[f"w_l{i}"] = float(l)
        st.session_state[f"w_r{i}"] = float(r)


def on_scenario():
    name = st.session_state["scenario"]
    if name in SCENARIOS:
        for k in SCENARIO_KEYS:
            st.session_state["w_" + k] = float(SCENARIOS[name].get(k, 0.0))


def on_structure():
    name = st.session_state["structure"]
    if name in STRUCTURES:
        load_structure_values(name)


def mark_custom(which):
    st.session_state[which] = "Custom"


def set_pml(v):
    st.session_state["w_pml"] = float(v)


def atlantic_terms():
    st.session_state["w_reinst_l1"], st.session_state["w_reinst_l2"] = 3, 2
    st.session_state["w_reinst_l3"], st.session_state["w_reinst_l4"] = 1, 1


def workbook_mode():
    for k, v in WORKBOOK_MODE.items():
        st.session_state["w_" + k] = v if k in INTS or isinstance(v, bool) else float(v)
    for i in (1, 2, 3, 4):
        st.session_state[f"w_reinst_l{i}"] = 99


def params_from_state():
    v = {k: st.session_state["w_" + k] for k in SIMPLE}
    for k in INTS:
        v[k] = int(v[k])
    for k in ("xol_in_2025", "freq_with_volume", "tax_carry"):
        v[k] = bool(v[k])
    v["reg"] = REGU
    v["inj_mgmt"] = tuple(float(st.session_state[f"w_inj{i}"]) for i in (1, 2, 3))
    v["ri2"] = "" if st.session_state["ri2_choice"] == SAME else st.session_state["ri2_choice"]
    v["reinst_layers"] = tuple(int(st.session_state[f"w_reinst_l{i}"]) for i in (1, 2, 3, 4))
    v["layers"] = [(st.session_state[f"w_a{i}"], st.session_state[f"w_l{i}"], st.session_state[f"w_r{i}"]) for i in range(1, 5)]
    return Params(**v)


init_state()

# ------------------------------------------------------------------ header
st.title(f"{META['company']} solvency stress tester")
_src = (f"the uploaded {Y0} figures for {META['company']}" if REGU is not None else "the 31 Dec 2025 GR1 position")
st.caption(f"Choose a situation and a reinsurance structure. The answers update straight away, using {_src} and "
           "10,000 simulated years. The model works in Botswana pula; pick the currency to show amounts in.")

with st.expander("Use your own financial statements", expanded=bool(UP_ERR)):
    st.write("Download the template, fill in the P&L, balance sheet and solvency return figures, then upload it. "
             "It comes filled in with the Emeritus 2025 figures, so you only change what differs. "
             "You don't need a cash flow statement: the app works out cash from profit and balance sheet movements.")
    st.download_button("Download the Excel template", template_bytes(), file_name="solvency_stress_tester_template.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    st.file_uploader("Upload your filled-in template", type=["xlsx"], key="upload")
    if UP_ERR:
        st.error("The file could not be used, so the built-in Emeritus figures are still in place:\n\n"
                 + "\n".join(f"- {e}" for e in UP_ERR))
    elif REGU is not None:
        _y = year0(REGU)
        st.success(f"Using {META['company']}, year end {Y0}. Opening PCT cover {_y['cover']:.0%} "
                   f"(net admissible assets {_y['NAA']:,.0f}, PCT {_y['PCT']:,.0f}). Remove the file to go back to Emeritus.")
        rep_c = META.get("cover_reported")
        if rep_c and abs(_y["cover"] - rep_c) > 0.01:
            UP_WARN = UP_WARN + [f"The app's opening cover ({_y['cover']:.1%}) differs from the reported {rep_c:.1%}. "
                                 "Check the admitted amounts, IRC, MER and the admissibility adjustment."]
        for w in UP_WARN:
            st.warning(w)
        st.caption("The scenarios, reinsurance structures and large-loss assumptions are still the Emeritus ones. "
                   "Adjust them under 'Change the detailed assumptions'.")

# ------------------------------------------------------------------ main choices
c1, c2, c3 = st.columns(3)
c1.selectbox("1. What happens?", list(SCENARIOS) + ["Custom"], key="scenario", on_change=on_scenario)
c2.selectbox("2. What reinsurance do we buy?", list(STRUCTURES) + ["Custom"], key="structure", on_change=on_structure)
c3.number_input(f"3. Add a large loss in {Y1} (US$)", min_value=0.0, step=100_000.0, format="%.0f", key="w_L3")
c2.caption(STRUCTURES[st.session_state["structure"]][1] if st.session_state["structure"] in STRUCTURES else "Custom structure.")
k1, k2 = st.columns([2, 1])
cur = k1.selectbox("Show amounts in", list(CURRENCIES), key="currency")
cur_sym, cur_default = CURRENCIES[cur]
if cur_default is None:
    k2.number_input("Pula per US$", value=float(st.session_state["w_fx"]), disabled=True,
                    help="Pula figures come straight from the model. Change the model's exchange rate under Plan and simulation.")
    cur_rate = None
else:
    cur_rate = k2.number_input(f"{cur.split('(')[1][:3]} per US$", min_value=0.0001, value=cur_default,
                               step=0.01 if cur_default < 5 else 0.5, format="%.4f", key=f"rate_{cur}",
                               help="Edit to today's rate. Amounts are converted from pula via US dollars.")

with st.expander("Management actions"):
    st.caption("Decisions management could take: pay dividends, inject capital in a given year, or change the reinsurance from year 2.")
    a, b = st.columns(2)
    a.number_input("Dividend: share of Botswana profit after tax paid out", min_value=0.0, max_value=1.0, step=0.05,
                   format="%.2f", key="w_div_pct", help="Paid only in profitable years. 0.5 = 50%.")
    b.selectbox(f"Reinsurance from {YEARS[1]}", [SAME] + list(STRUCTURES), key="ri2_choice")
    a, b, c = st.columns(3)
    for col, i in zip((a, b, c), (1, 2, 3)):
        col.number_input(f"Capital injection in {YEARS[i - 1]} (US$)", min_value=0.0, step=250_000.0, format="%.0f", key=f"w_inj{i}")

# ------------------------------------------------------------------ detailed assumptions
with st.expander("Change the detailed assumptions"):
    st.caption("Picking a scenario or a structure above fills these in. Edit any figure to build your own case.")
    t1, t2, t3, t4, t5 = st.tabs(["Scenario", "Reinsurance", "Losses and markets", "Plan and simulation", "Model settings"])
    sc = dict(on_change=mark_custom, args=("scenario",))
    rs = dict(on_change=mark_custom, args=("structure",))
    with t1:
        a, b = st.columns(2)
        a.number_input("Year the shock hits (1 to 3)", 1, 3, step=1, key="w_shock_year", **sc)
        a.number_input("Premium volume vs plan", step=0.01, key="w_sc_vol", **sc)
        a.number_input("Premium rate change", step=0.01, key="w_sc_rate", **sc)
        a.number_input("Loss ratio change (0.10 = 10 points)", step=0.01, key="w_sc_lr", **sc)
        a.number_input("Large risk loss 1 (US$)", step=100_000.0, format="%.0f", key="w_L1", **sc)
        a.number_input("Large risk loss 2 (US$)", step=100_000.0, format="%.0f", key="w_L2", **sc)
        a.number_input("Catastrophe event (US$)", step=500_000.0, format="%.0f", key="w_Lcat", **sc)
        b.number_input("Collect % of inadmissible debtors", step=0.05, key="w_coll", **sc)
        b.number_input("Write off % of admitted debtors", step=0.05, key="w_woA", **sc)
        b.number_input("Write off % of inadmissible debtors", step=0.05, key="w_woI", **sc)
        b.number_input("Subsidiaries value change", step=0.05, key="w_subV", **sc)
        b.number_input("ZEP-Re value change", step=0.05, key="w_zepV", **sc)
        b.number_input("Capital injection in the shock year (US$)", step=100_000.0, format="%.0f", key="w_inj_usd", **sc)
    with t2:
        a, b, c = st.columns(3)
        a.number_input("Main retention (US$)", step=50_000.0, format="%.0f", key="w_ret", **rs)
        b.number_input("Buy-down limit (US$)", step=50_000.0, format="%.0f", key="w_bdL", **rs)
        c.number_input("Buy-down premium (US$)", step=5_000.0, format="%.0f", key="w_bdP", **rs)
        a.number_input("EGNPI premium base (US$)", step=10_000.0, format="%.0f", key="w_egnpi")
        b.number_input("1-in-200 PML (US$)", step=500_000.0, format="%.0f", key="w_pml")
        c.number_input("Buy-down reinstatements (99 = unlimited)", 0, 99, step=1, key="w_reinst",
                       help="Each band pays at most its limit x (1 + reinstatements) in a year.")
        st.markdown("**Reinstatements by layer** (99 = unlimited)")
        r1, r2, r3, r4, r5 = st.columns(5)
        for col, i in zip((r1, r2, r3, r4), (1, 2, 3, 4)):
            col.number_input(f"Layer {i}", 0, 99, step=1, key=f"w_reinst_l{i}")
        r5.button("Atlantic Re terms: 3, 2, 1, 1", on_click=atlantic_terms)
        for i in range(1, 5):
            a, b, c = st.columns(3)
            a.number_input(f"Layer {i} attaches at (US$)", step=100_000.0, format="%.0f", key=f"w_a{i}", **rs)
            b.number_input(f"Layer {i} limit (US$)", step=100_000.0, format="%.0f", key=f"w_l{i}", **rs)
            c.number_input(f"Layer {i} rate", step=0.001, format="%.4f", key=f"w_r{i}", **rs)
    with t3:
        a, b = st.columns(2)
        a.markdown("**Large losses: Poisson count, Pareto size**")
        a.number_input("Losses a year (lambda)", step=0.05, format="%.3f", key="w_lam")
        a.number_input("Pareto threshold (US$)", step=5_000.0, format="%.0f", key="w_thr")
        a.number_input("Pareto alpha", step=0.05, format="%.3f", key="w_alpha")
        a.number_input("Cap per loss (US$)", step=500_000.0, format="%.0f", key="w_cap")
        a.number_input("Large-loss cost already in base (US$ a year)", step=5_000.0, format="%.0f", key="w_in_base")
        a.markdown("**Catastrophe: yes/no each year, lognormal size**")
        a.number_input("Annual probability", step=0.005, format="%.3f", key="w_cat_p")
        a.number_input("Median size (US$)", step=250_000.0, format="%.0f", key="w_cat_m")
        a.number_input("Lognormal sigma", step=0.1, key="w_cat_s")
        a.number_input("Largest catastrophe simulated (US$)", step=5_000_000.0, format="%.0f", key="w_cat_cap",
                       help="Anything above the programme top stays with the company.")
        b.markdown("**Premium, loss ratio and assets**")
        for k, lab, s in [("sdV", "Volume sd a year", 0.005), ("sdR", "Rate sd a year", 0.005),
                          ("sdLR", "Loss ratio sd (points)", 0.005), ("ar", "Loss ratio persistence", 0.1),
                          ("rho", "Correlation rate vs loss ratio", 0.1), ("sdSub", "Subsidiaries value sd", 0.01),
                          ("sdZep", "ZEP-Re value sd", 0.01), ("rhoA", "Correlation subsidiaries vs ZEP-Re", 0.1),
                          ("sdY", "Yield shock sd", 0.001), ("pWA", "Admitted write-off probability", 0.05),
                          ("mWA", "Admitted write-off max", 0.05), ("pWI", "Inadmissible write-off probability", 0.05),
                          ("mWI", "Inadmissible write-off max", 0.05), ("cMax", "Collections max (% of inadmissible)", 0.01)]:
            b.number_input(lab, step=s, format="%.3f", key="w_" + k)
    with t4:
        a, b = st.columns(2)
        a.number_input("Premium growth a year", step=0.01, key="w_grow")
        a.number_input("Expense inflation", step=0.01, key="w_infl")
        a.number_input("Investment yield on cash", step=0.001, format="%.3f", key="w_yld")
        a.number_input("Exchange rate (P per US$)", step=0.1, key="w_fx")
        a.number_input("Tax rate", step=0.01, key="w_tax")
        b.number_input("Management target cover", step=0.05, key="w_target")
        b.checkbox(f"{Y0} figures already include the XoL cost", key="w_xol_in_2025")
        b.number_input("Number of simulations", 100, 100_000, step=1000, key="w_n_sim")
        b.number_input("Random seed", step=1, key="w_seed")
    with t5:
        st.caption("Refinements beyond the Excel workbook. Turning them all off reproduces the workbook's own simulation.")
        st.checkbox("Large-loss frequency grows with premium volume", key="w_freq_with_volume")
        st.number_input("Large-loss inflation a year", step=0.01, format="%.3f", key="w_loss_infl")
        st.checkbox("Carry tax losses forward", key="w_tax_carry")
        st.button("Match the Excel workbook's method", on_click=workbook_mode,
                  help="Frequency fixed, no loss inflation, no tax carry-forward, catastrophes capped at the PML, unlimited reinstatements.")
    if st.button("Reset everything to the defaults"):
        st.session_state.pop("ready")
        st.rerun()

# ------------------------------------------------------------------ run
p = params_from_state()
fmt = Fmt(cur_sym, p.fx, p.fx if cur_rate is None else cur_rate)
pdict = asdict(p)
y0, det, sim, opts = run_core(pdict)
rv, sens = run_extra(pdict)
ALLY = [Y0] + YEARS
answers = build_answers(p, y0, det, sim, opts, rv, sens, ALLY, fmt)
tables = build_tables(p, y0, det, sim, opts, rv, sens, ALLY, fmt)
case_line = describe(p, st.session_state["scenario"], st.session_state["structure"])
minc = (p.reg or REG)["MINC"]
st.caption(f"Answering for: {case_line}. {sim['n']:,} simulations, seed {p.seed}.")


def show_answer(a):
    st.divider()
    st.subheader(a["question"])
    st.caption(a["sub"])
    colour = RED if a["tone"] == "bad" else INK
    st.markdown(f"<div style='font-size:2rem;font-weight:700;line-height:1.15;color:{colour};margin:0.2rem 0 0.4rem'>"
                f"{a['headline']}</div>", unsafe_allow_html=True)
    st.write(a["text"])


tab_q, tab_b = st.tabs(["Solvency answers", "Reinsurance programme analysis"])
with tab_b:
    broker_page.render(p, fmt, opts, set_pml, base_year=META["year_end"])
with tab_q:
    for a in answers:
        show_answer(a)
        if a["key"] == "minimum":
            qs = lambda q: [y0["cover"]] + [float(np.quantile(c, q)) for c in sim["cover"]]
            fig = fan_chart(ALLY, qs(0.005), qs(0.95), qs(0.25), qs(0.75), [y0["cover"]] + [o["cover"] for o in det], minc)
            st.plotly_chart(fig, config=PLOTLY_CONFIG)
        elif a["key"] == "structures":
            best = min(opts, key=lambda r: r["capital_1in200"])["structure"]
            fig = structures_chart([o["structure"] for o in opts], [fmt.k(o["capital_1in200"]) for o in opts], best, fmt.unit)
            st.plotly_chart(fig, config=PLOTLY_CONFIG)
        elif a["key"] == "sensitivity":
            metric = st.radio("Show", ["SCR", "Capital to hold the minimum"], horizontal=True, key="tornado_metric")
            m = "scr" if metric == "SCR" else "cap"
            base = sens["base_scr"] if m == "scr" else sens["base_cap"]
            st.plotly_chart(tornado_chart(sens["rows"], base, fmt.k, fmt.unit, metric=m), config=PLOTLY_CONFIG)

    # ------------------------------------------------------------------ compare cases
    st.divider()
    st.subheader("Compare cases")
    st.caption("Save the current case, change the choices, save again, and compare them side by side.")
    saved = st.session_state.setdefault("saved", {})
    a, b = st.columns([3, 1])
    name = a.text_input("Name for this case", value=f"Case {len(saved) + 1}", key="case_name")
    if b.button("Save this case"):
        saved[name.strip() or f"Case {len(saved) + 1}"] = dict(pdict=pdict, line=case_line)
        st.toast(f"Saved '{name}'")
    if saved:
        chosen = st.multiselect("Cases to compare", list(saved), default=list(saved))
        include_now = st.checkbox("Include the current case", value=True, key="compare_now")
        cases = ([("Current", dict(pdict=pdict, line=case_line))] if include_now else []) + [(n, saved[n]) for n in chosen if n in saved]
        if cases:
            cols, covers = {}, {}
            for n, c in cases:
                q = to_params(c["pdict"])
                cy0, cdet, csim, _ = run_core(c["pdict"])
                s = case_summary(q, cy0, cdet, csim, ALLY)
                f = Fmt(cur_sym, q.fx, q.fx if cur_rate is None else cur_rate)
                covers[n] = s["cover"]
                cols[n] = [c["line"], pc(s["cover"][1]), pc(s["cover"][3]), f"{s['p_any']:.0%}", f.m(s["cap200_y1"]),
                           f.m(s["cap200_y3"]), f.m(s["scr"]), f.m(s["pat_y1"]), f"{s['p_loss']:.0%}"]
            idx = ["Case", f"Expected cover {YEARS[0]}", f"Expected cover {YEARS[2]}", "Chance of a breach in any year",
                   f"Capital at 1-in-200, {YEARS[0]}", f"Capital at 1-in-200, {YEARS[2]}", f"SCR {YEARS[0]}",
                   f"Profit after tax {YEARS[0]}", f"Chance of a loss {YEARS[0]}"]
            st.dataframe(pd.DataFrame(cols, index=idx))
            st.plotly_chart(compare_chart(["Start"] + [f"Year {i}" for i in (1, 2, 3)], covers, minc), config=PLOTLY_CONFIG)
        if st.button("Clear saved cases"):
            st.session_state["saved"] = {}
            st.rerun()

    # ------------------------------------------------------------------ reports
    st.divider()
    st.subheader("Download a report")
    st.caption("The PDF is one page with the answers and key figures. The Excel file has every table and the assumptions.")
    a, b = st.columns(2)
    company = META["company"]
    a.download_button("PDF summary", pdf_report(company, case_line, ALLY, answers, tables, fmt),
                      file_name=f"{company} stress test.pdf".replace("/", "-"), mime="application/pdf")
    b.download_button("Excel report", excel_report(company, case_line, ALLY, answers, tables, fmt, pdict),
                      file_name=f"{company} stress test.xlsx".replace("/", "-"),
                      mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    # ------------------------------------------------------------------ full numbers
    with st.expander("See the full numbers"):
        for key in ("capital", "projection", "cashflow", "balance", "structures", "break", "sensitivity"):
            t = tables[key]
            unit = "" if key == "break" else f" ({fmt.unit})"
            st.markdown(f"**{t['title']}{unit}**")
            st.dataframe(pd.DataFrame(table_strings(t, fmt), columns=[""] + list(t["columns"])).set_index(""))
            if key == "cashflow":
                st.caption("Debtor write-offs reduce both profit and debtors, so they have no net cash effect. "
                           "The share of subsidiaries' profit is not cash: it stays in the value of the subsidiaries.")
            if key == "balance":
                st.caption("Total assets less total liabilities equals equity in every year.")
        st.caption("Method: company-level replication of the Emeritus workbook, with refinements you can switch off under "
                   "Model settings. Year 0 reproduces GR1 Statement 8 (PCT P26,849k, cover 166%) and the base case ties to the "
                   "Forecast sheet. A rate change does not change claims, which corrects the Forecast_LOB error. Open questions "
                   "that change the answers: whether 2025 already includes the XoL cost, the 2025 net retention, the treaty's "
                   "reinstatement terms, and the audited AFS cover of 115% against 166% in GR1.")
