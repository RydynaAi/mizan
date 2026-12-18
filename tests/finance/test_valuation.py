import itertools

import numpy as np
import pandas as pd
import pytest

from mizan.finance import valuation as v
from tests.conftest import trading_days


def test_capm_and_wacc_hand_values():
    assert v.capm_cost_of_equity(0.05, 1.2, 0.06) == pytest.approx(0.122)
    assert v.wacc(600, 400, 0.12, 0.06, 0.2) == pytest.approx(0.0912)


def test_wacc_rejects_empty_capital():
    with pytest.raises(v.ValuationError):
        v.wacc(0, 0, 0.1, 0.05, 0.2)


def test_implied_cost_of_debt_bounds():
    assert v.implied_cost_of_debt(10, 200, 0.05) == pytest.approx(0.06)
    assert v.implied_cost_of_debt(1, 200, 0.05) == pytest.approx(0.06)
    assert v.implied_cost_of_debt(-16, 200, 0.05) == pytest.approx(0.08)
    assert v.implied_cost_of_debt(100, 200, 0.05) == pytest.approx(0.15)
    assert v.implied_cost_of_debt(None, 200, 0.05) == pytest.approx(0.06)


def test_growth_path_fades_linearly():
    assert v.growth_path(0.10, 0.02, 5) == pytest.approx([0.10, 0.08, 0.06, 0.04, 0.02])


def test_dcf_hand_example():
    r = v.dcf_fcff(100, 0.10, 0.02, [0.10, 0.10], net_debt=50, shares=10)
    assert r.projected_fcff == pytest.approx([110, 121])
    assert r.pv_explicit == pytest.approx(200)
    assert r.terminal_value == pytest.approx(121 * 1.02 / 0.08)
    assert r.pv_terminal == pytest.approx(1275.0)
    assert r.enterprise_value == pytest.approx(1475.0)
    assert r.value_per_share == pytest.approx(142.5)


@pytest.mark.parametrize(
    ("wacc", "g", "fcff", "shares"),
    [
        (0.02, 0.02, 100, 10),
        (0.01, 0.02, 100, 10),
        (0.1, 0.02, -5, 10),
        (0.1, 0.02, 100, 0),
    ],
)
def test_dcf_rejects_undefined_inputs(wacc, g, fcff, shares):
    with pytest.raises(v.ValuationError):
        v.dcf_fcff(fcff, wacc, g, [0.05], 0, shares)


def test_sensitivity_center_equals_base_and_is_monotonic():
    path = [0.05] * 5
    base = v.dcf_fcff(100, 0.09, 0.025, path, 0, 10).value_per_share
    grid = v.dcf_sensitivity(100, 0.09, 0.025, path, 0, 10)
    assert grid.values_per_share[2][2] == pytest.approx(base)
    col = [row[2] for row in grid.values_per_share]
    assert all(a > b for a, b in itertools.pairwise(col))


def test_justified_pb():
    assert v.justified_pb(0.15, 0.10, 0.02) == pytest.approx(1.625)
    with pytest.raises(v.ValuationError):
        v.justified_pb(0.15, 0.02, 0.02)


def test_multiples_hide_negative_pe():
    m = v.compute_multiples(
        price=10,
        shares=100,
        net_income_ttm=-50,
        equity=500,
        revenue_ttm=2000,
        ebitda_ttm=100,
        net_debt=200,
        dividends_ttm_per_share=0.5,
        fcf_ttm=80,
    )
    assert m.market_cap == 1000
    assert m.enterprise_value == 1200
    assert m.pe_ttm is None
    assert m.pb == pytest.approx(2.0)
    assert m.ev_ebitda == pytest.approx(12.0)
    assert m.dividend_yield_ttm == pytest.approx(0.05)
    assert m.fcf_yield == pytest.approx(0.08)


def test_beta_recovers_known_slope():
    idx = trading_days("2021-01-03", "2024-12-31")
    rng = np.random.default_rng(1)
    bench_ret = rng.normal(0, 0.01, len(idx))
    bench = pd.Series(100 * np.exp(np.cumsum(bench_ret)), index=idx)
    stock = pd.Series(50 * np.exp(np.cumsum(2 * bench_ret)), index=idx)
    beta = v.estimate_beta(stock, bench, weeks=104, blume=False)
    assert beta == pytest.approx(2.0, rel=0.05)
    assert v.estimate_beta(stock, bench, blume=True) == pytest.approx(0.67 * beta + 0.33, rel=0.01)


def test_beta_needs_enough_history():
    idx = trading_days("2024-01-01", "2024-03-01")
    s = pd.Series(np.linspace(1, 2, len(idx)), index=idx)
    assert v.estimate_beta(s, s) is None


def test_peer_relative():
    assert v.peer_relative(12, [10, 8, 12, None, -3]) == pytest.approx(0.2)
    assert v.peer_relative(None, [10]) is None
    assert v.peer_relative(10, []) is None
