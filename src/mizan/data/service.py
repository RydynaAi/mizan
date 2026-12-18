"""Cached, point-in-time market data access used by the MCP tools."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, timedelta

import pandas as pd

from mizan.config import MizanConfig
from mizan.data.cache import DataCache
from mizan.data.models import CompanyProfile, NewsItem
from mizan.data.pit import PointInTime
from mizan.data.providers.base import (
    DataProviderError,
    FundamentalsProvider,
    NewsProvider,
    PriceProvider,
)

PRICE_TTL = timedelta(hours=6)
STATEMENT_TTL = timedelta(days=7)
NEWS_TTL = timedelta(hours=1)
PROFILE_TTL = timedelta(days=30)


class MarketData:
    """Fetches through providers, caches, and returns only what was known on `as_of`."""

    def __init__(
        self,
        config: MizanConfig,
        cache: DataCache,
        prices: PriceProvider,
        fundamentals: FundamentalsProvider,
        news: Sequence[NewsProvider] = (),
    ) -> None:
        self.config = config
        self.cache = cache
        self.price_provider = prices
        self.fundamentals_provider = fundamentals
        self.news_providers = list(news)

    def pit(self, as_of: date) -> PointInTime:
        d = self.config.data
        return PointInTime(
            as_of=as_of,
            interim_lag_days=d.interim_report_lag_days,
            annual_lag_days=d.annual_report_lag_days,
            include_as_of_bar=d.include_as_of_bar,
        )

    def prices(self, ticker: str, as_of: date, lookback_days: int | None = None) -> pd.DataFrame:
        """Daily bars from `as_of - lookback` to `as_of`."""
        lookback = lookback_days or self.config.data.price_lookback_days
        start = as_of - timedelta(days=lookback)
        if not self.cache.is_fresh(ticker, "prices", PRICE_TTL, start, as_of):
            log = self.cache.last_fetch(ticker, "prices")
            fetch_start = min(start, log[1]) if log and log[1] else start
            fetch_end = max(as_of, log[2]) if log and log[2] else as_of
            fetch_end = min(fetch_end, date.today())
            df = self.price_provider.fetch_prices(ticker, fetch_start, fetch_end)
            self.cache.put_prices(ticker, df, fetch_start, fetch_end)
        frame = self.cache.get_prices(ticker, start, as_of)
        filtered = self.pit(as_of).prices(frame)
        self.pit(as_of).assert_prices(filtered)
        return filtered

    def benchmark(self, as_of: date, lookback_days: int | None = None) -> pd.DataFrame:
        """Benchmark index bars (TASI by default)."""
        return self.prices(self.config.data.benchmark_ticker, as_of, lookback_days)

    def statements(self, ticker: str, as_of: date) -> pd.DataFrame:
        """Statement rows already published on `as_of`, with an `available_on` column."""
        if not self.cache.is_fresh(ticker, "statements", STATEMENT_TTL):
            try:
                self.cache.put_statements(
                    ticker, self.fundamentals_provider.fetch_statements(ticker)
                )
            except DataProviderError:
                if self.cache.get_statements(ticker).empty:
                    raise
        pit = self.pit(as_of)
        filtered = pit.statements(self.cache.get_statements(ticker))
        pit.assert_statements(filtered)
        return filtered

    def profile(self, ticker: str) -> CompanyProfile:
        """Static description (name, sector). Not time-dependent."""
        cached = self.cache.get_profile(ticker)
        if cached is not None and self.cache.is_fresh(ticker, "profile", PROFILE_TTL):
            return cached
        profile = self.fundamentals_provider.fetch_profile(ticker)
        self.cache.put_profile(profile)
        return profile

    def news(self, ticker: str, as_of: date) -> list[NewsItem]:
        """Headlines published on or before `as_of`. Fetched items accumulate in the cache."""
        if as_of >= date.today() - timedelta(days=1) and not self.cache.is_fresh(
            ticker, "news", NEWS_TTL
        ):
            profile = self.cache.get_profile(ticker)
            collected: list[NewsItem] = []
            for provider in self.news_providers:
                try:
                    collected.extend(provider.fetch_news(ticker, profile))
                except Exception:
                    continue
            self.cache.put_news(ticker, collected)
        items = self.pit(as_of).news(self.cache.get_news(ticker))
        return items[: self.config.data.news_max_items]
