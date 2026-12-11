"""Emeritus solvency and reinsurance model (company level).

Replicates the Excel workbook: 31 Dec 2025 GR1 opening position, three-year
projection, NBFIRA IPR3G prescribed capital target, and a Monte Carlo
simulation of large losses, catastrophes, market and asset risk.
Amounts are in P'000 unless a name ends in _usd.
"""
from dataclasses import dataclass, field, replace
import numpy as np

# 2025 opening position and fixed workbook factors
REG = dict(
    NWP0=59962, NEP0=58092, GWP0=104143, UPRg0=11784, LR=0.377737, COM=17340 / 59962,
    EXP0=18422, ELAS=0.5, cash=47954, admD=24928, inD=16966, rec=16365, oth=5451, ico=913,
    eqp=2154, sub=151009, zep=75877, UPR=15924, OCR=23952, due=32648, pay=14675,
    IRC0=18207.23, MER0=6379, MERo=3779, FLOOR=5000, MINC=1.25, mC=0.0, mO=0.35,
    subPr=10669, subAdm=0.3, NWPplan1=59962, ADJ=-2099.7,
)


@dataclass
class Params:
    # scenario (persisting from the shock year)
    shock_year: int = 1
    sc_vol: float = 0.0
    sc_rate: float = 0.0
    sc_lr: float = 0.0
    # one-off losses in the shock year, US$
    L1: float = 0.0
    L2: float = 0.0
    L3: float = 0.0
    Lcat: float = 0.0
    # balance sheet shocks in the shock year
    coll: float = 0.0
    woA: float = 0.0
    woI: float = 0.0
    subV: float = 0.0
    zepV: float = 0.0
    inj_usd: float = 0.0
    # reinsurance
    ret: float = 200_000
    bdL: float = 0.0
    bdP: float = 0.0
    layers: list = field(default_factory=lambda: [
        (200_000, 1_000_000, 0.0875), (1_200_000, 2_000_000, 0.047),
        (3_200_000, 4_000_000, 0.025), (7_200_000, 7_800_000, 0.02)])
    egnpi: float = 1_888_443
    pml: float = 15_000_000
    # simulation assumptions
    lam: float = 10 / 7
    thr: float = 50_000
    alpha: float = 1.1242
    cap: float = 11_500_000
    in_base: float = 160_740
    cat_p: float = 0.025
    cat_m: float = 3_000_000
    cat_s: float = 1.0
    sdV: float = 0.075
    sdR: float = 0.05
    sdLR: float = 0.05
    ar: float = 0.5
    rho: float = -0.5
    sdSub: float = 0.15
    sdZep: float = 0.15
    rhoA: float = 0.5
    sdY: float = 0.005
    pWA: float = 0.1
    mWA: float = 0.25
    pWI: float = 0.2
    mWI: float = 0.5
    cMax: float = 0.1
    # plan
    grow: float = 0.05
    infl: float = 0.05
    yld: float = 0.016
    fx: float = 13.0
    tax: float = 0.15
    target: float = 1.5
    xol_in_2025: bool = False
    n_sim: int = 10_000
    seed: int = 2026


SCENARIOS = {
    "Business as usual": {},
    "Two large losses of US$1m each": dict(L1=1e6, L2=1e6),
    "Largest single risk total loss (US$11.5m)": dict(L1=11.5e6),
    "Catastrophe above the cover (US$20m)": dict(Lcat=20e6),
    "Soft market: rates down 10%, loss ratio up 10 points": dict(sc_rate=-0.1, sc_lr=0.1),
    "Collect 25% of aged debtors": dict(coll=0.25),
    "Collect 50% of aged debtors": dict(coll=0.5),
    "Collect 75% of aged debtors": dict(coll=0.75),
    "Write off 25% of admitted debtors": dict(woA=0.25),
    "Write off 50% of admitted debtors": dict(woA=0.5),
    "Subsidiaries down 30%, ZEP-Re down 20%": dict(subV=-0.3, zepV=-0.2),
    "Recapitalisation of US$2.4m": dict(inj_usd=2.4e6),
    "Capital injection of US$5m": dict(inj_usd=5e6),
    "Combined adverse (soft market and two US$1m losses)": dict(sc_rate=-0.1, sc_lr=0.1, L1=1e6, L2=1e6),
}
SCENARIO_KEYS = ["sc_vol", "sc_rate", "sc_lr", "L1", "L2", "Lcat", "coll", "woA", "woI", "subV", "zepV", "inj_usd"]

