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
    recAdm=13392 / 16365, othAdm=145 / 5451, icoAdm=45.65 / 913,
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
    # reinsurance realism
    reinst: int = 99                 # reinstatements per layer and buy-down (99 = unlimited)
    reinst_layers: tuple = ()        # optional count per layer, e.g. (3, 2, 1, 1); overrides reinst for those layers
    cat_cap: float = 100_000_000     # cap on a simulated catastrophe (US$); above the programme top is retained
    # model refinements (all off = the Excel workbook's method)
    freq_with_volume: bool = True    # large-loss frequency moves with premium volume
    loss_infl: float = 0.05          # annual inflation of simulated large losses
    tax_carry: bool = True           # tax losses carried forward
    # management actions
    div_pct: float = 0.0             # share of positive Botswana profit after tax paid as dividend
    inj_mgmt: tuple = (0.0, 0.0, 0.0)  # capital injections by projection year, US$
    ri2: str = ""                    # reinsurance structure from year 2 ("" = unchanged)
    # opening position (P&L, balance sheet, GR1); None = built-in Emeritus 2025
    reg: dict = None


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
WORKBOOK_MODE = dict(freq_with_volume=False, loss_infl=0.0, tax_carry=False, cat_cap=15_000_000, reinst=99)
KMAX = 25  # maximum simulated large losses per year


def ri_terms(p):
    top = max(a + l for a, l, _ in p.layers)
    return dict(top=top, net=p.ret - p.bdL, rates=sum(r for _, _, r in p.layers))


def apply_programme(losses, p, ri):
    """Retained amount and reinstatement premium (US$) for a year's losses.

    losses: array (n, k), losses in the order they occur. Each layer pays at most
    limit x (1 + reinstatements) in the year; reinstatement premium is pro rata to
    the amount reinstated. Anything not recovered stays with the company.
    """
    x = np.atleast_2d(np.asarray(losses, dtype=float))
    n, k = x.shape
    def n_re(j):
        return p.reinst_layers[j] if j < len(p.reinst_layers) else p.reinst
    bands = [(a, l, r * p.egnpi, n_re(j)) for j, (a, l, r) in enumerate(p.layers) if l > 0]
    if p.bdL > 0:
        bands.append((ri["net"], p.bdL, p.bdP, p.reinst))
    used = np.zeros((len(bands), n))
    rein = np.zeros((len(bands), n))
    kept = np.zeros(n)
    rp = np.zeros(n)
    for i in range(k):
        xi = np.maximum(x[:, i], 0.0)
        recovered = np.zeros(n)
        for j, (a, l, prem, nre) in enumerate(bands):
            exc = np.minimum(np.maximum(xi - a, 0.0), l)
            if nre >= 99:
                rec, re_amt = exc, exc
            else:
                rec = np.minimum(exc, l * (1 + nre) - used[j])
                re_amt = np.minimum(rec, l * nre - rein[j])
            used[j] += rec
            rein[j] += re_amt
            rp += re_amt / l * prem
            recovered += rec
        kept += xi - recovered
    return kept, rp * (0.0 if p.xol_in_2025 else 1.0)


def per_loss(x, p, ri):
    """Retained amount and reinstatement premium for each loss on its own (US$)."""
    x = np.asarray(x, dtype=float).reshape(-1)
    k, r = apply_programme(x[:, None], p, ri)
    return k, r


def ipr3g(cash, adm, TP, due, pay, IRC, MER, R=REG):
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


def admissible(cash, admD, rec, sub, R=REG):
    return (cash + admD + rec * R["recAdm"] + R["oth"] * R["othAdm"] + R["ico"] * R["icoAdm"]
            + R["eqp"] + sub * R["subAdm"] + R["ADJ"])


