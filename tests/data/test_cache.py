from datetime import UTC, date, datetime, timedelta

import pytest

from mizan.data.cache import DataCache
from mizan.data.models import CompanyProfile, NewsItem
from tests.conftest import make_prices, make_statements


@pytest.fixture
def cache(tmp_path):
    c = DataCache(tmp_path / "cache.duckdb")
    yield c
    c.close()


def test_price_roundtrip(cache):
    df = make_prices(start="2024-01-01", end="2024-02-29")
    cache.put_prices("2222.SR", df, date(2024, 1, 1), date(2024, 2, 29))
    out = cache.get_prices("2222.SR")
    assert len(out) == len(df)
    assert out["close"].iloc[-1] == pytest.approx(df["close"].iloc[-1])
    assert len(cache.get_prices("2222.SR", date(2024, 2, 1), date(2024, 2, 10))) > 0


def test_price_upsert_does_not_duplicate(cache):
    df = make_prices(start="2024-01-01", end="2024-01-31")
    cache.put_prices("X", df, date(2024, 1, 1), date(2024, 1, 31))
    cache.put_prices("X", df, date(2024, 1, 1), date(2024, 1, 31))
    assert len(cache.get_prices("X")) == len(df)


def test_statement_roundtrip(cache):
    df = make_statements()
    cache.put_statements("X", df)
    assert len(cache.get_statements("X")) == len(df)


def test_news_and_profile_roundtrip(cache):
    item = NewsItem(
        ticker="X",
        title="t",
        url="https://e.com/1",
        published_at=datetime(2024, 5, 1, tzinfo=UTC),
        lang="en",
        feed="f",
    )
    cache.put_news("X", [item, item])
    got = cache.get_news("X")
    assert len(got) == 1
    assert got[0].id == item.id
    cache.put_profile(CompanyProfile(ticker="X", name="Co", sector="Energy"))
    assert cache.get_profile("X").sector == "Energy"


def test_freshness_rules(cache):
    assert not cache.is_fresh("X", "prices", timedelta(hours=1))
    cache.put_prices(
        "X", make_prices(start="2024-01-01", end="2024-01-31"), date(2024, 1, 1), date(2024, 1, 31)
    )
    assert cache.is_fresh("X", "prices", timedelta(seconds=0), date(2024, 1, 5), date(2024, 1, 20))
    assert not cache.is_fresh(
        "X", "prices", timedelta(hours=1), date(2023, 12, 1), date(2024, 1, 20)
    )
    assert not cache.is_fresh(
        "X", "prices", timedelta(hours=1), date(2024, 1, 5), date(2024, 2, 20)
    )