STRUCTURES = {
    "Atlantic Re quote, US$200k retention": (dict(ret=200_000, bdL=0, bdP=0, layers=[
        (200_000, 1_000_000, 0.0875), (1_200_000, 2_000_000, 0.047), (3_200_000, 4_000_000, 0.025), (7_200_000, 7_800_000, 0.02)]),
        "Quoted by Atlantic Re."),
    "US$250k retention": (dict(ret=250_000, bdL=0, bdP=0, layers=[
        (250_000, 1_000_000, 0.0697197), (1_250_000, 2_000_000, 0.047), (3_250_000, 4_000_000, 0.025), (7_250_000, 7_750_000, 0.02)]),
        "Indicative price, no quote yet."),
    "US$300k retention": (dict(ret=300_000, bdL=0, bdP=0, layers=[
        (300_000, 1_000_000, 0.0527207), (1_300_000, 2_000_000, 0.047), (3_300_000, 4_000_000, 0.025), (7_300_000, 7_700_000, 0.02)]),
        "Indicative price, no quote yet."),
    "US$500k retention": (dict(ret=500_000, bdL=0, bdP=0, layers=[
        (500_000, 1_500_000, 0.0241211), (2_000_000, 3_000_000, 0.047), (5_000_000, 4_000_000, 0.025), (9_000_000, 6_000_000, 0.02)]),
        "Indicative price, no quote yet."),
    "US$1m retention": (dict(ret=1_000_000, bdL=0, bdP=0, layers=[
        (1_000_000, 2_000_000, 0.021875), (3_000_000, 3_000_000, 0.047), (6_000_000, 4_000_000, 0.025), (10_000_000, 5_000_000, 0.02)]),
        "Indicative price at the 25% floor."),
    "US$200k plus 100k xs 100k buy-down": (dict(ret=200_000, bdL=100_000, bdP=70_000, layers=[
        (200_000, 1_000_000, 0.0875), (1_200_000, 2_000_000, 0.047), (3_200_000, 4_000_000, 0.025), (7_200_000, 7_800_000, 0.02)]),
        "Main layers quoted; buy-down price indicative."),
}


# ---------------------------------------------------------------- building blocks
def ri_terms(p):
    top = max(a + l for a, l, _ in p.layers)
    return dict(top=top, net=p.ret - p.bdL, rates=sum(r for _, _, r in p.layers))


def per_loss(x, p, ri):
    """Retained amount and reinstatement premium (US$) for loss sizes x (any shape)."""
    x = np.asarray(x, dtype=float)
    kept = np.minimum(x, ri["net"]) + np.maximum(0.0, x - ri["top"])
    rp = np.zeros_like(x)
    for a, l, r in p.layers:
        if l > 0:
            rp += np.minimum(np.maximum(x - a, 0.0), l) / l * r * p.egnpi
    if p.bdL > 0:
        rp += (np.minimum(x, p.ret) - np.minimum(x, ri["net"])) / p.bdL * p.bdP
    pos = x > 0
    return np.where(pos, kept, 0.0), np.where(pos, rp, 0.0) * (0.0 if p.xol_in_2025 else 1.0)


