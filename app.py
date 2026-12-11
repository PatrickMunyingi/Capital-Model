"""Emeritus solvency stress tester: Streamlit front end.

Run with:  streamlit run app.py
"""
from dataclasses import asdict, fields
import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from model import (Params, SCENARIOS, SCENARIO_KEYS, STRUCTURES, compare_structures, deterministic,
                   simulate, tvar, var)

st.set_page_config(page_title="Emeritus solvency stress tester", layout="centered")

DEF = Params()
YEARS = ["2026", "2027", "2028"]
RED, INK, BLUE, GREEN = "#e5533d", "#101418", "#2b4a6f", "#1f7a5a"


CURRENCIES = {  # symbol, default units per US$ (None = use the model's pula rate)
    "Botswana pula (BWP)": ("P", None),
    "US dollar (USD)": ("US$", 1.0),
    "Kenyan shilling (KES)": ("KSh ", 129.0),
    "South African rand (ZAR)": ("R", 16.5),
    "Euro (EUR)": ("€", 0.92),
}
SYM, RATE, FX = "P", 13.0, 13.0  # reset once the inputs are read


def to_cur(x):
    """Convert P'000 from the model into units of the display currency."""
    return x * 1000 / FX * RATE


def pm(x):
    v = to_cur(x)
    sign = "-" if v < 0 else ""
    if abs(v) < 1e6:
        return f"{sign}{SYM}{abs(v) / 1e3:,.0f}k"
    return f"{sign}{SYM}{abs(v) / 1e6:,.1f}m"


def pc(x):
    return f"{x * 100:,.0f}%"


# ------------------------------------------------------------------ state
SIMPLE = [f.name for f in fields(Params) if f.name != "layers"]
INTS = ("shock_year", "n_sim", "seed")


def init_state():
    if "ready" in st.session_state:
        return
    for k in SIMPLE:
        v = getattr(DEF, k)
        st.session_state["w_" + k] = v if k in INTS or isinstance(v, bool) else float(v)
    load_structure_values(list(STRUCTURES)[0])
    st.session_state["scenario"] = list(SCENARIOS)[0]
    st.session_state["structure"] = list(STRUCTURES)[0]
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


def params_from_state():
    v = {k: st.session_state["w_" + k] for k in SIMPLE}
    v["shock_year"] = int(v["shock_year"])
    v["n_sim"] = int(v["n_sim"])
    v["seed"] = int(v["seed"])
    v["xol_in_2025"] = bool(v["xol_in_2025"])
    v["layers"] = [(st.session_state[f"w_a{i}"], st.session_state[f"w_l{i}"], st.session_state[f"w_r{i}"]) for i in range(1, 5)]
    return Params(**v)


@st.cache_data(show_spinner="Simulating…")
def run(pdict):
    p = Params(**{**pdict, "layers": [tuple(x) for x in pdict["layers"]]})
    y0, det = deterministic(p)
    sim, shocks = simulate(p)
    opts = compare_structures(p, shocks)
    return y0, det, sim, opts


init_state()

# ------------------------------------------------------------------ header and choices
st.title("Emeritus solvency stress tester")
st.caption("Choose a situation and a reinsurance structure. The answers update straight away, using the "
           "31 Dec 2025 GR1 position and 10,000 simulated years. The model works in Botswana pula; pick the currency to show amounts in.")

c1, c2, c3 = st.columns(3)
c1.selectbox("1. What happens?", list(SCENARIOS) + ["Custom"], key="scenario", on_change=on_scenario)
c2.selectbox("2. What reinsurance do we buy?", list(STRUCTURES) + ["Custom"], key="structure", on_change=on_structure)
c3.number_input("3. Add a large loss in 2026 (US$)", min_value=0.0, step=100_000.0, format="%.0f", key="w_L3")
note = STRUCTURES[st.session_state["structure"]][1] if st.session_state["structure"] in STRUCTURES else "Custom structure."
c2.caption(note)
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

