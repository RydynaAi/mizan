"""Provider protocols."""

from __future__ import annotations

from datetime import date
from typing import Protocol, runtime_checkable

import pandas as pd

from mizan.data.models import CompanyProfile, NewsItem


class DataProviderError(RuntimeError):
    """Raised when a provider cannot return data."""


@runtime_checkable
class PriceProvider(Protocol):
    name: str

    def fetch_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        """Daily bars indexed by date with columns open, high, low, close, volume,
        dividends and splits."""
        ...


@runtime_checkable
class FundamentalsProvider(Protocol):
    name: str

    def fetch_statements(self, ticker: str) -> pd.DataFrame:
        """Long-form statements with columns statement, freq, period_end, item, value."""
        ...

    def fetch_profile(self, ticker: str) -> CompanyProfile:
        """Static company description."""
        ...


@runtime_checkable
class NewsProvider(Protocol):
    name: str

    def fetch_news(self, ticker: str, profile: CompanyProfile | None) -> list[NewsItem]:
        """Recent headlines about the company."""
        ...