def ipr3g(cash, adm, TP, due, pay, IRC, MER):
    R = REG
    net = cash - due - pay
    tc = np.maximum(0, np.minimum(net, TP))
    to = TP - tc
    MRC = R["mC"] * tc + R["mO"] * to
    s = IRC + MER + MRC
    agg = np.sqrt((IRC + MER) ** 2 + MRC ** 2)
    iA = np.where(s > 0, agg * (IRC + MER) / np.where(s > 0, s, 1), 0)
    mA = np.where(s > 0, agg * MRC / np.where(s > 0, s, 1), 0)
    cAv = np.maximum(0, net) - tc
    oAv = np.maximum(0, (adm - cash) - to)
    cI = np.minimum(cAv, iA)
    oI = np.maximum(0, np.minimum(oAv, iA - cI))
    dI = cI + oI
    gI = np.where(dI > 0, 1 - 0.5 * (R["mC"] * cI + R["mO"] * oI) / np.where(dI > 0, dI, 1), 1)
    cM = np.maximum(0, np.minimum(cAv - cI, mA))
    oM = np.maximum(0, np.minimum(oAv - oI, mA - cM))
    dM = cM + oM
    gM = np.where(dM > 0, 1 - (R["mC"] * cM + R["mO"] * oM) / np.where(dM > 0, dM, 1), 1)
    PCT = np.maximum(R["FLOOR"], np.sqrt((iA / gI) ** 2 + (mA / gM) ** 2))
    return MRC, PCT


def admissible(cash, admD, rec, sub):
    R = REG
    return (cash + admD + rec * 13392 / 16365 + R["oth"] * 145 / 5451 + R["ico"] * 45.65 / 913
            + R["eqp"] + sub * R["subAdm"] + R["ADJ"])


def year0():
    R = REG
    adm = admissible(R["cash"], R["admD"], R["rec"], R["sub"])
    TP = R["UPR"] + R["OCR"]
    NAA = adm - TP - R["due"] - R["pay"]
    MRC, PCT = ipr3g(R["cash"], adm, TP, R["due"], R["pay"], R["IRC0"], R["MER0"])
    eq = (R["cash"] + R["admD"] + R["inD"] + R["rec"] + R["oth"] + R["ico"] + R["eqp"] + R["sub"]
          + R["zep"] - TP - R["due"] - R["pay"])
    return dict(NAA=NAA, PCT=float(PCT), cover=NAA / float(PCT), IRC=R["IRC0"], MER=R["MER0"], MRC=float(MRC), eq=eq)


def state0(n=None):
    R = REG
    s = dict(cash=R["cash"], admD=R["admD"], inD=R["inD"], rec=R["rec"], sub=R["sub"], zep=R["zep"],
             UPR=R["UPR"], OCR=R["OCR"], due=R["due"], GWP=R["GWP0"], NWP=R["NWP0"], NEP=R["NEP0"],
             UPRg=R["UPRg0"], UPRv=R["UPRg0"], eq=year0()["eq"])
    if n is not None:
        s = {k: np.full(n, float(v)) for k, v in s.items()}
    return s


ZERO = dict(vol=1.0, rate=1.0, lr=0.0, losses=None, sim=False, y=0.0, coll=0.0, woA=0.0, woI=0.0, sub=0.0, zep=0.0)


