"""Locks the model to the Excel workbook and checks the accounting holds.

Run with:  pytest -q
"""
from dataclasses import asdict, replace
from io import BytesIO

import numpy as np
import pytest
from openpyxl import load_workbook

from model import (REG, SCENARIOS, STRUCTURES, WORKBOOK_MODE, Params, apply_programme, compare_structures,
                   deterministic, reverse_stress, ri_terms, sensitivity, simulate, year0)
from reports import excel_report, pdf_report
from results import Fmt, build_answers, build_tables
from template import make_template, read_template

WB = Params(**WORKBOOK_MODE)  # the Excel workbook's own method
YEARS = ["2025", "2026", "2027", "2028"]


# ---------------------------------------------------------------- tie-out to GR1 and the workbook
def test_year0_reproduces_gr1():
    y = year0()
    assert y["PCT"] == pytest.approx(26_848.5, abs=1)
    assert y["cover"] == pytest.approx(1.662, abs=0.0005)


def test_forecast_sheet_tie_out():
    _, d = deterministic(WB)
    assert [o["cover"] for o in d] == pytest.approx([1.5540, 1.4365, 1.2963], abs=0.00005)
    assert d[0]["NEP"] == pytest.approx(62_370.9, abs=0.5)
    assert d[0]["exp"] == pytest.approx(19_820.8, abs=0.5)
    assert d[0]["xol"] == pytest.approx(4_627.0, abs=0.5)


def test_defaults_do_not_change_the_expected_path():
    """The refinements only affect simulated losses and tax, so the base path still ties."""
    a = [o["cover"] for o in deterministic(Params())[1]]
    b = [o["cover"] for o in deterministic(WB)[1]]
    assert a == pytest.approx(b, abs=1e-12)


def test_simulation_with_no_randomness_equals_the_forecast():
    p0 = replace(WB, sdV=0, sdR=0, sdLR=0, sdSub=0, sdZep=0, sdY=0, pWA=0, pWI=0, cMax=0, lam=0, cat_p=0,
                 in_base=0, n_sim=200)
    r, _ = simulate(p0)
    det = [o["cover"] for o in deterministic(p0)[1]]
    assert r["cover"].mean(axis=1) == pytest.approx(det, abs=1e-9)


def test_workbook_simulation_matches_sim_results_sheet():
    r, _ = simulate(WB)
    breach = (r["cover"] < 1.25).mean(axis=1)
    assert breach == pytest.approx([0.153, 0.337, 0.466], abs=0.02)
    assert (r["min_cover"] < 1.25).mean() == pytest.approx(0.524, abs=0.02)


# ---------------------------------------------------------------- model behaviour
def test_rate_change_does_not_change_claims():
    base = deterministic(WB)[1]
    soft = deterministic(replace(WB, sc_rate=-0.10))[1]
    assert [o["claims"] for o in soft] == pytest.approx([o["claims"] for o in base], rel=1e-12)
    assert soft[0]["NEP"] < base[0]["NEP"]


@pytest.mark.parametrize("case", [
    {}, SCENARIOS["Combined adverse (soft market and two US$1m losses)"], dict(div_pct=0.5, sc_rate=0.25),
    dict(inj_mgmt=(0.0, 2e6, 1e6)), dict(ri2="US$1m retention"), dict(woA=0.5, coll=0.5, subV=-0.3, zepV=-0.2),
])
def test_balance_sheet_balances_and_cash_reconciles(case):
    _, d = deterministic(replace(Params(), **case))
    for o in d:
        assert o["assets"] - o["liabs"] == pytest.approx(o["eq"], abs=1e-6)
        flows = o["cf_open"] + o["PAT"] + o["cf_debtors"] + o["cf_rec"] + o["cf_tp"] + o["cf_due"] + o["cf_inj"] + o["cf_div"]
        assert flows == pytest.approx(o["cash"], abs=1e-6)


def _prog(p, losses):
    k, r = apply_programme(np.array([losses], float), p, ri_terms(p))
    return float(k[0]), float(r[0])


def test_reinstatements_unlimited():
    p = Params()
    kept, rp = _prog(p, [1.2e6] * 3)
    assert kept == pytest.approx(600_000)
    assert rp == pytest.approx(3 * 0.0875 * p.egnpi)


