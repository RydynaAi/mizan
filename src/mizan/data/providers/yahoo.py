"""Yahoo Finance via yfinance. Yahoo data is intended for personal use; see docs/data-sources.md."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Any

import pandas as pd

from mizan.data.models import PRICE_COLUMNS, CompanyProfile, NewsItem
from mizan.data.providers.base import DataProviderError

_STATEMENT_ATTRS: dict[tuple[str, str], str] = {
    ("income", "annual"): "income_stmt",
    ("income", "quarterly"): "quarterly_income_stmt",
    ("balance", "annual"): "balance_sheet",
    ("balance", "quarterly"): "quarterly_balance_sheet",
    ("cashflow", "annual"): "cashflow",
    ("cashflow", "quarterly"): "quarterly_cashflow",
}

_PRICE_RENAME = {
    "Open": "open",
    "High": "high",
    "Low": "low",
    "Close": "close",
    "Volume": "volume",
    "Dividends": "dividends",
    "Stock Splits": "splits",
}


class YahooProvider:
    """Prices, statements, profile and headlines for `.SR` tickers."""

    name = "yahoo"

    def __init__(self, ticker_factory: Any = None) -> None:
        if ticker_factory is None:
            import yfinance as yf  # noqa: PLC0415

            ticker_factory = yf.Ticker
        self._ticker = ticker_factory

    def fetch_prices(self, ticker: str, start: date, end: date) -> pd.DataFrame:
        try:
            raw = self._ticker(ticker).history(
                start=start.isoformat(),
                end=(end + timedelta(days=1)).isoformat(),
                interval="1d",
                auto_adjust=False,
                actions=True,
            )
        except Exception as exc:
            raise DataProviderError(f"Yahoo price download failed for {ticker}: {exc}") from exc
        return normalize_prices(raw)

    def fetch_statements(self, ticker: str) -> pd.DataFrame:
        handle = self._ticker(ticker)
        frames = []
        for (statement, freq), attr in _STATEMENT_ATTRS.items():
            try:
                wide = getattr(handle, attr)
            except Exception as exc:
                raise DataProviderError(f"Yahoo {attr} failed for {ticker}: {exc}") from exc
            frames.append(melt_statement(wide, statement, freq))
        frames = [f for f in frames if not f.empty]
        if not frames:
            return pd.DataFrame(columns=["statement", "freq", "period_end", "item", "value"])
        return pd.concat(frames, ignore_index=True)

    def fetch_profile(self, ticker: str) -> CompanyProfile:
        try:
            info: dict[str, Any] = self._ticker(ticker).info or {}
        except Exception:
            info = {}
        return CompanyProfile(
            ticker=ticker,
            name=info.get("longName") or info.get("shortName"),
            sector=info.get("sector"),
            industry=info.get("industry"),
            currency=info.get("financialCurrency") or info.get("currency") or "SAR",
            source=self.name,
        )

    def fetch_news(self, ticker: str, profile: CompanyProfile | None) -> list[NewsItem]:
        try:
            raw = self._ticker(ticker).news or []
        except Exception:
            return []
        items = [parse_yahoo_news(ticker, entry) for entry in raw]
        return [i for i in items if i is not None]


def normalize_prices(raw: pd.DataFrame) -> pd.DataFrame:
    """Rename yfinance columns and index the frame by naive trading date."""
    if raw is None or raw.empty:
        return pd.DataFrame(columns=PRICE_COLUMNS, index=pd.DatetimeIndex([], name="date"))
    df = raw.rename(columns=_PRICE_RENAME).reindex(columns=PRICE_COLUMNS)
    df[["dividends", "splits"]] = df[["dividends", "splits"]].fillna(0.0)
    index = pd.DatetimeIndex(df.index)
    if index.tz is not None:
        index = index.tz_localize(None)
    df.index = pd.DatetimeIndex(index.normalize(), name="date")
    df = df.dropna(subset=["close"])
    return df[~df.index.duplicated(keep="last")].sort_index()


def melt_statement(wide: pd.DataFrame | None, statement: str, freq: str) -> pd.DataFrame:
    """Turn a yfinance statement (items x periods) into long rows."""
    if wide is None or wide.empty:
        return pd.DataFrame(columns=["statement", "freq", "period_end", "item", "value"])
    long = (
        wide.rename_axis(index="item", columns="period_end")
        .stack(future_stack=True)
        .rename("value")
        .reset_index()
        .dropna(subset=["value"])
    )
    long["period_end"] = pd.to_datetime(long["period_end"]).dt.date
    long["value"] = pd.to_numeric(long["value"], errors="coerce")
    long = long.dropna(subset=["value"])
    long.insert(0, "freq", freq)
    long.insert(0, "statement", statement)
    return long[["statement", "freq", "period_end", "item", "value"]]


def parse_yahoo_news(ticker: str, entry: dict[str, Any]) -> NewsItem | None:
    """Parse both the legacy and the current yfinance news shapes."""
    content = entry.get("content") if isinstance(entry.get("content"), dict) else None
    if content is not None:
        title = content.get("title")
        url = (content.get("canonicalUrl") or {}).get("url") or (
            content.get("clickThroughUrl") or {}
        ).get("url")
        publisher = (content.get("provider") or {}).get("displayName")
        stamp = content.get("pubDate") or content.get("displayTime")
        published = pd.to_datetime(stamp, utc=True).to_pydatetime() if stamp else None
    else:
        title = entry.get("title")
        url = entry.get("link")
        publisher = entry.get("publisher")
        epoch = entry.get("providerPublishTime")
        published = datetime.fromtimestamp(epoch, tz=UTC) if epoch else None
    if not title or not url or published is None:
        return None
    return NewsItem(
        ticker=ticker,
        title=str(title),
        url=str(url),
        publisher=publisher,
        published_at=published,
        lang=guess_lang(str(title)),
        feed="yahoo",
    )


def guess_lang(text: str) -> str:
    """Classify text as Arabic or English by script."""
    arabic = sum(1 for ch in text if "\u0600" <= ch <= "\u06ff")
    letters = sum(1 for ch in text if ch.isalpha())
    if letters == 0:
        return "unknown"
    return "ar" if arabic / letters > 0.3 else "en"