def year0(R=REG):
    adm = admissible(R["cash"], R["admD"], R["rec"], R["sub"], R)
    TP = R["UPR"] + R["OCR"]
    NAA = adm - TP - R["due"] - R["pay"]
    MRC, PCT = ipr3g(R["cash"], adm, TP, R["due"], R["pay"], R["IRC0"], R["MER0"], R)
    eq = (R["cash"] + R["admD"] + R["inD"] + R["rec"] + R["oth"] + R["ico"] + R["eqp"] + R["sub"]
          + R["zep"] - TP - R["due"] - R["pay"])
    return dict(NAA=NAA, PCT=float(PCT), cover=NAA / float(PCT), IRC=R["IRC0"], MER=R["MER0"], MRC=float(MRC), eq=eq)


def state0(n=None, R=REG):
    s = dict(cash=R["cash"], admD=R["admD"], inD=R["inD"], rec=R["rec"], sub=R["sub"], zep=R["zep"],
             UPR=R["UPR"], OCR=R["OCR"], due=R["due"], GWP=R["GWP0"], NWP=R["NWP0"], NEP=R["NEP0"],
             UPRg=R["UPRg0"], UPRv=R["UPRg0"], eq=year0(R)["eq"], tl=0.0)
    if n is not None:
        s = {k: np.full(n, float(v)) for k, v in s.items()}
    return s


ZERO = dict(vol=1.0, rate=1.0, lr=0.0, losses=None, sim=False, y=0.0, coll=0.0, woA=0.0, woI=0.0, sub=0.0, zep=0.0)


def poisson_inv(u, lam):
    """Poisson counts from uniforms u for (array) means lam, capped at KMAX."""
    lam = np.broadcast_to(np.asarray(lam, dtype=float), u.shape)
    pk = np.exp(-lam)
    cdf = pk.copy()
    cnt = np.zeros(u.shape, dtype=int)
    for k in range(1, KMAX + 1):
        cnt += u > cdf
        pk = pk * lam / k
        cdf = cdf + pk
    return cnt