def test_reinstatements_one():
    p = replace(Params(), reinst=1)
    kept, rp = _prog(p, [1.2e6] * 3)          # third loss finds layer 1 exhausted
    assert kept == pytest.approx(200_000 + 200_000 + 1_200_000)
    assert rp == pytest.approx(0.0875 * p.egnpi)


def test_buy_down_band_and_loss_above_top():
    p = replace(Params(), bdL=100_000, bdP=70_000, reinst=0)
    assert _prog(p, [150_000] * 3)[0] == pytest.approx(350_000)
    assert _prog(Params(), [20e6])[0] == pytest.approx(200_000 + 5e6)


def test_tax_losses_carried_forward():
    case = dict(sc_lr=-0.25, shock_year=2)    # loss in year 1, profits from year 2
    with_carry = deterministic(replace(Params(), tax_carry=True, **case))[1]
    without = deterministic(replace(Params(), tax_carry=False, **case))[1]
    assert with_carry[0]["PAT"] < 0
    assert with_carry[1]["tax"] < without[1]["tax"]


def test_structure_change_from_year_two():
    _, d = deterministic(replace(Params(), ri2="US$1m retention"))
    assert d[0]["MER"] == pytest.approx(200_000 * 13 / 1000 + REG["MERo"])
    assert d[1]["MER"] == pytest.approx(1_000_000 * 13 / 1000 + REG["MERo"])


def test_same_seed_same_results():
    a, _ = simulate(Params())
    b, _ = simulate(Params())
    assert np.array_equal(a["NAA"], b["NAA"])


def test_reverse_stress_lands_on_the_minimum():
    p = Params()
    rv = reverse_stress(p)
    cover = deterministic(replace(p, L3=rv["loss_y1"]))[1][0]["cover"]
    assert cover == pytest.approx(1.25, abs=0.002)
    r, _ = simulate(replace(p, inj_mgmt=(rv["inj_all"], 0.0, 0.0)))
    assert (r["min_cover"] >= 1.25).mean() >= 0.95


def test_heavier_tail_raises_the_scr():
    s = sensitivity(Params())
    alpha = next(r for r in s["rows"] if r["label"].startswith("Pareto alpha"))
    assert alpha["scr_low"] > alpha["scr_high"]          # alpha 0.9 is the heavier tail


# ---------------------------------------------------------------- template
def test_template_round_trip_is_exact():
    reg, meta, errors, _ = read_template(make_template())
    assert not errors
    assert all(abs(REG[k] - reg[k]) < 1e-9 for k in REG)
    assert meta["year_end"] == 2025


def test_bad_template_is_rejected_clearly():
    wb = load_workbook(BytesIO(make_template()))
    for row in wb["P&L"].iter_rows(min_row=2):
        if row[0].value == "NEP0":
            row[2].value = "fifty"
    buf = BytesIO()
    wb.save(buf)
    reg, _, errors, _ = read_template(buf.getvalue())
    assert reg is None and any("Net earned premium" in e for e in errors)
    assert read_template(b"not a workbook")[0] is None


# ---------------------------------------------------------------- answers and reports
@pytest.fixture(scope="module")
def case():
    p = Params()
    y0, det = deterministic(p)
    sim, shocks = simulate(p)
    opts = compare_structures(p, shocks)
    rv, sens = reverse_stress(p), sensitivity(p)
    fmt = Fmt()
    return p, build_answers(p, y0, det, sim, opts, rv, sens, YEARS, fmt), build_tables(p, y0, det, sim, opts, rv, sens, YEARS, fmt), fmt


def test_answers_are_complete_and_plain(case):
    _, answers, _, _ = case
    assert len(answers) == 8
    for a in answers:
        assert a["headline"] and a["text"]
        assert "—" not in a["text"] + a["headline"]   # no em dashes


def test_reports_build(case):
    p, answers, tables, fmt = case
    assert pdf_report("Emeritus", "test", YEARS, answers, tables, fmt)[:4] == b"%PDF"
    wb = load_workbook(BytesIO(excel_report("Emeritus", "test", YEARS, answers, tables, fmt, asdict(p))))
    assert {"Summary", "Capital and VaR", "Cash flow", "Balance sheet", "Assumptions"} <= set(wb.sheetnames)


def test_every_structure_is_compared():
    p = Params()
    _, shocks = simulate(replace(p, n_sim=500))
    assert [r["structure"] for r in compare_structures(replace(p, n_sim=500), shocks)] == list(STRUCTURES)
