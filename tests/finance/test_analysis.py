from datetime import date

import pytest

from mizan.config import ValuationSettings
from mizan.data.pit import PointInTime
from mizan.finance.analysis import value_company
from mizan.finance.returns import total_return, trailing_dividends_per_share
from tests.conftest import make_prices


def test_value_company_non_financial(statements):
    as_of = date(2024, 12, 15)
    prices = make_prices(end="2024-12-15", dividends={"2024-06-02": 1.0})
    bench = make_prices(end="2024-12-15", seed=3)
    pit = PointInTime(as_of)
    report = value_company(pit.statements(statements), prices, bench, as_of, ValuationSettings())
    assert report.dcf is not None
    assert report.wacc is not None
    assert report.wacc > ValuationSettings().terminal_growth
    assert report.sensitivity.values_per_share[2][2] == pytest.approx(report.dcf.value_per_share)
    assert report.multiples.dividend_yield_ttm == pytest.approx(1.0 / report.price)
    assert report.method.startswith("FCFF DCF")


def test_value_company_bank_uses_justified_pb(statements):
    as_of = date(2024, 12, 15)
    prices = make_prices(end="2024-12-15")
    report = value_company(
        PointInTime(as_of).statements(statements),
        prices,
        prices.iloc[0:0],
        as_of,
        ValuationSettings(),
        sector="Financial Services",
    )
    assert report.dcf is None
    assert report.justified_pb is not None
    assert "residual income" in report.method
    assert any("Beta" in n for n in report.notes)


def test_dividend_and_total_return_helpers():
    prices = make_prices(start="2024-01-01", end="2024-03-31", dividends={"2024-02-04": 2.0})
    assert trailing_dividends_per_share(prices, date(2024, 3, 31)) == 2.0
    assert trailing_dividends_per_share(prices, date(2024, 2, 1)) == 0.0
    start, end = prices.index[0].date(), prices.index[-1].date()
    price_only = prices["close"].iloc[-1] / prices["close"].iloc[0] - 1
    assert total_return(prices, start, end) > price_only
