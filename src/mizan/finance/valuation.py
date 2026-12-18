"""Cost of capital, discounted cash flow and relative valuation."""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
import pandas as pd
from pydantic import BaseModel, Field

from mizan.finance.ratios import safe_div


class ValuationError(ValueError):
    """Raised when inputs make a valuation undefined."""


def capm_cost_of_equity(risk_free: float, beta: float, equity_risk_premium: float) -> float:
    return risk_free + beta * equity_risk_premium


def weekly_returns(close: pd.Series) -> pd.Series:
    weekly = close.resample("W-THU").last().dropna()
    return weekly.pct_change().dropna()


def estimate_beta(
    stock_close: pd.Series, bench_close: pd.Series, weeks: int = 104, blume: bool = True
) -> float | None:
    """OLS beta of weekly returns (Sunday–Thursday trading week) versus the benchmark."""
    joined = (
        pd.concat([weekly_returns(stock_close), weekly_returns(bench_close)], axis=1, join="inner")
        .dropna()
        .tail(weeks)
    )
    if len(joined) < 26:
        return None
    s, b = joined.iloc[:, 0].to_numpy(), joined.iloc[:, 1].to_numpy()
    var = float(np.var(b, ddof=1))
    if var == 0:
        return None
    raw = float(np.cov(s, b, ddof=1)[0, 1] / var)
    return 0.67 * raw + 0.33 if blume else raw


def wacc(
    equity_value: float,
    debt_value: float,
    cost_of_equity: float,
    cost_of_debt: float,
    tax_rate: float,
) -> float:
    total = equity_value + debt_value
    if total <= 0:
        raise ValuationError("Capital structure must be positive")
    return (equity_value / total) * cost_of_equity + (debt_value / total) * cost_of_debt * (
        1 - tax_rate
    )


def implied_cost_of_debt(
    interest_expense: float | None,
    total_debt: float | None,
    risk_free: float,
    floor_spread: float = 0.01,
    cap: float = 0.15,
) -> float:
    """Interest expense over debt, bounded to [risk_free + spread, cap]."""
    raw = safe_div(abs(interest_expense) if interest_expense is not None else None, total_debt)
    floor = risk_free + floor_spread
    if raw is None:
        return floor
    return min(max(raw, floor), cap)


def growth_path(initial: float, terminal: float, years: int) -> list[float]:
    """Growth fading linearly from `initial` in year 1 to `terminal` in the final year."""
    if years == 1:
        return [initial]
    return [initial + (terminal - initial) * i / (years - 1) for i in range(years)]


class DCFResult(BaseModel):
    base_fcff: float
    wacc: float
    terminal_growth: float
    growth_path: list[float]
    projected_fcff: list[float]
    pv_explicit: float
    terminal_value: float
    pv_terminal: float
    enterprise_value: float
    net_debt: float
    equity_value: float
    shares: float
    value_per_share: float
    terminal_share_of_ev: float


def dcf_fcff(
    base_fcff: float,
    wacc_rate: float,
    terminal_growth: float,
    growth: Sequence[float],
    net_debt: float,
    shares: float,
) -> DCFResult:
    """Two-stage free cash flow to firm model with a Gordon growth terminal value."""
    if wacc_rate <= terminal_growth:
        raise ValuationError("WACC must exceed terminal growth")
    if shares <= 0:
        raise ValuationError("Share count must be positive")
    if base_fcff <= 0:
        raise ValuationError("DCF needs positive base free cash flow")
    projected, fcff = [], base_fcff
    for g in growth:
        fcff *= 1 + g
        projected.append(fcff)
    discount = [(1 + wacc_rate) ** (t + 1) for t in range(len(projected))]
    pv_explicit = sum(f / d for f, d in zip(projected, discount, strict=True))
    terminal = projected[-1] * (1 + terminal_growth) / (wacc_rate - terminal_growth)
    pv_terminal = terminal / discount[-1]
    ev = pv_explicit + pv_terminal
    equity = ev - net_debt
    return DCFResult(
        base_fcff=base_fcff,
        wacc=wacc_rate,
        terminal_growth=terminal_growth,
        growth_path=list(growth),
        projected_fcff=projected,
        pv_explicit=pv_explicit,
        terminal_value=terminal,
        pv_terminal=pv_terminal,
        enterprise_value=ev,
        net_debt=net_debt,
        equity_value=equity,
        shares=shares,
        value_per_share=equity / shares,
        terminal_share_of_ev=pv_terminal / ev,
    )


