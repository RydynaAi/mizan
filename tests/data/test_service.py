from datetime import UTC, date, datetime

import pytest

from mizan.config import MizanConfig
from mizan.data.cache import DataCache
from mizan.data.models import CompanyProfile, NewsItem
from mizan.data.providers.base import DataProviderError
from mizan.data.service import MarketData
from tests.conftest import make_prices, make_statements


class CountingProvider:
    name = "fake"

    def __init__(self):
        self.price_calls = 0
        self.statement_calls = 0
        self.fail_statements = False
        self.prices = make_prices(start="2021-01-03", end="2024-12-31")

    def fetch_prices(self, ticker, start, end):
        self.price_calls += 1
        idx = self.prices.index
        return self.prices.loc[(idx.date >= start) & (idx.date <= end)]

    def fetch_statements(self, ticker):
        self.statement_calls += 1
        if self.fail_statements:
            raise DataProviderError("down")
        return make_statements()

    def fetch_profile(self, ticker):
        return CompanyProfile(ticker=ticker, name="Co", sector="Energy")


class StaticNews:
    name = "static"

    def fetch_news(self, ticker, profile):
        return [
            NewsItem(
                ticker=ticker, title="old", url="u1", published_at=datetime(2024, 1, 1, tzinfo=UTC)
            ),
            NewsItem(
                ticker=ticker,
                title="future",
                url="u2",
                published_at=datetime(2030, 1, 1, tzinfo=UTC),
            ),
        ]


@pytest.fixture
def service(tmp_path):
    provider = CountingProvider()
    cache = DataCache(tmp_path / "c.duckdb")
    md = MarketData(MizanConfig(), cache, provider, provider, [StaticNews()])
    yield md, provider
    cache.close()


def test_prices_are_point_in_time_and_cached(service):
    md, provider = service
    as_of = date(2024, 6, 13)
    first = md.prices("2222.SR", as_of, lookback_days=365)
    assert max(first.index.date) <= as_of
    md.prices("2222.SR", date(2024, 5, 1), lookback_days=200)
    assert provider.price_calls == 1


def test_statements_respect_publication_lag(service):
    md, provider = service
    rows = md.statements("2222.SR", date(2024, 5, 15))
    assert date(2024, 6, 30) not in set(rows["period_end"])
    md.statements("2222.SR", date(2024, 12, 1))
    assert provider.statement_calls == 1


def test_statement_outage_uses_cache(service):
    md, provider = service
    md.statements("X", date(2024, 12, 1))
    provider.fail_statements = True
    md.cache._con.execute("DELETE FROM fetch_log WHERE kind='statements'")
    assert not md.statements("X", date(2024, 12, 1)).empty


def test_news_filtered_to_as_of(service):
    md, _ = service
    today = date.today()
    titles = [n.title for n in md.news("2222.SR", today)]
    assert "old" in titles
    assert "future" not in titles
    assert [n.title for n in md.news("2222.SR", date(2023, 6, 1))] == []
