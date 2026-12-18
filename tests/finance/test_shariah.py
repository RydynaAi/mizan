import pytest

from mizan.finance.shariah import ShariahInputs, inputs_from_statements, screen
from mizan.finance.statements import StatementView


def base_inputs(**kw):
    data = {
        "market_cap": 1000.0,
        "total_assets": 2000.0,
        "interest_bearing_debt": 200.0,
        "cash_and_interest_bearing_securities": 100.0,
        "non_permissible_income": 10.0,
        "total_revenue": 1000.0,
        "dividend_per_share": 2.0,
    }
    data.update(kw)
    return ShariahInputs(**data)


def test_all_screens_pass():
    r = screen(base_inputs())
    assert r.overall == "pass"
    assert [s.ratio for s in r.screens] == pytest.approx([0.2, 0.1, 0.01])
    assert r.purification_per_share == pytest.approx(0.02)
    assert "not a fatwa" in r.disclaimer


def test_threshold_is_strict():
    r = screen(base_inputs(interest_bearing_debt=300.0))
    assert r.screens[0].status == "fail"
    assert r.overall == "fail"


def test_income_screen_fails_above_five_percent():
    r = screen(base_inputs(non_permissible_income=60.0))
    assert r.screens[2].status == "fail"


def test_denominator_switch_to_total_assets():
    r = screen(base_inputs(interest_bearing_debt=500.0), denominator="total_assets")
    assert r.screens[0].ratio == pytest.approx(0.25)
    assert r.overall == "pass"
    assert screen(base_inputs(interest_bearing_debt=500.0)).overall == "fail"


def test_missing_data_is_reported_not_guessed():
    r = screen(base_inputs(non_permissible_income=None))
    assert r.screens[2].status == "insufficient data"
    assert r.overall == "insufficient data"
    assert r.purification_per_share is None


def test_fail_dominates_missing_data():
    r = screen(base_inputs(interest_bearing_debt=900.0, non_permissible_income=None))
    assert r.overall == "fail"


def test_custom_thresholds():
    r = screen(base_inputs(), max_debt=0.15)
    assert r.screens[0].status == "fail"


def test_inputs_from_statements_labels_proxies(statements):
    view = StatementView(statements)
    data = inputs_from_statements(view, market_cap=5000.0, dividend_per_share=1.0)
    assert data.interest_bearing_debt == 380.0
    assert data.cash_and_interest_bearing_securities == pytest.approx(120.0 + 50.0)
    assert data.non_permissible_income == 5.0
    assert len(data.proxies) == 3


def test_overrides_replace_proxies(statements):
    view = StatementView(statements)
    data = inputs_from_statements(
        view, market_cap=5000.0, dividend_per_share=1.0, overrides={"interest_bearing_debt": 100.0}
    )
    assert data.interest_bearing_debt == 100.0
    assert not any(p.startswith("interest_bearing_debt") for p in data.proxies)