def year_step(t, S, p, ri, sh):
    """Roll the balance sheet forward one year. Works on scalars or arrays."""
    R = p.reg or REG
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

    # large losses: scenario losses first, then simulated ones, through the programme together
    cols = []
    if one:
        cols += [p.L1, p.L2, p.L3, p.Lcat]
    sim = sh["sim"]
    expo = vol if p.freq_with_volume else 1.0
    sev = (1 + p.loss_infl) ** t
    if sim:
        n = sh["u_n"].shape[0]
        cnt = poisson_inv(sh["u_n"], p.lam * np.broadcast_to(expo, (n,)))
        sizes = np.minimum(p.cap, p.thr * (1 - sh["u_s"]) ** (-1 / p.alpha)) * sev
        sizes = np.where(np.arange(KMAX)[None, :] < cnt[:, None], sizes, 0.0)
        cat = np.where(sh["u_c"] < p.cat_p, np.minimum(p.cat_cap, p.cat_m * np.exp(p.cat_s * sh["z_c"])) * sev, 0.0)
        parts = ([np.tile(np.asarray(cols, dtype=float), (n, 1))] if cols else []) + [sizes, cat[:, None]]
        M = np.hstack(parts)
        kept_u, rp_u = apply_programme(M, p, ri)
        gross_u, rec_u = kept_u, M.sum(axis=1) - kept_u
        kept_u = kept_u - p.in_base * expo * sev
    elif cols:
        kept_u, rp_u = apply_programme(np.asarray(cols, dtype=float)[None, :], p, ri)
        kept_u, rp_u = float(kept_u[0]), float(rp_u[0])
        gross_u, rec_u = kept_u, float(sum(max(x, 0.0) for x in cols)) - kept_u
    else:
        kept_u, rp_u, gross_u, rec_u = 0.0, 0.0, 0.0, 0.0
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
    if p.tax_carry:
        use = np.minimum(S["tl"], np.maximum(PBT, 0))
        tax = (np.maximum(PBT, 0) - use) * p.tax
        tl = S["tl"] - use + np.maximum(-PBT, 0)
    else:
        tax = np.maximum(PBT, 0) * p.tax
        tl = S["tl"]
    PAT = PBT - tax
    div = p.div_pct * np.maximum(PAT, 0)
    NPAT = PAT + R["subPr"]
    dSub = S["sub"] * ((p.subV if one else 0.0) + sh["sub"])
    dZep = S["zep"] * ((p.zepV if one else 0.0) + sh["zep"])
    sub = S["sub"] + R["subPr"] + dSub
    zep = S["zep"] + dZep
    rec = S["rec"] * NEP / S["NEP"]
    UPR = S["UPR"] * NWP / S["NWP"]
    OCR = S["OCR"] * NEP / S["NEP"]
    ced0 = S["GWP"] - S["NWP"]
    due = np.where(ced0 > 0, S["due"] * (GWP - NWP) / np.where(ced0 > 0, ced0, 1), S["due"] * NWP / S["NWP"])
    inj = ((p.inj_usd if one else 0.0) + p.inj_mgmt[t - 1]) * fx / 1000
    WC = -(admD + inD - S["admD"] - S["inD"]) - (rec - S["rec"]) + (UPR + OCR - S["UPR"] - S["OCR"]) + (due - S["due"])
    cash = S["cash"] + PAT + WC + inj - div
    eq = S["eq"] + NPAT + dSub + dZep + inj - div
    adm = admissible(cash, admD, rec, sub, R)
    TP = UPR + OCR
    NAA = adm - (TP + due + R["pay"])
    IRC = R["IRC0"] * NWP / R["NWP0"]
    MER = ri["net"] * fx / 1000 + R["MERo"] + max(0.0, p.pml - ri["top"]) * fx / 1000
    MRC, PCT = ipr3g(cash, adm, TP, due, R["pay"], IRC, MER, R)
    newS = dict(cash=cash, admD=admD, inD=inD, rec=rec, sub=sub, zep=zep, UPR=UPR, OCR=OCR, due=due,
                GWP=GWP, NWP=NWP, NEP=NEP, UPRg=UPRg, UPRv=UPRv, eq=eq, tl=tl)
    out = dict(NEP=NEP, claims=claims, com=com, exp=exp, xol=xol, kept=kept, rp=rp, UW=UW, inv=inv,
               kept_usd=gross_u, rp_usd=rp_u, rec_usd=rec_u,
               tax=tax, PAT=PAT, div=div, eq=eq, NAA=NAA, IRC=IRC, MER=MER, MRC=MRC, PCT=PCT, cover=NAA / PCT,
               surplus=NAA - R["MINC"] * PCT, to_target=np.maximum(0, p.target * PCT - NAA),
               # cash flow statement
               cf_open=S["cash"], cf_debtors=-(admD + inD - S["admD"] - S["inD"]), cf_rec=-(rec - S["rec"]),
               cf_tp=(UPR + OCR - S["UPR"] - S["OCR"]), cf_due=(due - S["due"]), cf_inj=inj, cf_div=-div, cash=cash,
               # balance sheet
               admD=admD, inD=inD, rec=rec, sub=sub, zep=zep, UPR=UPR, OCR=OCR, due=due,
               assets=cash + admD + inD + rec + R["oth"] + R["ico"] + R["eqp"] + sub + zep,
               liabs=UPR + OCR + due + R["pay"], adm=adm)
    return newS, out


def year_params(p, t):
    """Reinsurance in force in year t (a structure change applies from year 2)."""
    if t >= 2 and p.ri2 and p.ri2 in STRUCTURES:
        return replace(p, **STRUCTURES[p.ri2][0])
    return p


# ---------------------------------------------------------------- runs
def deterministic(p):
    R = p.reg or REG
    S = state0(R=R)
    out = []
    for t in (1, 2, 3):
        pt = year_params(p, t)
        S, o = year_step(t, S, pt, ri_terms(pt), ZERO)
        out.append({k: float(v) for k, v in o.items()})
    return year0(R), out


