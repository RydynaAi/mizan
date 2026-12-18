import pytest

from mizan.finance.ratios import cagr, compute_ratios, safe_div, yoy
from mizan.finance.statements import StatementView


def test_safe_div():
    assert safe_div(1, 2) == 0.5
    assert safe_div(1, 0) is None
    assert safe_div(None, 2) is None


def test_cagr_and_yoy():
    assert cagr(1000, 1331, 3) == pytest.approx(0.10)
    assert cagr(-1, 10, 3) is None
    assert yoy([100.0, 110.0]) == pytest.approx(0.10)
    assert yoy([-100.0, -50.0]) == pytest.approx(0.5)
    assert yoy([5.0]) is None


def test_ttm_sums_four_contiguous_quarters(statements):
    view = StatementView(statements)
    obs = view.ttm("revenue")
    assert obs.value == pytest.approx(340 + 350 * 3)
    assert obs.freq == "ttm"


def test_ttm_falls_back_to_annual_without_quarters(statements):
    view = StatementView(statements[statements["freq"] == "annual"])
    assert view.ttm("revenue").value == pytest.approx(1331.0)


def test_latest_prefers_most_recent_period(statements):
    view = StatementView(statements)
    obs = view.latest("equity")
    assert obs.value == 1050.0
    assert str(obs.period_end) == "2024-09-30"


def test_compute_ratios_hand_values(statements):
    r = compute_ratios(StatementView(statements))
    assert r.revenue_ttm == pytest.approx(1390.0)
    assert r.net_income_ttm == pytest.approx(139.0)
    assert r.roe == pytest.approx(139 / 1050)
    assert r.debt_to_equity == pytest.approx(380 / 1050)
    assert r.net_debt == pytest.approx(260.0)
    assert r.interest_coverage == pytest.approx(278 / 10)
    assert r.revenue_cagr_3y == pytest.approx(0.10)
    assert r.revenue_growth_yoy == pytest.approx(0.10)
    assert r.effective_tax_rate == pytest.approx(0.10)
    assert r.net_margin == pytest.approx(139 / 1390)
    assert "revenue" in r.inputs


def test_missing_items_give_none(statements):
    only_income = statements[statements["statement"] == "income"]
    r = compute_ratios(StatementView(only_income))
    assert r.debt_to_equity is None
    assert r.current_ratio is None
