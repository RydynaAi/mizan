"""Point-in-time filters that prevent look-ahead bias."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from mizan.data.models import NewsItem

RIYADH = ZoneInfo("Asia/Riyadh")


class LookAheadError(AssertionError):
    """Raised when data dated after the analysis date reaches a calculation."""


@dataclass(frozen=True)
class PointInTime:
    """The information set available at the close of `as_of` (Riyadh time)."""

    as_of: date
    interim_lag_days: int = 30
    annual_lag_days: int = 90
    include_as_of_bar: bool = True

    @property
    def cutoff(self) -> datetime:
        """Latest timestamp that counts as known on the analysis date."""
        return datetime.combine(self.as_of, time(23, 59, 59), tzinfo=RIYADH)

    def prices(self, df: pd.DataFrame) -> pd.DataFrame:
        """Keep price rows dated on or before the analysis date."""
        if df.empty:
            return df
        index_dates = pd.DatetimeIndex(df.index).date
        mask = (index_dates <= self.as_of) if self.include_as_of_bar else (index_dates < self.as_of)
        return df.loc[mask]

    def available_on(self, period_end: date, freq: str, fiscal_year_end_month: int) -> date:
        """Date a statement for `period_end` is assumed public, per CMA disclosure deadlines."""
        is_annual = freq == "annual" or period_end.month == fiscal_year_end_month
        lag = self.annual_lag_days if is_annual else self.interim_lag_days
        return period_end + timedelta(days=lag)

    def statements(self, df: pd.DataFrame) -> pd.DataFrame:
        """Keep statement rows whose assumed publication date is on or before the analysis date.

        Expects long-form rows with `freq` and `period_end` columns. Adds `available_on`.
        """
        if df.empty:
            return df.assign(available_on=pd.Series(dtype="object"))
        fy_month = fiscal_year_end_month(df)
        periods = pd.to_datetime(df["period_end"]).dt.date
        available = [
            self.available_on(p, f, fy_month) for p, f in zip(periods, df["freq"], strict=True)
        ]
        out = df.assign(period_end=periods, available_on=available)
        return out.loc[out["available_on"] <= self.as_of].reset_index(drop=True)

    def news(self, items: list[NewsItem]) -> list[NewsItem]:
        """Keep news published on or before the cutoff, newest first."""
        cutoff = self.cutoff
        kept = [n for n in items if _aware(n.published_at) <= cutoff]
        return sorted(kept, key=lambda n: _aware(n.published_at), reverse=True)

    def assert_prices(self, df: pd.DataFrame) -> None:
        """Raise if any price row is after the analysis date."""
        if not df.empty and max(pd.DatetimeIndex(df.index).date) > self.as_of:
            raise LookAheadError(f"Price data after {self.as_of} reached a calculation")

    def assert_statements(self, df: pd.DataFrame) -> None:
        """Raise if any statement row was not yet published on the analysis date."""
        if df.empty:
            return
        if "available_on" not in df.columns:
            raise LookAheadError("Statements were not filtered through PointInTime")
        if max(df["available_on"]) > self.as_of:
            raise LookAheadError(f"Statement published after {self.as_of} reached a calculation")


def fiscal_year_end_month(df: pd.DataFrame) -> int:
    """Infer the fiscal year-end month from annual periods, defaulting to December."""
    annual = df.loc[df["freq"] == "annual", "period_end"]
    if annual.empty:
        return 12
    months = pd.to_datetime(annual).dt.month
    return int(months.mode().iloc[0])


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=ZoneInfo("UTC"))
