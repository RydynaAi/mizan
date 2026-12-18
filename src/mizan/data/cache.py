"""DuckDB cache for raw downloads. Point-in-time filtering happens on read, not on write."""

from __future__ import annotations

import functools
import json
import threading
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, TypeVar

import duckdb
import pandas as pd

from mizan.data.models import PRICE_COLUMNS, CompanyProfile, NewsItem

F = TypeVar("F", bound=Callable[..., Any])


def _locked(method: F) -> F:
    @functools.wraps(method)
    def wrapper(self: DataCache, *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            return method(self, *args, **kwargs)

    return wrapper  # type: ignore[return-value]


_SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    ticker VARCHAR, date DATE, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
    volume DOUBLE, dividends DOUBLE, splits DOUBLE, fetched_at TIMESTAMP,
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS statements (
    ticker VARCHAR, statement VARCHAR, freq VARCHAR, period_end DATE, item VARCHAR,
    value DOUBLE, fetched_at TIMESTAMP,
    PRIMARY KEY (ticker, statement, freq, period_end, item)
);
CREATE TABLE IF NOT EXISTS news (
    ticker VARCHAR, id VARCHAR, title VARCHAR, url VARCHAR, publisher VARCHAR,
    published_at TIMESTAMPTZ, lang VARCHAR, feed VARCHAR, fetched_at TIMESTAMP,
    PRIMARY KEY (ticker, id)
);
CREATE TABLE IF NOT EXISTS profiles (
    ticker VARCHAR PRIMARY KEY, payload VARCHAR, fetched_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS fetch_log (
    ticker VARCHAR, kind VARCHAR, fetched_at TIMESTAMP, start_date DATE, end_date DATE,
    PRIMARY KEY (ticker, kind)
);
"""


class DataCache:
    """Append-mostly local store so repeated runs and backtests do not re-download data."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._root = duckdb.connect(str(path))
        self._root.execute(_SCHEMA)
        self._lock = threading.RLock()

    @property
    def _con(self) -> duckdb.DuckDBPyConnection:
        return self._root.cursor()

    def close(self) -> None:
        self._root.close()

    @_locked
    def last_fetch(
        self, ticker: str, kind: str
    ) -> tuple[datetime, date | None, date | None] | None:
        row = self._con.execute(
            "SELECT fetched_at, start_date, end_date FROM fetch_log WHERE ticker=? AND kind=?",
            [ticker, kind],
        ).fetchone()
        return (row[0], row[1], row[2]) if row else None

    @_locked
    def is_fresh(
        self,
        ticker: str,
        kind: str,
        ttl: timedelta,
        start: date | None = None,
        end: date | None = None,
    ) -> bool:
        """True if `kind` data for `ticker` covers [start, end] and, when needed, is recent."""
        log = self.last_fetch(ticker, kind)
        if log is None:
            return False
        fetched_at, cached_start, cached_end = log
        covers = (start is None or (cached_start is not None and cached_start <= start)) and (
            end is None or (cached_end is not None and cached_end >= end)
        )
        if covers and end is not None and end < fetched_at.date():
            return True
        return covers and _utcnow() - fetched_at < ttl

    @_locked
    def _log(self, ticker: str, kind: str, start: date | None, end: date | None) -> None:
        self._con.execute(
            "INSERT OR REPLACE INTO fetch_log VALUES (?, ?, ?, ?, ?)",
            [ticker, kind, _utcnow(), start, end],
        )

    @_locked
    def put_prices(self, ticker: str, df: pd.DataFrame, start: date, end: date) -> None:
        if not df.empty:
            frame = df.reindex(columns=PRICE_COLUMNS).copy()
            frame.insert(0, "date", pd.DatetimeIndex(frame.index).date)
            frame.insert(0, "ticker", ticker)
            frame["fetched_at"] = _utcnow()
            cur = self._con
            cur.register("incoming", frame.reset_index(drop=True))
            cur.execute("INSERT OR REPLACE INTO prices SELECT * FROM incoming")
            cur.unregister("incoming")
        self._log(ticker, "prices", start, end)

    @_locked
    def get_prices(
        self, ticker: str, start: date | None = None, end: date | None = None
    ) -> pd.DataFrame:
        df = self._con.execute(
            "SELECT * EXCLUDE (ticker, fetched_at) FROM prices WHERE ticker=? "
            "AND (? IS NULL OR date >= ?) AND (? IS NULL OR date <= ?) ORDER BY date",
            [ticker, start, start, end, end],
        ).df()
        if df.empty:
            return pd.DataFrame(columns=PRICE_COLUMNS, index=pd.DatetimeIndex([], name="date"))
        return df.set_index(pd.DatetimeIndex(df.pop("date"), name="date"))

    @_locked
    def put_statements(self, ticker: str, df: pd.DataFrame) -> None:
        if not df.empty:
            frame = df[["statement", "freq", "period_end", "item", "value"]].copy()
            frame["period_end"] = pd.to_datetime(frame["period_end"]).dt.date
            frame.insert(0, "ticker", ticker)
            frame["fetched_at"] = _utcnow()
            cur = self._con
            cur.register("incoming", frame.reset_index(drop=True))
            cur.execute("INSERT OR REPLACE INTO statements SELECT * FROM incoming")
            cur.unregister("incoming")
        self._log(ticker, "statements", None, None)

    @_locked
    def get_statements(self, ticker: str) -> pd.DataFrame:
        return self._con.execute(
            "SELECT statement, freq, period_end, item, value FROM statements WHERE ticker=? "
            "ORDER BY statement, freq, period_end, item",
            [ticker],
        ).df()

    @_locked
    def put_news(self, ticker: str, items: list[NewsItem]) -> None:
        now = _utcnow()
        rows = [
            [ticker, n.id, n.title, n.url, n.publisher, n.published_at, n.lang, n.feed, now]
            for n in items
        ]
        if rows:
            self._con.executemany(
                "INSERT OR IGNORE INTO news VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows
            )
        self._log(ticker, "news", None, None)

    @_locked
    def get_news(self, ticker: str) -> list[NewsItem]:
        rows = self._con.execute(
            "SELECT id, title, url, publisher, published_at, lang, feed FROM news "
            "WHERE ticker=? ORDER BY published_at DESC",
            [ticker],
        ).fetchall()
        return [
            NewsItem(
                ticker=ticker,
                id=r[0],
                title=r[1],
                url=r[2],
                publisher=r[3],
                published_at=r[4],
                lang=r[5],
                feed=r[6],
            )
            for r in rows
        ]

    @_locked
    def put_profile(self, profile: CompanyProfile) -> None:
        self._con.execute(
            "INSERT OR REPLACE INTO profiles VALUES (?, ?, ?)",
            [profile.ticker, profile.model_dump_json(), _utcnow()],
        )
        self._log(profile.ticker, "profile", None, None)

    @_locked
    def get_profile(self, ticker: str) -> CompanyProfile | None:
        row = self._con.execute("SELECT payload FROM profiles WHERE ticker=?", [ticker]).fetchone()
        return CompanyProfile.model_validate(json.loads(row[0])) if row else None


def _utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)
