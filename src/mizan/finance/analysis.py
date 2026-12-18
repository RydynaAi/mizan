"""End-to-end deterministic valuation for one ticker on one date."""

from __future__ import annotations

from datetime import date

import pandas as pd
from pydantic import BaseModel, Field

from mizan.config import ValuationSettings
from mizan.finance import valuation as v
from mizan.finance.ratios import FundamentalRatios, compute_ratios
from mizan.finance.returns import trailing_dividends_per_share
from mizan.finance.statements import StatementView

FINANCIAL_SECTORS = {"financial services", "financials", "banks"}


class ValuationReport(BaseModel):
    as_of: date
    price: float
    shares: float | None
    ratios: FundamentalRatios
    multiples: v.Multiples
    beta: float | None
    cost_of_equity: float | None
    cost_of_debt: float | None
    tax_rate: float
    wacc: float | None
    dcf: v.DCFResult | None = None
    sensitivity: v.SensitivityGrid | None = None
    justified_pb: float | None = None
    justified_price_pb: float | None = None
    method: str
    notes: list[str] = Field(default_factory=list)


def is_financial(sector: str | None) -> bool:
    return bool(sector) and sector.strip().lower() in FINANCIAL_SECTORS


def value_company(
    statements: pd.DataFrame,
    prices: pd.DataFrame,
    benchmark: pd.DataFrame,
    as_of: date,
    settings: ValuationSettings,
    sector: str | None = None,
) -> ValuationReport:
    """Ratios, multiples, cost of capital and an intrinsic value estimate.

    All inputs must already be point-in-time filtered for `as_of`.
    """
    if prices.empty:
        raise v.ValuationError("No prices on or before the analysis date")
    view = StatementView(statements)
    ratios = compute_ratios(view)
    notes: list[str] = []
    price = float(prices["close"].iloc[-1])
    shares_obs = view.latest("shares_outstanding")
    shares = shares_obs.value if shares_obs else None
    if shares is None:
        notes.append("Share count unavailable; market-cap based figures omitted.")
    equity_obs = view.latest("equity")
    dps = trailing_dividends_per_share(prices, as_of)
    multiples = v.compute_multiples(
        price=price,
        shares=shares,
        net_income_ttm=ratios.net_income_ttm,
        equity=equity_obs.value if equity_obs else None,
        revenue_ttm=ratios.revenue_ttm,
        ebitda_ttm=ratios.ebitda_ttm,
        net_debt=ratios.net_debt,
        dividends_ttm_per_share=dps if dps > 0 else None,
        fcf_ttm=ratios.fcf_ttm,
    )

    beta = None
    if not benchmark.empty:
        beta = v.estimate_beta(
            prices["close"],
            benchmark["close"],
            settings.beta_lookback_weeks,
            settings.blume_adjust_beta,
        )
    if beta is None:
        notes.append("Beta could not be estimated (too little overlapping history); used 1.0.")
    beta_used = beta if beta is not None else 1.0
    ke = v.capm_cost_of_equity(settings.risk_free_rate, beta_used, settings.equity_risk_premium)
    tax = ratios.effective_tax_rate
    tax_rate = min(max(tax, 0.0), 0.25) if tax is not None else settings.default_tax_rate
    debt_obs = view.latest("total_debt")
    interest_obs = view.ttm("interest_expense")
    kd = v.implied_cost_of_debt(
        interest_obs.value if interest_obs else None,
        debt_obs.value if debt_obs else None,
        settings.risk_free_rate,
    )

    report = ValuationReport(
        as_of=as_of,
        price=price,
        shares=shares,
        ratios=ratios,
        multiples=multiples,
        beta=beta,
        cost_of_equity=ke,
        cost_of_debt=kd,
        tax_rate=tax_rate,
        wacc=None,
        method="multiples only",
        notes=notes,
    )

    if is_financial(sector):
        if ratios.roe is not None and equity_obs and shares:
            try:
                jpb = v.justified_pb(ratios.roe, ke, settings.terminal_growth)
                report.justified_pb = jpb
                report.justified_price_pb = jpb * equity_obs.value / shares
                report.method = "justified P/B (residual income), financial sector"
            except v.ValuationError as exc:
                notes.append(f"Justified P/B undefined: {exc}")
        notes.append("DCF on free cash flow to firm is not meaningful for banks; skipped.")
        return report

    if multiples.market_cap is None:
        return report
    debt_value = debt_obs.value if debt_obs else 0.0
    report.wacc = v.wacc(multiples.market_cap, debt_value, ke, kd, tax_rate)
    base = ratios.fcf_ttm
    if base is not None and interest_obs is not None:
        base += abs(interest_obs.value) * (1 - tax_rate)
    if base is None or base <= 0 or shares is None or ratios.net_debt is None:
        notes.append("DCF skipped: free cash flow to firm is missing or not positive.")
        return report
    initial = (
        ratios.revenue_cagr_3y
        if ratios.revenue_cagr_3y is not None
        else (ratios.revenue_growth_yoy or 0.0)
    )
    initial = min(max(initial, settings.min_initial_growth), settings.max_initial_growth)
    path = v.growth_path(initial, settings.terminal_growth, settings.explicit_years)
    try:
        report.dcf = v.dcf_fcff(
            base, report.wacc, settings.terminal_growth, path, ratios.net_debt, shares
        )
        report.sensitivity = v.dcf_sensitivity(
            base, report.wacc, settings.terminal_growth, path, ratios.net_debt, shares
        )
        report.method = "FCFF DCF with multiples cross-check"
    except v.ValuationError as exc:
        notes.append(f"DCF undefined: {exc}")
    return report
