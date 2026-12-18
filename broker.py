"""Reinsurance programme analysis: the 15 areas of a broker-standard review.

Ported from the Broker_Analysis tab of the Emeritus workbook, with two changes:
- on-levelling for portfolio growth scales the layer losses (more losses), not the loss sizes;
- bad-year costs come from the simulation, not from hand-built return-period years.
Nothing here depends on Streamlit.
"""
from dataclasses import replace
import math

import numpy as np

from model import REG, STRUCTURES, apply_programme, deterministic, ri_terms

# ---------------------------------------------------------------- defaults (Emeritus, XoL review 2019-2025)
LOSSES = [  # year, net loss US$ (net of proportional), currency factor
    (2023, 703_493.00), (2024, 341_275.38), (2025, 293_409.04), (2022, 129_541.38), (2020, 81_887.62),
    (2020, 70_561.78), (2023, 65_520.94), (2023, 64_001.23), (2021, 59_728.21), (2019, 53_939.16),
]
EXPERIENCE_YEARS = 7
ZONES = ["Gaborone and south-east", "Francistown and north-east", "Maun / Okavango", "Kasane / Chobe",
         "Central (Palapye, Selebi-Phikwe, Orapa)", "Rest of Botswana", "Namibia", "Other countries"]
RDS = [("Severe flash flood, Gaborone", "Gaborone and south-east"),
       ("Large hailstorm, Gaborone and south-east", "Gaborone and south-east"),
       ("Okavango / Chobe flood affecting lodges", "Maun / Okavango"),
       ("Wildfire, northern lodges", "Kasane / Chobe"),
       ("Earthquake (as 2017 central Botswana M6.5)", "Central (Palapye, Selebi-Phikwe, Orapa)"),
       ("Regional cyclone (cedant exposures in Mozambique)", "Other countries")]
TERMS = [  # term, expiring, renewal (Atlantic Re 2027)
    ("Period and basis (losses occurring / risks attaching)", "", "[confirm]"),
    ("Classes covered", "", "Property, Engineering, Marine, Bond, Accident"),
    ("Territorial scope", "", "[confirm]"),
    ("Structure", "3m xs 200k group programme with buy-down", "14.8m xs 200k in 4 layers"),
    ("Reinstatements", "", "L1 3, L2 2, L3 1, L4 1, all at 100%"),
    ("Reinstatement premium basis (pro rata as to amount / time)", "", "[confirm]"),
    ("Premium basis", "", "Adjustable 17.95% of GNPI; minimum and deposit 90%"),
    ("Hours clause (catastrophe event definition)", "", "[confirm]"),
    ("Annual aggregate deductible", "", "None stated"),
    ("Cyber exclusion", "", "[confirm]"),
    ("Communicable disease exclusion", "", "[confirm]"),
    ("Political violence / SRCC / terrorism", "", "[confirm]"),
    ("Sanctions clause", "", "[confirm]"),
    ("War and nuclear exclusions", "", "[confirm]"),
    ("Claims notification and co-operation", "", "[confirm]"),
    ("Premium payment warranty", "", "[confirm]"),
    ("Currency and rate of exchange clause", "", "USD [confirm conversion clause]"),
]
ALTERNATIVES = [
    ("Aggregate stop loss on the retained book", "Caps the annual cost of retained losses"),
    ("Annual aggregate deductible on Layer 1", "Lowers Layer 1 premium by retaining frequency"),
    ("Capital-relief quota share (rated reinsurer)", "Cuts PCT quickly while capital is rebuilt"),
    ("Multi-year (2-3 year) XoL", "Price stability through recapitalisation"),
    ("Separate risk and catastrophe programmes", "Cleaner pricing and reinstatements by peril"),
    ("Intra-group quota share to the best-rated entity", "Moves risk, not cash, across the group"),
    ("Parametric catastrophe cover (flood, drought)", "Fast liquidity after events"),
]
GOVERNANCE = [
    "Board has approved a reinsurance strategy and risk appetite",
    "Programme tested against the ORSA and capital plan",
    "Catastrophe exposure reported to the board at least yearly",
    "Reinsurer security policy approved, consistent with NBFIRA rules",
    "Renewal recommendation includes broker analysis and alternatives",
]
RATINGS = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-", "B+", "B", "B-", "CCC"]
APPETITE = dict(max_ret_naa=0.05, max_1in200_naa=0.25, min_cover_2losses=1.25, max_1in20_profit=1.0, max_netcost_prem=0.6)
QUOTES = {"Atlantic Re quote, US$200k retention": {"Atlantic Re": 338_976.0}}
PREMIUM_BASES = {  # label: US$ (None = derived)
    "EGNPI per Atlantic Re quote": None,
    "Net written premium, all classes (GR1 2025)": None,
    "Net written premium, XoL-covered classes (GR1 2025)": 4_160_846.0,
    "Net earned premium per XoL review": 6_920_000.0,
    "Business plan net written premium, Year 1": None,
}


