from datetime import UTC, date, datetime, timedelta

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from mizan.data.models import NewsItem
from mizan.data.pit import LookAheadError, PointInTime, fiscal_year_end_month
from tests.conftest import make_prices, make_statements

PRICES = make_prices()
STATEMENTS = make_statements()


def test_prices_include_as_of_bar_by_default():
    as_of = PRICES.index[100].date()
    out = PointInTime(as_of).prices(PRICES)
    assert out.index[-1].date() == as_of


def test_prices_can_exclude_as_of_bar():
    as_of = PRICES.index[100].date()
    out = PointInTime(as_of, include_as_of_bar=False).prices(PRICES)
    assert out.index[-1].date() < as_of


def test_interim_and_annual_lags():
    pit = PointInTime(date(2024, 5, 15))
    assert pit.available_on(date(2024, 3, 31), "quarterly", 12) == date(2024, 4, 30)
    assert pit.available_on(date(2023, 12, 31), "annual", 12) == date(2024, 3, 30)
    assert pit.available_on(date(2023, 12, 31), "quarterly", 12) == date(2024, 3, 30)


def test_statements_filtered_by_publication_not_period_end():
    out = PointInTime(date(2024, 5, 15)).statements(STATEMENTS)
    periods = set(out["period_end"])
    assert date(2024, 3, 31) in periods
    assert date(2024, 6, 30) not in periods
    assert date(2023, 12, 31) in periods


def test_year_end_quarter_waits_for_annual_deadline():
    out = PointInTime(date(2024, 2, 15)).statements(STATEMENTS)
    assert date(2023, 12, 31) not in set(out["period_end"])
    assert date(2022, 12, 31) in set(out["period_end"])


def test_fiscal_year_end_inferred():
    df = STATEMENTS.copy()
    assert fiscal_year_end_month(df) == 12
    df.loc[df["freq"] == "annual", "period_end"] = [
        d.replace(month=6, day=30) for d in df.loc[df["freq"] == "annual", "period_end"]
    ]
    assert fiscal_year_end_month(df) == 6


def test_news_cutoff_is_end_of_riyadh_day():
    as_of = date(2024, 5, 15)
    late_same_day = datetime(2024, 5, 15, 20, 0, tzinfo=UTC)
    next_day = datetime(2024, 5, 15, 21, 30, tzinfo=UTC)
    items = [
        NewsItem(ticker="X", title="a", url="u1", published_at=late_same_day),
        NewsItem(ticker="X", title="b", url="u2", published_at=next_day),
        NewsItem(ticker="X", title="c", url="u3", published_at=late_same_day - timedelta(days=3)),
    ]
    kept = PointInTime(as_of).news(items)
    assert [n.title for n in kept] == ["a", "c"]


def test_assertions_catch_leaks():
    pit = PointInTime(PRICES.index[50].date())
    with pytest.raises(LookAheadError):
        pit.assert_prices(PRICES)
    with pytest.raises(LookAheadError):
        pit.assert_statements(STATEMENTS)
    leaked = PointInTime(date(2030, 1, 1)).statements(STATEMENTS)
    with pytest.raises(LookAheadError):
        pit.assert_statements(leaked)


@settings(max_examples=60, deadline=None)
@given(st.dates(min_value=date(2021, 1, 1), max_value=date(2025, 6, 30)))
def test_no_row_after_as_of_ever_passes(as_of):
    pit = PointInTime(as_of)
    prices = pit.prices(PRICES)
    assert prices.empty or max(prices.index.date) <= as_of
    st_rows = pit.statements(STATEMENTS)
    assert st_rows.empty or max(st_rows["available_on"]) <= as_of
    assert st_rows.empty or all(pd.to_datetime(st_rows["period_end"]).dt.date < as_of)
    pit.assert_prices(prices)
    pit.assert_statements(st_rows)