def year_step(t, S, p, ri, sh):
    """Roll the balance sheet forward one year. Works on scalars or arrays."""
    R = REG
    in_s = t >= p.shock_year
    one = t == p.shock_year
    fx = p.fx
    vol = (1 + p.grow) ** t * ((1 + p.sc_vol) if in_s else 1.0) * sh["vol"]
    price = ((1 + p.sc_rate) if in_s else 1.0) * sh["rate"]
    GWP = R["GWP0"] * vol * price
    NWP = R["NWP0"] * vol * price
    UPRg = R["UPRg0"] * NWP / R["NWP0"]
    NEP = NWP + S["UPRg"] - UPRg
    # claims follow exposure, not price: a rate change moves the loss ratio, not claims
    UPRv = R["UPRg0"] * NWP / price / R["NWP0"]
    NEPv = NWP / price + S["UPRv"] - UPRv
    claims = R["LR"] * NEPv + ((p.sc_lr if in_s else 0.0) + sh["lr"]) * NEP
    com = R["COM"] * NWP
    exp = R["EXP0"] * (1 + p.infl) ** t * vol ** R["ELAS"]
    base = p.egnpi * NWP / R["NWPplan1"]
    xol = (ri["rates"] * base + p.bdP) * fx / 1000 * (0.0 if p.xol_in_2025 else 1.0)

    kept_u = 0.0
    rp_u = 0.0
    if one:
        k, r = per_loss([p.L1, p.L2, p.L3, p.Lcat], p, ri)
        kept_u += k.sum()
        rp_u += r.sum()
    if sh["losses"] is not None:
        k, r = per_loss(sh["losses"], p, ri)
        kept_u = kept_u + k.sum(axis=-1)
        rp_u = rp_u + r.sum(axis=-1)
    if sh["sim"]:
        kept_u = kept_u - p.in_base
    kept = kept_u * fx / 1000
    rp = rp_u * fx / 1000
    UW = NEP - claims - com - exp - xol - kept - rp

    inv = S["cash"] * (p.yld + sh["y"])
    g = GWP / S["GWP"]
    coll = S["inD"] * ((p.coll if one else 0.0) + sh["coll"])
    woA = S["admD"] * ((p.woA if one else 0.0) + sh["woA"])
    woI_raw = S["inD"] * ((p.woI if one else 0.0) + sh["woI"])
    inD = np.maximum(0, S["inD"] * g - coll - woI_raw)
    woI = np.minimum(woI_raw, np.maximum(0, S["inD"] * g - coll))
    admD = np.maximum(0, S["admD"] * g - woA)
    PBT = UW + inv - woA - woI
    PAT = PBT - np.maximum(0, PBT) * p.tax
    NPAT = PAT + R["subPr"]
    dSub = S["sub"] * ((p.subV if one else 0.0) + sh["sub"])
    dZep = S["zep"] * ((p.zepV if one else 0.0) + sh["zep"])
    sub = S["sub"] + R["subPr"] + dSub
    zep = S["zep"] + dZep
    rec = S["rec"] * NEP / S["NEP"]
    UPR = S["UPR"] * NWP / S["NWP"]
    OCR = S["OCR"] * NEP / S["NEP"]
    due = S["due"] * (GWP - NWP) / (S["GWP"] - S["NWP"])
    inj = (p.inj_usd if one else 0.0) * fx / 1000
    WC = -(admD + inD - S["admD"] - S["inD"]) - (rec - S["rec"]) + (UPR + OCR - S["UPR"] - S["OCR"]) + (due - S["due"])
    cash = S["cash"] + PAT + WC + inj
    eq = S["eq"] + NPAT + dSub + dZep + inj
    adm = admissible(cash, admD, rec, sub)
    TP = UPR + OCR
    NAA = adm - (TP + due + R["pay"])
    IRC = R["IRC0"] * NWP / R["NWP0"]
    MER = ri["net"] * fx / 1000 + R["MERo"] + max(0.0, p.pml - ri["top"]) * fx / 1000
    MRC, PCT = ipr3g(cash, adm, TP, due, R["pay"], IRC, MER)
    newS = dict(cash=cash, admD=admD, inD=inD, rec=rec, sub=sub, zep=zep, UPR=UPR, OCR=OCR, due=due,
                GWP=GWP, NWP=NWP, NEP=NEP, UPRg=UPRg, UPRv=UPRv, eq=eq)
    out = dict(NEP=NEP, claims=claims, com=com, exp=exp, xol=xol, kept=kept, rp=rp, UW=UW, inv=inv,
               PAT=PAT, eq=eq, NAA=NAA, IRC=IRC, MER=MER, MRC=MRC, PCT=PCT, cover=NAA / PCT,
               surplus=NAA - REG["MINC"] * PCT, to_target=np.maximum(0, p.target * PCT - NAA))
    return newS, out


# ---------------------------------------------------------------- runs
def deterministic(p):
    ri = ri_terms(p)
    S = state0()
    out = []
    for t in (1, 2, 3):
        S, o = year_step(t, S, p, ri, ZERO)
        out.append({k: float(v) for k, v in o.items()})
    return year0(), out