# ---------------------------------------------------------------- structures
def _norm(terms):
    return (float(terms["ret"]), float(terms.get("bdL", 0)), float(terms.get("bdP", 0)),
            tuple(tuple(float(v) for v in x) for x in terms["layers"]))


def structures(p, custom_name="Your structure (current inputs)"):
    """The six workbook structures, plus the current inputs when they match none of them."""
    out = {n: dict(t[0]) for n, t in STRUCTURES.items()}
    cur = dict(ret=p.ret, bdL=p.bdL, bdP=p.bdP, layers=[tuple(x) for x in p.layers])
    if _norm(cur) not in {_norm(s) for s in out.values()}:
        out[custom_name] = cur
    return out


def bands(terms):
    """(label, attachment, limit) for each layer and the buy-down band."""
    b = [(f"Layer {i}", a, l) for i, (a, l, _) in enumerate(terms["layers"], 1) if l > 0]
    if terms.get("bdL", 0) > 0:
        b.append(("Buy-down", terms["ret"] - terms["bdL"], terms["bdL"]))
    return b


def indicative_price(terms, egnpi):
    return sum(r for _, _, r in terms["layers"]) * egnpi + terms.get("bdP", 0.0)


# ---------------------------------------------------------------- 2. experience rating
def as_if_losses(losses, trend=0.0, target_year=2027, base_year=2025, dev=None, cur=None):
    """Restate each loss size for inflation, development and currency (not portfolio size)."""
    dev = dev or [1.0] * 9
    out = []
    for i, (yr, amt) in enumerate(losses):
        age = min(len(dev) - 1, max(0, base_year - int(yr)))
        cf = 1.0 if cur is None else cur[i]
        out.append(amt * cf * (1 + trend) ** (target_year - yr) * dev[age])
    return out


def onlevel_factor(yr, target_year, premium_index):
    """Portfolio-size adjustment: target-year premium / loss-year premium (1 when not given)."""
    if not premium_index:
        return 1.0
    a, b = premium_index.get(int(target_year)), premium_index.get(int(yr))
    return a / b if a and b else 1.0


def experience_rating(terms, losses, years=EXPERIENCE_YEARS, trend=0.0, target_year=2027, base_year=2025,
                      dev=None, premium_index=None, cur=None):
    """Expected annual loss to each band. Sizes are trended first, the layers applied, then each
    layer loss is scaled for portfolio growth (more losses, not bigger ones)."""
    asif = as_if_losses(losses, trend, target_year, base_year, dev, cur)
    out = {}
    for lab, a, l in bands(terms):
        tot = 0.0
        for (yr, _), x in zip(losses, asif):
            tot += min(max(x - a, 0.0), l) * onlevel_factor(yr, target_year, premium_index)
        out[lab] = tot / years
    return out, asif


# ---------------------------------------------------------------- 3. exposure rating (MBBEFD)
def mbbefd(c):
    b = math.exp(3.1 - 0.15 * c * (1 + c))
    g = math.exp((0.78 + 0.12 * c) * c)
    return b, g


