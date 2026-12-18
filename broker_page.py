"""Streamlit tab: reinsurance programme analysis (the 15 broker-standard areas)."""
from io import BytesIO

import numpy as np
import pandas as pd
import streamlit as st
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

import broker as B
from charts import tradeoff_chart

STATUS = ["To confirm", "Confirmed", "Issue"]
ALT_STATUS = ["Not tested", "Priced", "Rejected", "Recommended"]
CFG = {"displaylogo": False}


def _num(v, default=0.0):
    try:
        x = float(v)
        return default if np.isnan(x) else x
    except (TypeError, ValueError):
        return default


def _usd(x):
    if x is None:
        return "n/a"
    return f"US${x / 1e6:,.2f}m" if abs(x) >= 1e6 else f"US${x / 1e3:,.0f}k"


def _editor(key, df, **kw):
    base = st.session_state.setdefault(f"ba_{key}_df", df)
    return st.data_editor(base, key=f"ba_{key}_ed", hide_index=True, **kw)


def render(p, fmt, sim_rows, set_pml, base_year=2025):
    st.caption("A broker-standard review of the reinsurance programme in 15 areas. Prices and losses are in US$; "
               "capital is in the display currency. Inputs you add here last for this session: download the Excel file to keep them.")
    structs = B.structures(p)

    # ---------------- inputs that drive the summary (kept in expanders below, read here first)
    losses_df = _losses_df()
    profile_df = _profile_df()
    a = st.session_state
    trend = _num(a.get("ba_trend", 0.0))
    target = int(_num(a.get("ba_target", base_year + 2), base_year + 2))
    z = _num(a.get("ba_z", 0.3), 0.3)
    elr = _num(a.get("ba_elr", 0.0))
    c = _num(a.get("ba_c", 4.0), 4.0)
    basis = a.get("ba_basis", "Experience and exposure rating")

    # ---------------- 1-3 losses, experience and exposure rating
    with st.expander("Losses and experience rating (areas 2)"):
        st.caption("The 2019-2025 net losses from the XoL review. Sizes are restated for inflation, development and currency; "
                   "the layers are applied; then each layer loss is scaled for portfolio growth (a bigger portfolio has more losses, not bigger ones).")
        a1, a2 = st.columns(2)
        a1.number_input("Annual claims inflation (trend)", step=0.01, format="%.3f", key="ba_trend", value=trend)
        a2.number_input("Restate losses to year", step=1, key="ba_target", value=target)
        losses_df = _editor("losses", losses_df, num_rows="dynamic", column_config={
            "Year": st.column_config.NumberColumn("Year", format="%d", step=1),
            "Net loss (US$)": st.column_config.NumberColumn("Net loss (US$)", format="%.0f"),
            "Currency factor": st.column_config.NumberColumn("Currency factor", format="%.3f")})
        st.markdown("**Development factor by loss age** (years from the loss year to the latest data)")
        dev_df = _editor("dev", pd.DataFrame([[1.0] * 9], columns=[f"Age {i}" for i in range(9)]))
        st.markdown("**Premium index by year** (leave blank for no on-levelling)")
        idx_df = _editor("idx", pd.DataFrame([[np.nan] * 9], columns=[str(y) for y in range(base_year - 6, base_year + 3)]))
    with st.expander("Risk profile and exposure rating (areas 1 and 3)"):
        st.caption("Enter the risk profile from the underwriting system. Exposure rating uses MBBEFD (Bernegger) curves and "
                   "is blended with the experience view; with only 10 losses in 7 years, experience gets little weight.")
        a1, a2, a3 = st.columns(3)
        a1.number_input("Expected loss ratio on net subject premium", step=0.01, format="%.3f", key="ba_elr", value=elr)
        a2.number_input("Exposure curve c (Y1 to Y4)", step=0.5, format="%.1f", key="ba_c", value=c,
                        help="c = 4 is large commercial and industrial property. G(0.5) is shown below as a check.")
        a3.number_input("Credibility given to experience (Z)", min_value=0.0, max_value=1.0, step=0.05, key="ba_z", value=z)
        st.caption(f"Curve check: G(0.5) = {B.G(0.5, c):.4f} (share of expected loss below half the MPL).")
        profile_df = _editor("profile", profile_df, column_config={
            "Net share": st.column_config.NumberColumn("Net share", format="%.3f"),
            "MPL % of SI": st.column_config.NumberColumn("MPL % of SI", format="%.2f")})

    losses = [(int(_num(r["Year"])), _num(r["Net loss (US$)"])) for _, r in losses_df.iterrows() if _num(r["Net loss (US$)"]) > 0 and _num(r["Year"]) > 0]
    cur = [_num(r.get("Currency factor", 1), 1) or 1.0 for _, r in losses_df.iterrows() if _num(r["Net loss (US$)"]) > 0 and _num(r["Year"]) > 0]
    dev = [_num(v, 1.0) or 1.0 for v in dev_df.iloc[0].tolist()]
    pidx = {int(k): _num(v) for k, v in idx_df.iloc[0].items() if _num(v) > 0}
    profile = [dict(risks=_num(r["Risks"]), tsi=_num(r["Sum insured 100% (US$)"]), gp=_num(r["Gross premium 100% (US$)"]),
                    share=_num(r["Net share"]), mpl=_num(r["MPL % of SI"], 1.0) or 1.0) for _, r in profile_df.iterrows()]
    el_exp, el_expo, el = {}, {}, {}
    blended = False
    for n, t in structs.items():
        el_exp[n], _ = B.experience_rating(t, losses, trend=trend, target_year=target, base_year=base_year, dev=dev,
                                           premium_index=pidx, cur=cur)
        el_expo[n] = B.exposure_rating(t, profile, elr, c)
        el[n], blended = B.blend(el_exp[n], el_expo[n], z)

    # ---------------- 5 quotes
    with st.expander("Quotes (area 5)"):
        st.caption("Enter each market's quote. The lowest quote is used; without one, the model's indicative price is used.")
        qdf = pd.DataFrame([dict(Structure=n, **{"Atlantic Re": B.QUOTES.get(n, {}).get("Atlantic Re", np.nan), "Market 2": np.nan, "Market 3": np.nan})
                            for n in structs])
        qdf = _editor("quotes", qdf, disabled=["Structure"], column_config={
            k: st.column_config.NumberColumn(k, format="%.0f") for k in ("Atlantic Re", "Market 2", "Market 3")})
    quotes = {r["Structure"]: {k: _num(r[k]) for k in ("Atlantic Re", "Market 2", "Market 3") if _num(r[k]) > 0}
              for _, r in qdf.iterrows()}

    # ---------------- 15 appetite (limits needed for the summary)
    with st.expander("Risk appetite limits and governance (area 15)"):
        st.caption("Proposed tolerances for board approval. Each structure is tested against all five.")
        g1, g2, g3, g4, g5 = st.columns(5)
        lim = dict(
            max_ret_naa=g1.number_input("Max net retention / NAA", value=B.APPETITE["max_ret_naa"], step=0.01, format="%.2f", key="ba_l1"),
            max_1in200_naa=g2.number_input("Max 1-in-200 retained / NAA", value=B.APPETITE["max_1in200_naa"], step=0.05, format="%.2f", key="ba_l2"),
            min_cover_2losses=g3.number_input("Min cover after 2 losses", value=B.APPETITE["min_cover_2losses"], step=0.05, format="%.2f", key="ba_l3"),
            max_1in20_profit=g4.number_input("Max 1-in-20 retained / profit", value=B.APPETITE["max_1in20_profit"], step=0.25, format="%.2f", key="ba_l4"),
            max_netcost_prem=g5.number_input("Max net cost / premium", value=B.APPETITE["max_netcost_prem"], step=0.05, format="%.2f", key="ba_l5"))
        gov = _editor("gov", pd.DataFrame(dict(Item=B.GOVERNANCE, Confirmed=[False] * len(B.GOVERNANCE))), disabled=["Item"])

    # ---------------- decision summary
    st.subheader("Decision summary")
    st.radio("Expected recoveries based on", ["Experience and exposure rating", "Simulation"], horizontal=True, key="ba_basis",
             help="Experience: the 10 historical losses (blended with exposure rating when a risk profile is entered). "
                  "Simulation: the Pareto and catastrophe model behind the solvency answers.")
    rows = B.analyse(p, sim_rows, el, quotes, lim, basis="simulation" if basis == "Simulation" else "blend")
    best = max(rows, key=lambda r: (r["passed"], -(r["capital_1in200"] or 0)))
    o1 = rows[0]
    sim1 = next((s for s in sim_rows if s["structure"] == o1["structure"]), None)
    exp1 = sum(el[o1["structure"]].values())
    st.write(f"**{best['structure']}** passes the most risk-appetite tests ({best['passed']} of 5). "
             f"Under option 1 the loss history gives {_usd(exp1)} a year of expected recoveries"
             + (f" and the simulation {_usd(sim1['sim_recoveries_usd'])}" if sim1 else "")
             + ": the 10 losses contain no catastrophe and a thin tail, so the true figure is uncertain."
             + ("" if blended else " No risk profile is entered yet, so the rating view is experience only."))
    summ = pd.DataFrame([{
        "Structure": r["structure"], "Price": _usd(r["price"]), "Source": r["source"],
        "Expected recoveries": _usd(r["recoveries"]), "Net cost": _usd(r["net_cost"]),
        "Net cost / premium": f"{r['net_cost_prem']:.0%}" if r["net_cost_prem"] is not None else "n/a",
        "Cover": f"{r['cover']:.0%}", "Cover after 2 losses": f"{r['cover_2losses']:.0%}",
        "1-in-20 retained": _usd(r["retained_1in20"]), "1-in-200 retained": _usd(r["retained_1in200"]),
        "Capital at 1-in-200": fmt.m(r["capital_1in200"]) if r["capital_1in200"] is not None else "n/a",
        "Tests passed": f"{r['passed']} of 5"} for r in rows])
    st.dataframe(summ, hide_index=True)
    st.caption("Cover is the Forecast Year 1 with no stress scenario. 'After 2 losses' adds two losses at the main retention, "
               "including any buy-down reinstatement and tax. Retained cost is retained losses plus reinstatement premiums "
               "from the simulation, excluding the premium itself.")
    st.plotly_chart(tradeoff_chart(rows, fmt.k, fmt.unit), config=CFG)

    with st.expander("Test results by structure"):
        t = pd.DataFrame([{
            "Structure": r["structure"],
            "Net retention / NAA": f"{r['tests']['ret_naa']:.1%}",
            "1-in-200 retained / NAA": f"{r['tests']['r200_naa']:.1%}" if r["tests"]["r200_naa"] is not None else "n/a",
            "Cover after 2 losses": f"{r['tests']['cover2']:.0%}",
            "1-in-20 retained / profit": f"{r['tests']['r20_profit']:.1f}x" if r["tests"]["r20_profit"] is not None else "n/a (no profit)",
            "Net cost / premium": f"{r['tests']['netcost_prem']:.0%}" if r["tests"]["netcost_prem"] is not None else "n/a",
            "Passed": r["passed"]} for r in rows])
        st.dataframe(t, hide_index=True)
        st.caption(f"Profit is the Forecast Year 1 Botswana result before reinsurance plus investment income: {fmt.m(rows[0]['profit'])}.")

    # ---------------- remaining areas
    with st.expander("Layer detail (area 6)"):
        pick = st.selectbox("Structure", list(structs), key="ba_layer_pick")
        r = next(x for x in rows if x["structure"] == pick)
        ld = B.layer_detail(structs[pick], p.egnpi, el[pick], r["price"])
        st.dataframe(pd.DataFrame([{"Band": x["band"], "Attachment": f"{x['attachment']:,.0f}", "Limit": f"{x['limit']:,.0f}",
                                    "Premium": f"{x['premium']:,.0f}", "Rate on line": f"{x['rol']:.2%}" if x["rol"] else "",
                                    "Payback (years)": f"{x['payback']:.1f}" if x["payback"] else "",
                                    "Expected loss": f"{x['expected_loss']:,.0f}",
                                    "Expected loss ratio": f"{x['loss_ratio']:.0%}" if x["loss_ratio"] is not None else ""} for x in ld]),
                     hide_index=True)

    with st.expander("Catastrophe accumulations and disaster scenarios (area 4)"):
        st.caption("Enter EI's exposure by zone and damage ratios. The 1-in-200 PML can replace the model's PML assumption.")
        zdf = _editor("zones", pd.DataFrame(dict(Zone=B.ZONES, **{"Sum insured 100% (US$)": [np.nan] * 8, "Net share": [np.nan] * 8,
                                                                  "Damage 1-in-100": [np.nan] * 8, "Damage 1-in-200": [np.nan] * 8})),
                      disabled=["Zone"])
        agg = st.radio("Aggregate zones by", ["Largest single zone", "Sum of zones"], horizontal=True, key="ba_agg")
        zones = [dict(zone=r["Zone"], tsi=_num(r["Sum insured 100% (US$)"]), share=_num(r["Net share"]),
                      d100=_num(r["Damage 1-in-100"]), d200=_num(r["Damage 1-in-200"])) for _, r in zdf.iterrows()]
        p100, p200, _ = B.cat_pml(zones, "largest" if agg.startswith("Largest") else "sum")
        top = max(a + l for a, l, _ in p.layers)
        if p200 > 0:
            st.write(f"PML: {_usd(p100)} at 1-in-100 and {_usd(p200)} at 1-in-200, against a programme top of {_usd(top)} "
                     + ("(headroom)." if p200 <= top else f"(shortfall {_usd(p200 - top)})."))
            st.button(f"Use {_usd(p200)} as the model's 1-in-200 PML", on_click=set_pml, args=(p200,))
        else:
            st.write(f"No catastrophe data yet. The model assumes a 1-in-200 PML of {_usd(p.pml)}.")
        rdf = _editor("rds", pd.DataFrame(dict(Scenario=[n for n, _ in B.RDS], Zone=[z for _, z in B.RDS],
                                               **{"Affected net exposure (US$)": [np.nan] * len(B.RDS), "Damage ratio": [np.nan] * len(B.RDS)})),
                      disabled=["Scenario"])
        rds = [dict(name=r["Scenario"], exposure=_num(r["Affected net exposure (US$)"]), damage=_num(r["Damage ratio"])) for _, r in rdf.iterrows()]
        res = [x for x in B.rds_results(rds, dict(ret=p.ret, bdL=p.bdL, bdP=p.bdP, layers=p.layers), p) if x["loss"] > 0]
        if res:
            st.dataframe(pd.DataFrame([{"Scenario": x["name"], "Net loss": _usd(x["loss"]), "Retained": _usd(x["retained"]),
                                        "Recovered": _usd(x["recovered"]), "Above the top": _usd(x["uncovered"]),
                                        "Reinstatement premium": _usd(x["reinstatement"])} for x in res]), hide_index=True)

    with st.expander("Premium base (area 9)"):
        a1, a2, a3 = st.columns(3)
        dep = a1.number_input("Minimum and deposit (% of premium at EGNPI)", value=0.9, step=0.05, format="%.2f", key="ba_dep")
        cov = a2.number_input("NWP, XoL-covered classes (US$)", value=B.PREMIUM_BASES["Net written premium, XoL-covered classes (GR1 2025)"],
                              step=10_000.0, format="%.0f", key="ba_cov")
        nep = a3.number_input("NEP per XoL review (US$)", value=B.PREMIUM_BASES["Net earned premium per XoL review"], step=10_000.0,
                              format="%.0f", key="ba_nep")
        rate, deposit, pb = B.premium_bases(p, dep, {"Net written premium, XoL-covered classes (GR1 2025)": cov,
                                                     "Net earned premium per XoL review": nep})
        st.write(f"Adjustable rate {rate:.2%} of GNPI; deposit premium {_usd(deposit)}.")
        st.dataframe(pd.DataFrame([{"Possible premium base": x["base"], "GNPI": _usd(x["gnpi"]), "Adjusted premium": _usd(x["premium"]),
                                    "Due above deposit": _usd(x["additional"]),
                                    "vs EGNPI": f"{x['vs_egnpi']:+.0%}" if x["vs_egnpi"] is not None else ""} for x in pb]), hide_index=True)
        st.selectbox("Agreed GNPI definition", ["Not agreed"] + [x["base"] for x in pb], key="ba_base")

    with st.expander("Terms and conditions (area 10)"):
        terms_df = _editor("terms", pd.DataFrame([dict(Term=t, Expiring=e, Renewal=r, Comment="", Status="To confirm") for t, e, r in B.TERMS]),
                           disabled=["Term"], column_config={"Status": st.column_config.SelectboxColumn("Status", options=STATUS)})

    with st.expander("Security: reinsurer panel (area 11)"):
        a1, a2 = st.columns(2)
        minr = a1.selectbox("Minimum acceptable rating (S&P scale)", B.RATINGS, index=B.RATINGS.index("A-"), key="ba_minr")
        maxs = a2.number_input("Maximum share for any one reinsurer", value=0.5, step=0.05, format="%.2f", key="ba_maxs")
        panel_df = _editor("panel", pd.DataFrame(dict(Reinsurer=["Atlantic Re"], Share=[np.nan], Rating=[None], Agency=[None],
                                                      **{"NBFIRA permitted": [None], "Collateral": [None]})), num_rows="dynamic",
                           column_config={"Rating": st.column_config.SelectboxColumn("Rating", options=B.RATINGS),
                                          "NBFIRA permitted": st.column_config.SelectboxColumn("NBFIRA permitted", options=["Y", "N"]),
                                          "Collateral": st.column_config.SelectboxColumn("Collateral", options=["Y", "N"]),
                                          "Share": st.column_config.NumberColumn("Share", format="%.2f")})
        panel = [dict(share=_num(r["Share"]), rating=r["Rating"], permitted=r["NBFIRA permitted"]) for _, r in panel_df.iterrows() if _num(r["Share"]) > 0]
        sec = B.security_summary(panel, minr, maxs)
        st.write("No shares entered yet." if not panel else
                 f"Placed {sec['total']:.0%}; largest share {sec['largest']:.0%}; below {minr}: {sec['below_min']:.0%}; "
                 f"unrated: {sec['unrated']:.0%}; not confirmed as NBFIRA-permitted: {sec['not_permitted']:.0%}. "
                 + ("Within policy." if sec["ok"] else "Outside policy."))

    with st.expander("Transition from the group programme (area 12)"):
        a1, a2 = st.columns(2)
        b_old = a1.selectbox("Expiring programme basis", ["", "Losses occurring", "Risks attaching"], key="ba_bold")
        b_new = a2.selectbox("Renewal programme basis", ["", "Losses occurring", "Risks attaching"], key="ba_bnew")
        a1, a2, a3 = st.columns(3)
        gp = a1.number_input("Group XoL premium, all entities (US$)", value=571_500.0, step=1_000.0, format="%.0f", key="ba_gp")
        share = a2.number_input("EI's share of the group premium", value=0.0, step=0.05, format="%.2f", key="ba_eishare")
        bd = a3.number_input("Buy-down premium (US$)", value=219_297.0, step=1_000.0, format="%.0f", key="ba_bd")
        tr = B.transition(b_old, b_new, gp, share, bd, rows[0]["price"])
        st.write(tr["test"] + ". " + (f"EI's true expiring cost is {_usd(tr['true_cost'])}; option 1 changes it by {_usd(tr['change'])}."
                                       if tr["true_cost"] else "Enter EI's share to see its true expiring cost."))

    with st.expander("Alternative structures (area 13)"):
        alts_df = _editor("alts", pd.DataFrame([dict(Structure=n, Purpose=pp, **{"Indicative cost (US$)": np.nan, "PCT relief": np.nan},
                                                     Status="Not tested") for n, pp in B.ALTERNATIVES]),
                          disabled=["Structure", "Purpose"], column_config={"Status": st.column_config.SelectboxColumn("Status", options=ALT_STATUS)})

    with st.expander("Market context (area 14)"):
        l1 = B.layer_detail(dict(ret=p.ret, bdL=p.bdL, bdP=p.bdP, layers=p.layers), p.egnpi, {}, rows[0]["price"] if rows else None)
        mk_df = _editor("market", pd.DataFrame(dict(Item=[f"{x['band']} rate on line" for x in l1 if x["band"] != "Buy-down"]
                                                    + ["Risk-adjusted price change, African property", "Risk-adjusted price change, African catastrophe"],
                                                    Ours=[round(x["rol"], 4) for x in l1 if x["band"] != "Buy-down"] + [np.nan, np.nan],
                                                    Benchmark=[np.nan] * (len([x for x in l1 if x["band"] != "Buy-down"]) + 2),
                                                    Source=["[broker 1/1/2027 renewal report]"] * (len([x for x in l1 if x["band"] != "Buy-down"]) + 2))),
                        disabled=["Item", "Ours"])

    # ---------------- readiness tracker
    state = dict(profile=any(x["tsi"] > 0 for x in profile), trended=bool(trend or pidx or any(d != 1 for d in dev)),
                 elr=elr > 0, zones=p200 > 0, quoted=sum(1 for n in structs if quotes.get(n)), n_options=len(structs),
                 base_agreed=st.session_state.get("ba_base", "Not agreed") != "Not agreed",
                 terms_ok=int((terms_df["Status"] == "Confirmed").sum()), terms_n=len(terms_df),
                 panel=bool(panel), panel_ok=bool(sec["ok"]), transition=bool(b_old and b_new and share > 0),
                 alts=int((alts_df["Status"] != "Not tested").sum()), alts_n=len(alts_df),
                 bench=int(mk_df["Benchmark"].apply(lambda v: _num(v) != 0).sum()),
                 gov=int(gov["Confirmed"].fillna(False).astype(bool).sum()), gov_n=len(gov))
    ready = B.readiness(state)
    st.subheader("How far each area has got")
    st.dataframe(pd.DataFrame(ready, columns=["Area", "Status", "Note"]), hide_index=True)
    st.download_button("Download the programme analysis (Excel)",
                       _excel(rows, ready, terms_df, panel_df, alts_df, gov, losses_df, el, structs, fmt),
                       file_name="Programme analysis.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def _losses_df():
    return st.session_state.get("ba_losses_df", pd.DataFrame(
        [dict(Loss=f"Loss {i + 1}", Year=y, **{"Net loss (US$)": a, "Currency factor": 1.0}) for i, (y, a) in enumerate(B.LOSSES)]))


def _profile_df():
    bands_ = [(0, 250e3), (250e3, 500e3), (500e3, 1e6), (1e6, 2e6), (2e6, 3e6), (3e6, 5e6), (5e6, 7.5e6), (7.5e6, 10e6),
              (10e6, 15e6), (15e6, 25e6), (25e6, 50e6), (50e6, 100e6)]
    return st.session_state.get("ba_profile_df", pd.DataFrame([{"From (US$)": f, "To (US$)": t, "Risks": np.nan,
                                                                 "Sum insured 100% (US$)": np.nan, "Gross premium 100% (US$)": np.nan,
                                                                 "Net share": np.nan, "MPL % of SI": 1.0} for f, t in bands_]))


def _excel(rows, ready, terms_df, panel_df, alts_df, gov, losses_df, el, structs, fmt):
    wb = Workbook()
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="101418")

    def sheet(title, df):
        ws = wb.create_sheet(title)
        ws.append(list(df.columns))
        for c in ws[1]:
            c.font, c.fill = head, fill
        for r in df.itertuples(index=False):
            ws.append([None if (isinstance(v, float) and np.isnan(v)) else v for v in r])
        for i, col in enumerate(df.columns, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = max(12, min(60, len(str(col)) + 4))
    wb.remove(wb.active)
    sheet("Decision summary", pd.DataFrame([{
        "Structure": r["structure"], "Price US$": r["price"], "Source": r["source"], "Expected recoveries US$": r["recoveries"],
        "Expected reinstatements US$": r["reinstatements"], "Net cost US$": r["net_cost"], "Net cost / premium": r["net_cost_prem"],
        "Cover": r["cover"], "Cover after 1 loss": r["cover_1loss"], "Cover after 2 losses": r["cover_2losses"],
        "1-in-20 retained US$": r["retained_1in20"], "1-in-200 retained US$": r["retained_1in200"],
        f"Capital at 1-in-200 ({fmt.unit})": fmt.k(r["capital_1in200"]) if r["capital_1in200"] is not None else None,
        "Tests passed (of 5)": r["passed"]} for r in rows]))
    sheet("Readiness", pd.DataFrame(ready, columns=["Area", "Status", "Note"]))
    sheet("Expected layer losses", pd.DataFrame([dict(Structure=n, Band=k, **{"Expected annual loss US$": v})
                                                  for n in structs for k, v in el[n].items()]))
    sheet("Losses", losses_df)
    sheet("Terms", terms_df)
    sheet("Security panel", panel_df)
    sheet("Alternatives", alts_df)
    sheet("Governance", gov)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
