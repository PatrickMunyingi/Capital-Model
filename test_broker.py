"""Checks for the reinsurance programme analysis (ported from the workbook's Broker_Analysis tab)."""
from dataclasses import replace

import numpy as np
import pytest

import broker as B
from model import STRUCTURES, Params, apply_programme, compare_structures, ri_terms, simulate

OPT1 = STRUCTURES["Atlantic Re quote, US$200k retention"][0]
OPT6 = STRUCTURES["US$200k plus 100k xs 100k buy-down"][0]


def test_experience_rating_reproduces_the_xol_review():
    el, _ = B.experience_rating(OPT1, B.LOSSES)
    assert sum(el.values()) * 7 == pytest.approx(738_177.42, abs=0.01)
    el6, _ = B.experience_rating(OPT6, B.LOSSES)
    assert el6["Buy-down"] == pytest.approx(329_541.38 / 7, abs=0.01)


def test_on_levelling_scales_layer_losses_not_loss_sizes():
    idx = {y: 100.0 for y in range(2019, 2028)}
    idx[2027] = 200.0
    base, _ = B.experience_rating(OPT1, B.LOSSES)
    grown, _ = B.experience_rating(OPT1, B.LOSSES, premium_index=idx)
    assert sum(grown.values()) == pytest.approx(2 * sum(base.values()))      # twice as many losses
    asif = B.as_if_losses(B.LOSSES)
    assert asif == pytest.approx([a for _, a in B.LOSSES])                    # sizes unchanged


def test_trend_restates_sizes():
    el, asif = B.experience_rating(OPT1, B.LOSSES, trend=0.10, target_year=2027)
    assert asif[0] == pytest.approx(703_493.0 * 1.1 ** 4)                     # 2023 loss to 2027
    assert sum(el.values()) > 738_177.42 / 7


def test_mbbefd_curve():
    assert B.mbbefd(4.0) == pytest.approx((1.105171, 154.470015), rel=1e-6)
    assert B.G(0.5, 4.0) == pytest.approx(0.861416, abs=1e-6)
    xs = np.linspace(0, 1, 21)
    g = [B.G(x, 4.0) for x in xs]
    assert g[0] == 0 and g[-1] == 1 and all(b >= a for a, b in zip(g, g[1:]))


def test_exposure_rating_one_band():
    profile = [dict(risks=10, tsi=10_000_000, gp=100_000, share=1.0, mpl=1.0)]   # MPL 1m per risk
    el = B.exposure_rating(OPT1, profile, elr=0.5, c=4.0)
    expected = 100_000 * 0.5 * (B.G(1.0, 4.0) - B.G(0.2, 4.0))                    # layer 1m xs 200k covers 20% to 100%
    assert el["Layer 1"] == pytest.approx(expected)
    assert el["Layer 2"] == 0


def test_blend_falls_back_to_experience():
    exp_el = {"Layer 1": 100.0}
    assert B.blend(exp_el, {"Layer 1": 0.0}, 0.3) == ({"Layer 1": 100.0}, False)
    assert B.blend(exp_el, {"Layer 1": 200.0}, 0.3)[0]["Layer 1"] == pytest.approx(170.0)


def test_per_layer_reinstatements():
    p = replace(Params(), reinst_layers=(3, 2, 1, 1))
    kept, rp = apply_programme(np.array([[1.2e6] * 5]), p, ri_terms(p))
    assert kept[0] == pytest.approx(4 * 200_000 + 1_200_000)          # fifth loss finds layer 1 exhausted
    assert rp[0] == pytest.approx(3 * 0.0875 * p.egnpi)


@pytest.fixture(scope="module")
def analysis():
    p = Params()
    _, shocks = simulate(p)
    rows = compare_structures(p, shocks)
    el = {n: B.experience_rating(t, B.LOSSES)[0] for n, t in B.structures(p).items()}
    return p, rows, B.analyse(p, rows, el, B.QUOTES)


def test_decision_summary_matches_the_workbook(analysis):
    _, _, rows = analysis
    o1 = rows[0]
    assert o1["price"] == pytest.approx(338_976)
    assert o1["net_cost"] == pytest.approx(250_947.18, abs=0.5)
    assert o1["cover"] == pytest.approx(1.5540, abs=0.0001)           # Forecast basis
    assert o1["cover_2losses"] == pytest.approx(1.3690, abs=0.0001)   # as the corrected workbook tab
    assert rows[5]["recoveries"] == pytest.approx(152_531, abs=1)


def test_bad_year_costs_come_from_the_simulation(analysis):
    _, sim_rows, rows = analysis
    assert rows[0]["retained_1in200"] == pytest.approx(sim_rows[0]["retained_1in200_usd"])
    assert all(r["retained_1in200"] >= r["retained_1in20"] for r in rows)   # a real distribution is monotone


def test_premium_base():
    rate, deposit, rows = B.premium_bases(Params())
    assert rate == pytest.approx(0.1795)
    assert deposit == pytest.approx(305_077.97, abs=0.5)
    nwp = next(r for r in rows if r["base"].startswith("Net written premium, all"))
    assert nwp["premium"] == pytest.approx(827_936.85, abs=1)


def test_security_and_readiness():
    s = B.security_summary([dict(share=0.6, rating="A", permitted="Y"), dict(share=0.4, rating="BBB", permitted="N")])
    assert s["largest"] == 0.6 and s["below_min"] == 0.4 and s["not_permitted"] == 0.4 and s["ok"] is False
    state = dict(profile=False, trended=False, elr=False, zones=False, quoted=1, n_options=6, base_agreed=False,
                 terms_ok=0, terms_n=17, panel=False, panel_ok=False, transition=False, alts=0, alts_n=7, bench=0, gov=0, gov_n=5)
    r = B.readiness(state)
    assert len(r) == 15 and {x[1] for x in r} <= {"Done", "Partial", "Missing"}


def test_custom_structure_is_added():
    assert len(B.structures(Params())) == 6
    assert len(B.structures(replace(Params(), ret=210_000))) == 7
