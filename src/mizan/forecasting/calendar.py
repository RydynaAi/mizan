"""Tadawul trading calendar helpers."""

from __future__ import annotations

import pandas as pd

TADAWUL_WEEKMASK = "Sun Mon Tue Wed Thu"


def next_trading_days(last: pd.Timestamp, count: int) -> pd.DatetimeIndex:
    """The next `count` Sunday-to-Thursday sessions after `last`. Public holidays are ignored."""
    start = pd.Timestamp(last).normalize() + pd.Timedelta(days=1)
    return pd.bdate_range(start, periods=count, freq="C", weekmask=TADAWUL_WEEKMASK)
