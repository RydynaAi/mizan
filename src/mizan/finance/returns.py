"""Price-derived per-share helpers that respect the analysis date."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd


def trailing_dividends_per_share(prices: pd.DataFrame, as_of: date, days: int = 365) -> float:
    """Sum of cash dividends with ex-dates in the trailing window ending on `as_of`."""
    if prices.empty or "dividends" not in prices:
        return 0.0
    index = pd.DatetimeIndex(prices.index)
    mask = (index.date > as_of - timedelta(days=days)) & (index.date <= as_of)
    return float(prices.loc[mask, "dividends"].fillna(0).sum())


def total_return(prices: pd.DataFrame, start: date, end: date) -> float | None:
    """Total return between two dates with dividends reinvested on ex-date."""
    if prices.empty:
        return None
    index = pd.DatetimeIndex(prices.index)
    window = prices.loc[(index.date >= start) & (index.date <= end)]
    if len(window) < 2:
        return None
    close = window["close"]
    div = window["dividends"].fillna(0)
    growth = (close + div) / close.shift(1)
    return float(growth.iloc[1:].prod() - 1)
