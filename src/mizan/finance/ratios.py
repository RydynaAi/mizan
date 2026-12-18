"""Fundamental ratios, margins, growth and leverage from point-in-time statements."""

from __future__ import annotations

from pydantic import BaseModel, Field

from mizan.finance.statements import StatementView


def safe_div(numerator: float | None, denominator: float | None) -> float | None:
    """Divide, returning None when either side is missing or the denominator is zero."""
    if numerator is None or denominator is None or denominator == 0:
        return None
    return numerator / denominator


def cagr(first: float | None, last: float | None, years: float) -> float | None:
    """Compound annual growth rate; None when undefined (non-positive start or end)."""
    if first is None or last is None or years <= 0 or first <= 0 or last <= 0:
        return None
    return (last / first) ** (1 / years) - 1


def yoy(values: list[float]) -> float | None:
    """Change of the last value relative to the size of the one before it."""
    if len(values) < 2 or values[-2] == 0:
        return None
    return (values[-1] - values[-2]) / abs(values[-2])


class FundamentalRatios(BaseModel):
    """Ratios on the analysis date. `inputs` records the period each input came from."""

    revenue_ttm: float | None = None
    net_income_ttm: float | None = None
    ebitda_ttm: float | None = None
    gross_margin: float | None = None
    operating_margin: float | None = None
    net_margin: float | None = None
    ebitda_margin: float | None = None
    roe: float | None = None
    roa: float | None = None
    debt_to_equity: float | None = None
    net_debt: float | None = None
    net_debt_to_ebitda: float | None = None
    interest_coverage: float | None = None
    current_ratio: float | None = None
    revenue_growth_yoy: float | None = None
    net_income_growth_yoy: float | None = None
    revenue_cagr_3y: float | None = None
    fcf_ttm: float | None = None
    fcf_margin: float | None = None
    effective_tax_rate: float | None = None
    inputs: dict[str, str] = Field(default_factory=dict)


def compute_ratios(view: StatementView) -> FundamentalRatios:
    """Compute ratios from TTM flows and the latest balance sheet."""
    flows = {
        k: view.ttm(k)
        for k in (
            "revenue",
            "gross_profit",
            "operating_income",
            "net_income",
            "ebitda",
            "interest_expense",
            "operating_cash_flow",
            "capex",
            "free_cash_flow",
            "pretax_income",
            "tax_provision",
        )
    }
    stocks = {
        k: view.latest(k)
        for k in (
            "total_assets",
            "equity",
            "total_debt",
            "cash",
            "current_assets",
            "current_liabilities",
        )
    }
    v = {k: (o.value if o else None) for k, o in {**flows, **stocks}.items()}
    inputs = {
        k: f"{o.source_item} ({o.freq}, period ending {o.period_end})"
        for k, o in {**flows, **stocks}.items()
        if o is not None
    }

    fcf = v["free_cash_flow"]
    if fcf is None and v["operating_cash_flow"] is not None and v["capex"] is not None:
        fcf = v["operating_cash_flow"] - abs(v["capex"])
    net_debt = (
        v["total_debt"] - v["cash"]
        if v["total_debt"] is not None and v["cash"] is not None
        else None
    )
    interest = abs(v["interest_expense"]) if v["interest_expense"] is not None else None
    tax_rate = safe_div(v["tax_provision"], v["pretax_income"])
    if tax_rate is not None and (v["pretax_income"] or 0) <= 0:
        tax_rate = None

    revenue_annual = view.annual_values("revenue")
    net_annual = view.annual_values("net_income")
    revenue_cagr = (
        cagr(revenue_annual[-4], revenue_annual[-1], 3) if len(revenue_annual) >= 4 else None
    )

    return FundamentalRatios(
        revenue_ttm=v["revenue"],
        net_income_ttm=v["net_income"],
        ebitda_ttm=v["ebitda"],
        gross_margin=safe_div(v["gross_profit"], v["revenue"]),
        operating_margin=safe_div(v["operating_income"], v["revenue"]),
        net_margin=safe_div(v["net_income"], v["revenue"]),
        ebitda_margin=safe_div(v["ebitda"], v["revenue"]),
        roe=safe_div(v["net_income"], v["equity"]),
        roa=safe_div(v["net_income"], v["total_assets"]),
        debt_to_equity=safe_div(v["total_debt"], v["equity"]),
        net_debt=net_debt,
        net_debt_to_ebitda=safe_div(net_debt, v["ebitda"]),
        interest_coverage=safe_div(v["operating_income"], interest),
        current_ratio=safe_div(v["current_assets"], v["current_liabilities"]),
        revenue_growth_yoy=yoy(revenue_annual),
        net_income_growth_yoy=yoy(net_annual),
        revenue_cagr_3y=revenue_cagr,
        fcf_ttm=fcf,
        fcf_margin=safe_div(fcf, v["revenue"]),
        effective_tax_rate=tax_rate,
        inputs=inputs,
    )