def draw_shocks(p, n):
    """Three years of correlated random shocks for n simulations."""
    rng = np.random.default_rng(int(p.seed))
    years = []
    rl = np.ones(n)
    vl = np.ones(n)
    lr = np.zeros(n)
    for t in (1, 2, 3):
        zm, zv, zl = rng.standard_normal((3, n))
        rl = rl * (1 + p.sdR * zm)
        vl = vl * (1 + p.sdV * zv)
        lr = (p.ar * lr if t > 1 else 0.0) + p.sdLR * (p.rho * zm + np.sqrt(1 - p.rho ** 2) * zl)
        cnt = rng.poisson(p.lam, n)
        kmax = max(1, int(cnt.max()))
        sizes = np.minimum(p.cap, p.thr * (1 - rng.random((n, kmax))) ** (-1 / p.alpha))
        sizes = np.where(np.arange(kmax)[None, :] < cnt[:, None], sizes, 0.0)
        cat = np.where(rng.random(n) < p.cat_p,
                       np.minimum(p.pml, p.cat_m * np.exp(p.cat_s * rng.standard_normal(n))), 0.0)
        losses = np.column_stack([sizes, cat])
        za, zz = rng.standard_normal((2, n))
        woA = np.where(rng.random(n) < p.pWA, rng.random(n) * p.mWA, 0.0)
        woI = np.where(rng.random(n) < p.pWI, rng.random(n) * p.mWI, 0.0)
        years.append(dict(vol=vl.copy(), rate=rl.copy(), lr=lr.copy(), losses=losses, sim=True,
                          y=p.sdY * rng.standard_normal(n), coll=p.cMax * rng.random(n), woA=woA, woI=woI,
                          sub=p.sdSub * za, zep=p.sdZep * (p.rhoA * za + np.sqrt(1 - p.rhoA ** 2) * zz)))
    return years


def simulate(p, shocks=None):
    n = int(np.clip(p.n_sim, 100, 100_000))
    shocks = shocks or draw_shocks(p, n)
    ri = ri_terms(p)
    S = state0(n)
    res = {k: [] for k in ("cover", "surplus", "NAA", "PAT", "eq", "UW")}
    for t in (1, 2, 3):
        S, o = year_step(t, S, p, ri, shocks[t - 1])
        for k in res:
            res[k].append(np.asarray(o[k]))
    res = {k: np.vstack(v) for k, v in res.items()}  # shape (3, n)
    res["min_cover"] = res["cover"].min(axis=0)
    res["n"] = n
    return res, shocks


def compare_structures(p, shocks):
    """First-year results for every structure under the same simulated losses, no scenario."""
    base = replace(p, **{k: 0.0 for k in SCENARIO_KEYS}, L3=0.0, shock_year=1)
    n = len(shocks[0]["vol"])
    rows = []
    for name, (terms, _) in STRUCTURES.items():
        q = replace(base, **terms)
        ri = ri_terms(q)
        _, o = year_step(1, state0(n), q, ri, shocks[0])
        _, od = year_step(1, state0(), q, ri, ZERO)
        surplus = np.asarray(o["surplus"])
        naa = np.asarray(o["NAA"])
        rows.append(dict(structure=name, net_retention_usd=ri["net"], xol_premium=float(od["xol"]),
                         mean_result=float(np.mean(o["UW"])), result_1in200=float(np.quantile(o["UW"], 0.005)),
                         cover_1in200=float(np.quantile(o["cover"], 0.005)),
                         capital_1in200=max(0.0, -float(np.quantile(surplus, 0.005))),
                         scr=float(naa.mean() - np.quantile(naa, 0.005))))
    return rows


def var(a, q):
    """Fall below the mean at quantile q (positive number)."""
    return float(np.mean(a) - np.quantile(a, q))


def tvar(a, q):
    c = np.quantile(a, q)
    return float(np.mean(a) - a[a <= c].mean())