def draw_shocks(p, n):
    """Three years of random draws for n simulations.

    Everything is drawn as fixed-shape uniforms and normals and converted with the
    parameters later, so two runs with the same seed share the same random numbers
    (common random numbers) even when frequency, severity or volatility change.
    """
    rng = np.random.default_rng(int(p.seed))
    years = []
    rl = np.ones(n)
    vl = np.ones(n)
    lr = np.zeros(n)
    for t in (1, 2, 3):
        zm, zv, zl, za, zz, zy, zc = rng.standard_normal((7, n))
        un, uc, ucol, uwa1, uwa2, uwi1, uwi2 = rng.random((7, n))
        us = rng.random((n, KMAX))
        rl = rl * (1 + p.sdR * zm)
        vl = vl * (1 + p.sdV * zv)
        lr = (p.ar * lr if t > 1 else 0.0) + p.sdLR * (p.rho * zm + np.sqrt(1 - p.rho ** 2) * zl)
        years.append(dict(vol=vl.copy(), rate=rl.copy(), lr=lr.copy(), losses=None, sim=True,
                          u_n=un, u_s=us, u_c=uc, z_c=zc,
                          y=p.sdY * zy, coll=p.cMax * ucol,
                          woA=np.where(uwa1 < p.pWA, uwa2 * p.mWA, 0.0),
                          woI=np.where(uwi1 < p.pWI, uwi2 * p.mWI, 0.0),
                          sub=p.sdSub * za, zep=p.sdZep * (p.rhoA * za + np.sqrt(1 - p.rhoA ** 2) * zz)))
    return years


def simulate(p, shocks=None, years=3):
    n = int(np.clip(p.n_sim, 100, 100_000))
    shocks = shocks or draw_shocks(p, n)
    S = state0(n, p.reg or REG)
    res = {k: [] for k in ("cover", "surplus", "NAA", "PAT", "eq", "UW")}
    for t in range(1, years + 1):
        pt = year_params(p, t)
        S, o = year_step(t, S, pt, ri_terms(pt), shocks[t - 1])
        for k in res:
            res[k].append(np.asarray(o[k]))
    res = {k: np.vstack(v) for k, v in res.items()}  # shape (years, n)
    res["min_cover"] = res["cover"].min(axis=0)
    res["n"] = n
    return res, shocks