# ------------------------------------------------------------------ detailed assumptions
with st.expander("Change the detailed assumptions"):
    st.caption("Picking a scenario or a structure above fills these in. Edit any figure to build your own case.")
    t1, t2, t3, t4 = st.tabs(["Scenario", "Reinsurance", "Losses and markets", "Plan and simulation"])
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
        b.number_input("Capital injection (US$)", step=100_000.0, format="%.0f", key="w_inj_usd", **sc)
    with t2:
        a, b, c = st.columns(3)
        a.number_input("Main retention (US$)", step=50_000.0, format="%.0f", key="w_ret", **rs)
        b.number_input("Buy-down limit (US$)", step=50_000.0, format="%.0f", key="w_bdL", **rs)
        c.number_input("Buy-down premium (US$)", step=5_000.0, format="%.0f", key="w_bdP", **rs)
        a.number_input("EGNPI premium base (US$)", step=10_000.0, format="%.0f", key="w_egnpi")
        b.number_input("1-in-200 PML (US$)", step=500_000.0, format="%.0f", key="w_pml")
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
        b.checkbox("2025 figures already include the XoL cost", key="w_xol_in_2025")
        b.number_input("Number of simulations", 100, 100_000, step=1000, key="w_n_sim")
        b.number_input("Random seed", step=1, key="w_seed")
    if st.button("Reset everything to the workbook"):
        st.session_state.pop("ready")
        st.rerun()

# ------------------------------------------------------------------ run
p = params_from_state()
SYM, FX = cur_sym, p.fx
RATE = p.fx if cur_rate is None else cur_rate
UNIT = f"{SYM.strip()}'000"
y0, det, sim, opts = run(asdict(p))
st.caption(f"Answering for: {st.session_state['scenario']}, {st.session_state['structure']}"
           + (f", plus a US${p.L3:,.0f} loss" if p.L3 > 0 else "") + f". {sim['n']:,} simulations, seed {p.seed}.")


def answer(text, colour=INK):
    st.markdown(f"<div style='font-size:2rem;font-weight:700;line-height:1.15;color:{colour};margin:0.2rem 0 0.4rem'>{text}</div>",
                unsafe_allow_html=True)


def question(title, sub):
    st.divider()
    st.subheader(title)
    st.caption(sub)


# 1. minimum
covers = [o["cover"] for o in det]
low_i = int(np.argmin(covers))
p_any = float((sim["min_cover"] < 1.25).mean())
passed = covers[low_i] >= 1.25
risk = "high risk" if p_any >= 0.25 else "some risk" if p_any >= 0.05 else "low risk"
question("Do we stay above the 125% minimum?", "PCT cover is net admissible assets divided by the NBFIRA prescribed capital target.")
answer(f"{'Yes' if passed else 'No'}, on the expected path ({risk})", INK if passed else RED)
if passed:
    lowest = f", lowest {pc(covers[low_i])} in {YEARS[low_i]}" if low_i < 2 else ""
    st.write(f"Cover moves from {pc(y0['cover'])} today to {pc(covers[2])} in 2028{lowest}. "
             f"But in {pc(p_any)} of simulated futures it drops below 125% at least once.")
else:
    st.write(f"Cover falls to {pc(covers[low_i])} in {YEARS[low_i]}, below the 125% minimum. "
             f"{pc(p_any)} of simulated futures breach at least once.")

qs = lambda q: [y0["cover"]] + [float(np.quantile(c, q)) for c in sim["cover"]]
fan = pd.DataFrame({"year": ["2025"] + YEARS, "lo": qs(0.005), "hi": qs(0.95), "q25": qs(0.25), "q75": qs(0.75),
                    "expected": [y0["cover"]] + covers})
x = alt.X("year:O", title=None, axis=alt.Axis(labelAngle=0))
y_fmt = alt.Axis(format="%", title="PCT cover")
chart = (alt.Chart(fan).mark_area(opacity=0.15, color=BLUE).encode(x=x, y=alt.Y("lo:Q", axis=y_fmt), y2="hi:Q")
         + alt.Chart(fan).mark_area(opacity=0.35, color=BLUE).encode(x=x, y="q25:Q", y2="q75:Q")
         + alt.Chart(fan).mark_line(color=INK, strokeWidth=2.5).encode(x=x, y="expected:Q")
         + alt.Chart(pd.DataFrame({"m": [1.25]})).mark_rule(color=RED, strokeWidth=1.5).encode(y="m:Q"))
st.altair_chart(chart.properties(height=280))
st.caption("Line: expected path. Dark band: middle half of simulated years. Light band: 1-in-200 bad year to 1-in-20 good year. Red: 125% minimum.")

