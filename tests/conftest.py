from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

TADAWUL_WEEK = "Sun Mon Tue Wed Thu"


def trading_days(start: str, end: str) -> pd.DatetimeIndex:
    return pd.bdate_range(start, end, freq="C", weekmask=TADAWUL_WEEK, name="date")


def make_prices(
    start: str = "2022-01-02",
    end: str = "2024-12-31",
    seed: int = 7,
    drift: float = 0.0003,
    vol: float = 0.015,
    start_price: float = 30.0,
    dividends: dict[str, float] | None = None,
) -> pd.DataFrame:
    idx = trading_days(start, end)
    rng = np.random.default_rng(seed)
    rets = rng.normal(drift, vol, len(idx))
    close = start_price * np.exp(np.cumsum(rets))
    high = close * (1 + rng.uniform(0.001, 0.02, len(idx)))
    low = close * (1 - rng.uniform(0.001, 0.02, len(idx)))
    open_ = np.clip(close * (1 + rng.normal(0, 0.005, len(idx))), low, high)
    volume = rng.integers(1_000_000, 5_000_000, len(idx)).astype(float)
    df = pd.DataFrame(
        {
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
            "dividends": 0.0,
            "splits": 0.0,
        },
        index=idx,
    )
    for day, amount in (dividends or {}).items():
        df.loc[pd.Timestamp(day), "dividends"] = amount
    return df


def _rows(statement: str, freq: str, period_end: str, items: dict[str, float]) -> list[dict]:
    return [
        {
            "statement": statement,
            "freq": freq,
            "period_end": date.fromisoformat(period_end),
            "item": k,
            "value": v,
        }
        for k, v in items.items()
    ]


def make_statements() -> pd.DataFrame:
    """Dec fiscal year, revenue 1000 -> 1331 over 2020-2023, then 2024 quarters."""
    rows: list[dict] = []
    annual = {
        "2020-12-31": 1000.0,
        "2021-12-31": 1100.0,
        "2022-12-31": 1210.0,
        "2023-12-31": 1331.0,
    }
    for end, revenue in annual.items():
        rows += _rows(
            "income",
            "annual",
            end,
            {
                "Total Revenue": revenue,
                "Gross Profit": revenue * 0.4,
                "Operating Income": revenue * 0.2,
                "EBITDA": revenue * 0.25,
                "Net Income": revenue * 0.1,
                "Pretax Income": revenue * 0.12,
                "Tax Provision": revenue * 0.012,
                "Interest Expense": 10.0,
                "Interest Income": 5.0,
            },
        )
        rows += _rows(
            "balance",
            "annual",
            end,
            {
                "Total Assets": 2000.0,
                "Stockholders Equity": 1000.0,
                "Total Debt": 400.0,
                "Cash And Cash Equivalents": 100.0,
                "Other Short Term Investments": 50.0,
                "Current Assets": 600.0,
                "Current Liabilities": 300.0,
                "Ordinary Shares Number": 100.0,
            },
        )
        rows += _rows(
            "cashflow",
            "annual",
            end,
            {
                "Operating Cash Flow": revenue * 0.18,
                "Capital Expenditure": -revenue * 0.06,
                "Free Cash Flow": revenue * 0.12,
            },
        )
    for end in ("2024-03-31", "2024-06-30", "2024-09-30"):
        rows += _rows(
            "income",
            "quarterly",
            end,
            {
                "Total Revenue": 350.0,
                "Net Income": 35.0,
                "Gross Profit": 140.0,
                "Operating Income": 70.0,
                "EBITDA": 87.5,
                "Interest Expense": 2.5,
            },
        )
        rows += _rows(
            "balance",
            "quarterly",
            end,
            {
                "Total Assets": 2100.0,
                "Stockholders Equity": 1050.0,
                "Total Debt": 380.0,
                "Cash And Cash Equivalents": 120.0,
                "Ordinary Shares Number": 100.0,
            },
        )
    rows += _rows(
        "income",
        "quarterly",
        "2023-12-31",
        {
            "Total Revenue": 340.0,
            "Net Income": 34.0,
            "Gross Profit": 136.0,
            "Operating Income": 68.0,
            "EBITDA": 85.0,
            "Interest Expense": 2.5,
        },
    )
    return pd.DataFrame(rows)


@pytest.fixture
def prices() -> pd.DataFrame:
    return make_prices()


@pytest.fixture
def statements() -> pd.DataFrame:
    return make_statements()
