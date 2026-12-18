"""Uniform access to long-form statements, independent of provider line-item names."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pandas as pd

ALIASES: dict[str, tuple[str, ...]] = {
    "revenue": ("Total Revenue", "Operating Revenue", "Revenue"),
    "gross_profit": ("Gross Profit",),
    "operating_income": ("Operating Income", "EBIT"),
    "ebit": ("EBIT", "Operating Income"),
    "ebitda": ("EBITDA", "Normalized EBITDA"),
    "net_income": (
        "Net Income Common Stockholders",
        "Net Income",
        "Net Income From Continuing Operation Net Minority Interest",
    ),
    "pretax_income": ("Pretax Income",),
    "tax_provision": ("Tax Provision",),
    "interest_expense": ("Interest Expense", "Interest Expense Non Operating"),
    "interest_income": ("Interest Income", "Interest Income Non Operating"),
    "depreciation": (
        "Depreciation And Amortization",
        "Depreciation Amortization Depletion",
        "Reconciled Depreciation",
    ),
    "total_assets": ("Total Assets",),
    "current_assets": ("Current Assets",),
    "current_liabilities": ("Current Liabilities",),
    "total_liabilities": ("Total Liabilities Net Minority Interest",),
    "equity": ("Stockholders Equity", "Common Stock Equity"),
    "total_debt": ("Total Debt",),
    "cash": ("Cash And Cash Equivalents", "Cash Financial"),
    "cash_and_short_term_investments": ("Cash Cash Equivalents And Short Term Investments",),
    "short_term_investments": ("Other Short Term Investments", "Short Term Investments"),
    "shares_outstanding": ("Ordinary Shares Number", "Share Issued"),
    "operating_cash_flow": (
        "Operating Cash Flow",
        "Cash Flow From Continuing Operating Activities",
    ),
    "capex": ("Capital Expenditure",),
    "free_cash_flow": ("Free Cash Flow",),
    "dividends_paid": ("Cash Dividends Paid", "Common Stock Dividend Paid"),
}

STOCK_ITEMS = {
    "total_assets",
    "current_assets",
    "current_liabilities",
    "total_liabilities",
    "equity",
    "total_debt",
    "cash",
    "cash_and_short_term_investments",
    "short_term_investments",
    "shares_outstanding",
}


@dataclass(frozen=True)
class Observation:
    value: float
    period_end: date
    freq: str
    source_item: str


class StatementView:
    """Read-only view over point-in-time filtered statement rows."""

    def __init__(self, rows: pd.DataFrame) -> None:
        self.rows = rows.copy()
        if not self.rows.empty:
            self.rows["period_end"] = pd.to_datetime(self.rows["period_end"]).dt.date

    def _matching(self, key: str, freq: str) -> tuple[pd.DataFrame, str | None]:
        if self.rows.empty:
            return self.rows, None
        subset = self.rows[self.rows["freq"] == freq]
        for name in ALIASES.get(key, (key,)):
            hit = subset[subset["item"] == name]
            if not hit.empty:
                return hit.sort_values("period_end"), name
        return subset.iloc[0:0], None

    def series(self, key: str, freq: str = "annual") -> pd.Series:
        """Values by period end, oldest first."""
        hit, _ = self._matching(key, freq)
        if hit.empty:
            return pd.Series(dtype=float)
        return pd.Series(hit["value"].to_numpy(dtype=float), index=list(hit["period_end"]))

    def latest(self, key: str, freq: str | None = None) -> Observation | None:
        """Most recent value, preferring the latest period across frequencies."""
        candidates: list[Observation] = []
        for f in [freq] if freq else ["quarterly", "annual"]:
            hit, name = self._matching(key, f)
            if not hit.empty and name is not None:
                last = hit.iloc[-1]
                candidates.append(Observation(float(last["value"]), last["period_end"], f, name))
        if not candidates:
            return None
        return max(candidates, key=lambda o: (o.period_end, o.freq == "quarterly"))

    def ttm(self, key: str) -> Observation | None:
        """Trailing twelve months: last four contiguous quarters, else the last annual value."""
        if key in STOCK_ITEMS:
            return self.latest(key)
        hit, name = self._matching(key, "quarterly")
        annual = self.latest(key, "annual")
        if len(hit) >= 4 and name is not None:
            last4 = hit.iloc[-4:]
            ends = list(last4["period_end"])
            span = (ends[-1] - ends[0]).days
            if 250 <= span <= 300 and (annual is None or ends[-1] >= annual.period_end):
                return Observation(float(last4["value"].sum()), ends[-1], "ttm", name)
        return annual

    def annual_values(self, key: str) -> list[float]:
        return [float(v) for v in self.series(key, "annual").to_numpy()]