# 2. capital
cap200 = [max(0.0, -float(np.quantile(s, 0.005))) for s in sim["surplus"]]
short = max(0.0, -min(o["surplus"] for o in det))
question("How much capital do we need?", "Extra net admissible assets so that cover stays at 125% in a 1-in-200 year.")
answer(f"{pm(cap200[0])} in 2026" if cap200[0] > 0 else "None in 2026")
st.write(f"The regulatory requirement (PCT) is {pm(det[0]['PCT'])} in 2026. Holding 125% of it through a 1-in-200 year "
         f"needs {pm(cap200[0])} more in 2026, rising to {pm(cap200[2])} by 2028 as the risk builds up. "
         + (f"Even in an average year the shortfall reaches {pm(short)}." if short > 0 else "In an average year no extra capital is needed."))

# 3. SCR
scr = var(sim["NAA"][0], 0.005)
question("What is our SCR?", "The fall in net admissible assets in a 1-in-200 year against an average year (Solvency II style, not a Botswana rule).")
answer(pm(scr))
st.write(f"Net admissible assets today ({pm(y0['NAA'])}) cover this {y0['NAA'] / scr:.1f} times. "
         f"For comparison, the regulator's PCT is {pm(det[0]['PCT'])}.")

# 4. VaR
v20 = var(sim["NAA"][0], 0.05)
question("How bad is a bad year?", "Value at Risk: how far below average results fall.")
answer(f"{pm(v20)} to {pm(scr)}")
st.write(f"In 2026 a 1-in-20 year leaves net admissible assets {pm(v20)} below average, and a 1-in-200 year {pm(scr)} below. "
         f"The worst 0.5% of years average {pm(tvar(sim['NAA'][0], 0.005))} below. Botswana profit can fall "
         f"{pm(var(sim['PAT'][0], 0.005))} short of average in a 1-in-200 year.")

# 5. profit
p_loss = float((sim["PAT"][0] < 0).mean())
question("Do we make money?", "Botswana underwriting and investment result after tax.")
pat = det[0]["PAT"]
answer(f"Yes, {pm(pat)} expected in 2026" if pat >= 0 else f"No, a {pm(-pat)} loss expected in 2026", INK if pat >= 0 else RED)
st.write(f"There is a {pc(p_loss)} chance of an operating loss in 2026. The reinsurance costs {pm(det[0]['xol'])} a year, "
         f"against an underwriting result of {pm(det[0]['UW'] + det[0]['xol'])} before it."
         + ("" if p.xol_in_2025 else " This assumes the 2025 figures do not already include the XoL cost; check that before relying on it."))

# 6. structures
od = pd.DataFrame(opts)
best = od.loc[od["capital_1in200"].idxmin()]
cheap = od.loc[od["mean_result"].idxmax()]
question("Which reinsurance works best?", "All six structures face the same simulated 2026 losses. Shorter bar means less capital needed.")
answer(best["structure"])
if best["structure"] == cheap["structure"]:
    st.write(f"It needs the least extra capital ({pm(best['capital_1in200'])} at 1-in-200) and also has the best average result.")
else:
    st.write(f"It needs the least extra capital ({pm(best['capital_1in200'])} at 1-in-200). The cheapest on average is "
             f"{cheap['structure']}, {pm(cheap['mean_result'] - best['mean_result'])} a year better but riskier in bad years.")
od["best"] = od["structure"] == best["structure"]
od["cap_cur"] = od["capital_1in200"].map(lambda v: to_cur(v) / 1000)
bars = alt.Chart(od).mark_bar().encode(
    y=alt.Y("structure:N", sort=None, title=None, axis=alt.Axis(labelLimit=260)),
    x=alt.X("cap_cur:Q", title=f"Capital to hold 125% at 1-in-200, {UNIT}"),
    color=alt.condition(alt.datum.best, alt.value(GREEN), alt.value("#8a9bb0")),
    tooltip=["structure", alt.Tooltip("cap_cur:Q", format=",.0f", title=f"Capital, {UNIT}")])
st.altair_chart(bars.properties(height=230))