def G(x, c):
    """Bernegger (MBBEFD) exposure curve: share of expected loss below x (as a share of MPL)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    b, g = mbbefd(c)
    if abs(g - 1) < 1e-12:
        return x
    if abs(b - 1) < 1e-12:
        return math.log(1 + (g - 1) * x) / math.log(g)
    if abs(g * b - 1) < 1e-12:
        return (1 - b ** x) / (1 - b)
    return math.log(((g - 1) * b + (1 - g * b) * b ** x) / (1 - b)) / math.log(g * b)


def profile_rows(profile):
    """Turn a risk profile (n, TSI 100%, GP 100%, net share, MPL % of SI) into (avg net MPL, net subject premium)."""
    out = []
    for r in profile:
        n, tsi, gp = r.get("risks") or 0, r.get("tsi") or 0, r.get("gp") or 0
        share, mpl = r.get("share") or 0, (r.get("mpl") if r.get("mpl") not in (None, "") else 1.0)
        if n > 0 and tsi > 0 and share > 0:
            out.append((tsi / n * share * mpl, gp * share))
    return out


def exposure_rating(terms, profile, elr, c=4.0):
    rows = profile_rows(profile)
    out = {}
    for lab, a, l in bands(terms):
        tot = 0.0
        for m, prem in rows:
            if m > 0 and prem > 0 and elr:
                tot += prem * elr * (G(min((a + l) / m, 1), c) - G(min(a / m, 1), c))
        out[lab] = tot
    return out


def blend(exp_el, expo_el, z):
    """Credibility blend; falls back to experience alone when there is no exposure view."""
    if sum(expo_el.values()) <= 0:
        return dict(exp_el), False
    return {k: z * exp_el[k] + (1 - z) * expo_el.get(k, 0.0) for k in exp_el}, True


# ---------------------------------------------------------------- 4. catastrophe
def cat_pml(zones, aggregation="largest"):
    """zones: list of dicts with tsi, share, d100, d200. Returns (pml100, pml200, per-zone rows)."""
    rows = []
    for z in zones:
        net = (z.get("tsi") or 0) * (z.get("share") or 0)
        rows.append(dict(zone=z.get("zone"), net=net, pml100=net * (z.get("d100") or 0), pml200=net * (z.get("d200") or 0)))
    agg = (lambda v: max(v, default=0.0)) if aggregation == "largest" else sum
    return agg([r["pml100"] for r in rows]), agg([r["pml200"] for r in rows]), rows


def rds_results(rds, terms, p):
    q = replace(p, **terms)
    ri = ri_terms(q)
    out = []
    for r in rds:
        loss = (r.get("exposure") or 0) * (r.get("damage") or 0)
        k, rp = apply_programme(np.array([[loss]]), q, ri)
        out.append(dict(name=r.get("name"), loss=loss, retained=float(k[0]), recovered=loss - float(k[0]),
                        uncovered=max(0.0, loss - ri["top"]), reinstatement=float(rp[0])))
    return out


# ---------------------------------------------------------------- 5-8. pricing, cost, capital, appetite
def price_used(name, terms, egnpi, quotes):
    q = {k: v for k, v in (quotes.get(name) or {}).items() if v and v > 0}
    if q:
        best = min(q, key=q.get)
        return q[best], f"Quoted ({best})", len(q)
    return indicative_price(terms, egnpi), "Indicative", 0


def analyse(p, sim_rows, el_by_structure, quotes, appetite=None, basis="blend"):
    """Decision table: one row per structure.

    el_by_structure: {name: {band: expected annual loss}} from the rating basis chosen.
    sim_rows: compare_structures output (simulation), used for bad-year costs and as the
    alternative 'simulation' basis for expected recoveries.
    """
    appetite = {**APPETITE, **(appetite or {})}
    fx = p.fx
    sim = {r["structure"]: r for r in sim_rows}
    R = p.reg or REG
    rows = []
    for name, terms in structures(p).items():
        price, source, nq = price_used(name, terms, p.egnpi, quotes)
        ind = indicative_price(terms, p.egnpi)
        scale = price / ind if ind else 1.0
        el = el_by_structure.get(name, {})
        if basis == "simulation" and name in sim:
            rec = sim[name]["sim_recoveries_usd"]
            reinst = sim[name]["sim_reinst_usd"] * scale
        else:
            rec = sum(el.values())
            reinst = 0.0
            for lab, a, l in bands(terms):
                if lab == "Buy-down":
                    reinst += el.get(lab, 0.0) / l * terms["bdP"] * scale
                else:
                    rate = dict((f"Layer {i}", r) for i, (_, _, r) in enumerate(terms["layers"], 1))[lab]
                    reinst += el.get(lab, 0.0) / l * rate * p.egnpi * scale
        net_cost = price + reinst - rec
        # capital, Forecast basis: base case (no scenario) with this structure
        q = replace(p, **terms, **{k: 0.0 for k in ("sc_vol", "sc_rate", "sc_lr", "L1", "L2", "L3", "Lcat",
                                                     "coll", "woA", "woI", "subV", "zepV", "inj_usd")}, shock_year=1, ri2="")
        _, d0 = deterministic(q)
        _, d2 = deterministic(replace(q, L1=terms["ret"], L2=terms["ret"]))
        naa, pct = d0[0]["NAA"], d0[0]["PCT"]
        profit = d0[0]["UW"] + d0[0]["xol"] + d0[0]["kept"] + d0[0]["rp"] + d0[0]["inv"]   # pre-reinsurance
        net_ret = (terms["ret"] - terms.get("bdL", 0.0))
        s = sim.get(name)
        r20 = s["retained_1in20_usd"] if s else None
        r200 = s["retained_1in200_usd"] if s else None
        cap200 = s["capital_1in200"] if s else None
        tests = dict(
            ret_naa=net_ret * fx / 1000 / naa if naa > 0 else float("inf"),
            r200_naa=(r200 * fx / 1000 / naa) if (r200 is not None and naa > 0) else None,
            cover2=d2[0]["cover"],
            r20_profit=(r20 * fx / 1000 / profit) if (r20 is not None and profit > 0) else None,
            netcost_prem=net_cost / price if price else None,
        )
        passed = sum([
            tests["ret_naa"] <= appetite["max_ret_naa"],
            tests["r200_naa"] is not None and tests["r200_naa"] <= appetite["max_1in200_naa"],
            tests["cover2"] >= appetite["min_cover_2losses"],
            tests["r20_profit"] is not None and tests["r20_profit"] <= appetite["max_1in20_profit"],
            tests["netcost_prem"] is not None and tests["netcost_prem"] <= appetite["max_netcost_prem"],
        ])
        rows.append(dict(structure=name, price=price, source=source, quotes=nq, recoveries=rec, reinstatements=reinst,
                         net_cost=net_cost, loss_ratio=rec / price if price else None, net_cost_prem=tests["netcost_prem"],
                         naa=naa, pct=pct, cover=d0[0]["cover"], cover_1loss=deterministic(replace(q, L1=terms["ret"]))[1][0]["cover"],
                         cover_2losses=tests["cover2"], retained_1in20=r20, retained_1in200=r200, capital_1in200=cap200,
                         profit=profit, tests=tests, passed=passed, net_retention=net_ret))
    return rows


def layer_detail(terms, egnpi, el, price=None):
    """Premium, rate on line, payback and expected loss ratio for each band."""
    ind = indicative_price(terms, egnpi)
    scale = (price / ind) if (price and ind) else 1.0
    out = []
    for i, (lab, a, l) in enumerate(bands(terms)):
        prem = (terms["bdP"] if lab == "Buy-down" else terms["layers"][i][2] * egnpi) * scale
        exp_l = el.get(lab, 0.0)
        out.append(dict(band=lab, attachment=a, limit=l, premium=prem, rol=prem / l if l else None,
                        payback=l / prem if prem else None, expected_loss=exp_l, loss_ratio=exp_l / prem if prem else None))
    return out


# ---------------------------------------------------------------- 9. premium base
def premium_bases(p, deposit=0.9, overrides=None):
    terms = dict(ret=p.ret, bdL=p.bdL, bdP=p.bdP, layers=p.layers)
    rate = sum(r for _, _, r in terms["layers"])
    R = p.reg or REG
    vals = dict(PREMIUM_BASES)
    vals["EGNPI per Atlantic Re quote"] = p.egnpi
    vals["Net written premium, all classes (GR1 2025)"] = R["NWP0"] * 1000 / p.fx
    vals["Business plan net written premium, Year 1"] = R["NWP0"] * (1 + p.grow) * 1000 / p.fx
    vals.update({k: v for k, v in (overrides or {}).items() if v})
    dep = rate * p.egnpi * deposit
    rows = [dict(base=k, gnpi=v, premium=rate * v, additional=max(0.0, rate * v - dep),
                 vs_egnpi=v / p.egnpi - 1 if p.egnpi else None) for k, v in vals.items() if v]
    return rate, dep, rows


# ---------------------------------------------------------------- 11-12. security and transition
def security_summary(panel, min_rating="A-", max_share=0.5):
    lim = RATINGS.index(min_rating) if min_rating in RATINGS else 6
    tot = sum((r.get("share") or 0) for r in panel)
    big = max([(r.get("share") or 0) for r in panel], default=0)
    below = sum((r.get("share") or 0) for r in panel if r.get("rating") in RATINGS and RATINGS.index(r["rating"]) > lim)
    unrated = sum((r.get("share") or 0) for r in panel if r.get("rating") not in RATINGS)
    notperm = sum((r.get("share") or 0) for r in panel if str(r.get("permitted") or "").upper() != "Y")
    return dict(total=tot, largest=big, below_min=below, unrated=unrated, not_permitted=notperm,
                ok=(tot > 0 and big <= max_share and below == 0 and unrated == 0 and notperm == 0) if panel else None)


def transition(expiring_basis, renewal_basis, group_premium, ei_share, buydown, renewal_price):
    if not expiring_basis or not renewal_basis:
        test = "Enter both bases"
    elif expiring_basis == "Losses occurring" and renewal_basis == "Risks attaching":
        test = "Overlap: risks written in the old year are covered twice for losses next year; check the price allows for it"
    elif expiring_basis == "Risks attaching" and renewal_basis == "Losses occurring":
        test = "Overlap: old-year risks are run off under the expiring cover and also covered by the new one"
    elif expiring_basis == renewal_basis:
        test = "No gap or overlap from the basis"
    else:
        test = "Check"
    true_cost = (group_premium * ei_share + buydown) if ei_share else None
    return dict(test=test, true_cost=true_cost, change=(renewal_price - true_cost) if true_cost else None)


# ---------------------------------------------------------------- readiness
def readiness(state):
    """Status of the 15 areas: (area, status, note). status in Done / Partial / Missing."""
    s = state
    def st(ok, part=False):
        return "Done" if ok else ("Partial" if part else "Missing")
    nq, nopt = s["quoted"], s["n_options"]
    return [
        ("1. Exposure profile", st(s["profile"]), "Risk profile by sum-insured band" if not s["profile"] else "Entered"),
        ("2. Experience rating", st(s["trended"], True), "Losses loaded; trend and on-level inputs pending" if not s["trended"] else "Losses trended"),
        ("3. Exposure rating", st(s["profile"] and s["elr"]), "Needs the risk profile and an expected loss ratio"),
        ("4. Catastrophe", st(s["zones"]), "Accumulations by zone" if not s["zones"] else "PML calculated"),
        ("5. Option pricing", st(nq >= nopt, nq > 0), f"{nq} of {nopt} options quoted"),
        ("6. Cost versus benefit", st(nq >= nopt, True), "Calculated" + ("" if nq >= nopt else ", partly on indicative prices")),
        ("7. Earnings volatility", "Done", "From the simulation"),
        ("8. Capital", "Done", "Forecast basis (GR1; audited basis differs)"),
        ("9. Premium base", st(s["base_agreed"]), "Definition agreed" if s["base_agreed"] else "Definition not agreed"),
        ("10. Terms and conditions", st(s["terms_ok"] == s["terms_n"], s["terms_ok"] > 0), f"{s['terms_ok']} of {s['terms_n']} confirmed"),
        ("11. Security", st(s["panel_ok"], s["panel"]), "Panel entered" if s["panel"] else "Panel not provided"),
        ("12. Transition from group cover", st(s["transition"]), "Bases and EI share entered" if s["transition"] else "Enter both bases and EI's share"),
        ("13. Alternatives", st(s["alts"] == s["alts_n"], s["alts"] > 0), f"{s['alts']} of {s['alts_n']} assessed"),
        ("14. Market context", st(s["bench"] >= 4, s["bench"] > 0), f"{s['bench']} benchmarks entered"),
        ("15. Governance", st(s["gov"] == s["gov_n"], s["gov"] > 0), f"{s['gov']} of {s['gov_n']} confirmed"),
    ]