def compare_structures(p, shocks):
    """First-year results for every structure under the same simulated losses, no scenario."""
    base = replace(p, **{k: 0.0 for k in SCENARIO_KEYS}, L3=0.0, shock_year=1, ri2="")
    n = len(shocks[0]["vol"])
    rows = []
    for name, (terms, _) in STRUCTURES.items():
        q = replace(base, **terms)
        ri = ri_terms(q)
        R = q.reg or REG
        _, o = year_step(1, state0(n, R), q, ri, shocks[0])
        _, od = year_step(1, state0(R=R), q, ri, ZERO)
        surplus = np.asarray(o["surplus"])
        naa = np.asarray(o["NAA"])
        cost = np.asarray(o["kept_usd"]) + np.asarray(o["rp_usd"])   # retained losses plus reinstatements, US$
        rows.append(dict(structure=name, net_retention_usd=ri["net"], xol_premium=float(od["xol"]),
                         sim_recoveries_usd=float(np.mean(o["rec_usd"])), sim_reinst_usd=float(np.mean(o["rp_usd"])),
                         retained_mean_usd=float(cost.mean()), retained_1in20_usd=float(np.quantile(cost, 0.95)),
                         retained_1in200_usd=float(np.quantile(cost, 0.995)),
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


# ---------------------------------------------------------------- sensitivity
SENSITIVITIES = [  # label, field, low, high (multiplier when field starts with *)
    ("Pareto alpha (large-loss tail)", "alpha", 0.9, 1.4),
    ("Large losses a year", "*lam", 0.7, 1.3),
    ("Catastrophe probability", "cat_p", 0.01, 0.05),
    ("Catastrophe median size", "*cat_m", 0.5, 2.0),
    ("Loss ratio volatility", "sdLR", 0.03, 0.08),
    ("Subsidiaries value volatility", "sdSub", 0.10, 0.20),
    ("ZEP-Re value volatility", "sdZep", 0.10, 0.20),
    ("Premium rate volatility", "sdR", 0.03, 0.08),
    ("Admitted debtor write-off probability", "pWA", 0.05, 0.20),
]


def _metrics_y1(p, shocks):
    r, _ = simulate(p, shocks, years=1)
    return var(r["NAA"][0], 0.005), max(0.0, -float(np.quantile(r["surplus"][0], 0.005)))


def sensitivity(p):
    """First-year SCR and capital need (1-in-200) with each assumption at a low and high value."""
    n = int(np.clip(p.n_sim, 100, 100_000))
    base_scr, base_cap = _metrics_y1(p, draw_shocks(p, n))
    rows = []
    for label, f, lo, hi in SENSITIVITIES:
        out = {}
        for tag, v in (("low", lo), ("high", hi)):
            if f.startswith("*"):
                q = replace(p, **{f[1:]: getattr(p, f[1:]) * v})
                shown = getattr(q, f[1:])
            else:
                q = replace(p, **{f: v})
                shown = v
            # redraw with the same seed: identical random numbers, scaled by the new values
            out[tag] = (shown,) + _metrics_y1(q, draw_shocks(q, n))
        base_val = getattr(p, f.lstrip("*"))
        rows.append(dict(label=label, base_value=base_val, low_value=out["low"][0], high_value=out["high"][0],
                         scr_low=out["low"][1], scr_high=out["high"][1], cap_low=out["low"][2], cap_high=out["high"][2]))
    rows.sort(key=lambda r: -abs(r["scr_high"] - r["scr_low"]))
    return dict(base_scr=base_scr, base_cap=base_cap, rows=rows)


# ---------------------------------------------------------------- reverse stress tests
def _min_cover(p, years=3):
    return min(o["cover"] for o in deterministic(p)[1][:years])


def _solve(f, lo, hi, tol, it=60):
    """Smallest x in [lo, hi] with f(x) True, assuming f is monotone (False then True)."""
    if not f(hi):
        return None
    if f(lo):
        return lo
    for _ in range(it):
        mid = (lo + hi) / 2
        if f(mid):
            hi = mid
        else:
            lo = mid
        if hi - lo <= tol:
            break
    return hi


def reverse_stress(p, conf=0.95):
    """What breaks the 125% minimum on the expected path, and what capital restores confidence."""
    R = p.reg or REG
    minc = R["MINC"]
    out = {}
    for tag, yrs in (("y1", 1), ("all", 3)):
        start = _min_cover(p, yrs)
        out[f"start_{tag}"] = start
        if start < minc:
            out.update({f"loss_{tag}": 0.0, f"rate_{tag}": 0.0, f"lr_{tag}": 0.0})
            continue
        out[f"loss_{tag}"] = _solve(lambda x: _min_cover(replace(p, L3=p.L3 + x), yrs) < minc, 0.0, 500e6, 10_000)
        out[f"rate_{tag}"] = _solve(lambda d: _min_cover(replace(p, sc_rate=(1 + p.sc_rate) * (1 - d) - 1), yrs) < minc,
                                    0.0, 0.95, 0.001)
        out[f"lr_{tag}"] = _solve(lambda d: _min_cover(replace(p, sc_lr=p.sc_lr + d), yrs) < minc, 0.0, 1.5, 0.001)
    # capital (US$, injected in year 1) so that cover stays at or above the minimum with confidence conf
    n = int(np.clip(p.n_sim, 100, 100_000))
    shocks = draw_shocks(p, n)

    def ok(x, years):
        q = replace(p, inj_mgmt=(p.inj_mgmt[0] + x,) + tuple(p.inj_mgmt[1:]))
        r, _ = simulate(q, shocks, years=years)
        return (r["min_cover"] >= minc).mean() >= conf

    out["inj_y1"] = _solve(lambda x: ok(x, 1), 0.0, 200e6, 20_000)
    out["inj_all"] = _solve(lambda x: ok(x, 3), 0.0, 200e6, 20_000)
    out["conf"] = conf
    out["minc"] = minc
    return out