# ------------------------------------------------------------------ full numbers
st.divider()
with st.expander("See the full numbers"):
    f0 = lambda v: f"{to_cur(v) / 1000:,.0f}"
    rows = {
        "PCT (IRC + MER + market risk, IPR3G)": [f0(o["PCT"]) for o in det],
        "Insurance risk capital": [f0(o["IRC"]) for o in det],
        "Maximum event retention": [f0(o["MER"]) for o in det],
        "Market risk capital": [f0(o["MRC"]) for o in det],
        "Net admissible assets, expected": [f0(o["NAA"]) for o in det],
        "PCT cover, expected": [pc(o["cover"]) for o in det],
        "PCT cover, 1-in-20": [pc(np.quantile(c, 0.05)) for c in sim["cover"]],
        "PCT cover, 1-in-200": [pc(np.quantile(c, 0.005)) for c in sim["cover"]],
        "P(cover below 125%)": [f"{(c < 1.25).mean():.1%}" for c in sim["cover"]],
        "P(cover below 100%)": [f"{(c < 1).mean():.1%}" for c in sim["cover"]],
        "Capital to hold 125% at 1-in-20": [f0(max(0, -np.quantile(s, 0.05))) for s in sim["surplus"]],
        "Capital to hold 125% at 1-in-200": [f0(v) for v in cap200],
        "Capital to reach the management target, expected": [f0(o["to_target"]) for o in det],
        "SCR: VaR 99.5% of NAA": [f0(var(a, 0.005)) for a in sim["NAA"]],
        "VaR 95% of NAA": [f0(var(a, 0.05)) for a in sim["NAA"]],
        "TVaR 99.5% of NAA": [f0(tvar(a, 0.005)) for a in sim["NAA"]],
        "VaR 99.5% of IFRS equity": [f0(var(a, 0.005)) for a in sim["eq"]],
        "VaR 99.5% of Botswana PAT": [f0(var(a, 0.005)) for a in sim["PAT"]],
    }
    st.markdown(f"**Capital, SCR and VaR by year ({UNIT})**")
    st.dataframe(pd.DataFrame(rows, index=YEARS).T)

    lines = [("Net earned premium", "NEP"), ("Net claims", "claims"), ("Commission", "com"), ("Expenses", "exp"),
             ("XoL and buy-down premium", "xol"), ("Retained large losses", "kept"), ("Reinstatement premiums", "rp"),
             ("Net underwriting result", "UW"), ("Investment income", "inv"), ("Botswana profit after tax", "PAT"),
             ("IFRS equity", "eq"), ("Net admissible assets", "NAA"), ("PCT", "PCT"), ("PCT cover", "cover"), ("Surplus vs 125%", "surplus")]
    start = {"eq": y0["eq"], "NAA": y0["NAA"], "PCT": y0["PCT"], "cover": y0["cover"], "surplus": y0["NAA"] - 1.25 * y0["PCT"]}
    proj = {lab: [(pc if k == "cover" else f0)(start[k]) if k in start else ""] + [(pc if k == "cover" else f0)(o[k]) for o in det]
            for lab, k in lines}
    st.markdown(f"**Projection for the chosen case ({UNIT})**")
    st.dataframe(pd.DataFrame(proj, index=["2025"] + YEARS).T)

    st.markdown(f"**Reinsurance structures under the same losses, 2026 ({UNIT})**")
    show = od.drop(columns=["best", "cap_cur"]).rename(columns={
        "structure": "Structure", "net_retention_usd": "Net retention US$", "xol_premium": "XoL premium",
        "mean_result": "Mean result", "result_1in200": "Result 1-in-200", "cover_1in200": "Cover 1-in-200",
        "capital_1in200": "Capital 1-in-200", "scr": "SCR"})
    for c in show.columns:
        if c == "Cover 1-in-200":
            show[c] = show[c].map(pc)
        elif c == "Net retention US$":
            show[c] = show[c].map(lambda v: f"{v:,.0f}")
        elif c != "Structure":
            show[c] = show[c].map(f0)
    st.dataframe(show, hide_index=True)
    st.caption("Method: company-level replication of the Emeritus workbook. Year 0 reproduces GR1 Statement 8 "
               "(PCT P26,849k, cover 166%) and the base case ties to the Forecast sheet. A rate change does not change "
               "claims, which corrects the Forecast_LOB error. Reinstatements are pro rata and unlimited. Open questions "
               "that change the answers: whether 2025 already includes the XoL cost, the 2025 net retention, and the "
               "audited AFS cover of 115% against 166% in GR1.")