class SensitivityGrid(BaseModel):
    wacc_values: list[float]
    growth_values: list[float]
    values_per_share: list[list[float | None]] = Field(
        description="Rows follow wacc_values, columns follow growth_values"
    )


def dcf_sensitivity(
    base_fcff: float,
    wacc_rate: float,
    terminal_growth: float,
    growth: Sequence[float],
    net_debt: float,
    shares: float,
    wacc_step: float = 0.01,
    growth_step: float = 0.005,
    steps: int = 2,
) -> SensitivityGrid:
    waccs = [wacc_rate + wacc_step * i for i in range(-steps, steps + 1)]
    growths = [terminal_growth + growth_step * i for i in range(-steps, steps + 1)]
    grid: list[list[float | None]] = []
    for w in waccs:
        row: list[float | None] = []
        for g in growths:
            try:
                row.append(dcf_fcff(base_fcff, w, g, growth, net_debt, shares).value_per_share)
            except ValuationError:
                row.append(None)
        grid.append(row)
    return SensitivityGrid(wacc_values=waccs, growth_values=growths, values_per_share=grid)


def justified_pb(roe: float, cost_of_equity: float, growth: float) -> float:
    """Justified price-to-book from the residual income model, used for banks."""
    if cost_of_equity <= growth:
        raise ValuationError("Cost of equity must exceed growth")
    return (roe - growth) / (cost_of_equity - growth)


class Multiples(BaseModel):
    price: float
    market_cap: float | None = None
    enterprise_value: float | None = None
    pe_ttm: float | None = None
    pb: float | None = None
    ps_ttm: float | None = None
    ev_ebitda: float | None = None
    dividend_yield_ttm: float | None = None
    earnings_yield: float | None = None
    fcf_yield: float | None = None


def compute_multiples(
    price: float,
    shares: float | None,
    net_income_ttm: float | None,
    equity: float | None,
    revenue_ttm: float | None,
    ebitda_ttm: float | None,
    net_debt: float | None,
    dividends_ttm_per_share: float | None,
    fcf_ttm: float | None,
) -> Multiples:
    """Price multiples. Negative earnings give no P/E rather than a negative one."""
    market_cap = price * shares if shares else None
    ev = market_cap + net_debt if market_cap is not None and net_debt is not None else None
    pe = safe_div(market_cap, net_income_ttm)
    ev_ebitda = safe_div(ev, ebitda_ttm)
    return Multiples(
        price=price,
        market_cap=market_cap,
        enterprise_value=ev,
        pe_ttm=pe if pe is not None and pe > 0 else None,
        pb=safe_div(market_cap, equity) if equity and equity > 0 else None,
        ps_ttm=safe_div(market_cap, revenue_ttm),
        ev_ebitda=ev_ebitda if ev_ebitda is not None and ev_ebitda > 0 else None,
        dividend_yield_ttm=safe_div(dividends_ttm_per_share, price),
        earnings_yield=safe_div(net_income_ttm, market_cap),
        fcf_yield=safe_div(fcf_ttm, market_cap),
    )


def peer_relative(value: float | None, peers: Sequence[float | None]) -> float | None:
    """Premium (+) or discount (−) of `value` to the median of valid positive peer values."""
    valid = [p for p in peers if p is not None and p > 0 and math.isfinite(p)]
    if value is None or not valid:
        return None
    median = float(np.median(valid))
    return value / median - 1
