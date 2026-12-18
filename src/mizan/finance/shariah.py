"""AAOIFI-style financial screens. Indicative only; not a fatwa."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from mizan.finance.ratios import safe_div
from mizan.finance.statements import StatementView

Status = Literal["pass", "fail", "insufficient data"]


class ShariahInputs(BaseModel):
    """Inputs to the screen. `proxies` names any input estimated from a broader line item."""

    market_cap: float | None = None
    total_assets: float | None = None
    interest_bearing_debt: float | None = None
    cash_and_interest_bearing_securities: float | None = None
    non_permissible_income: float | None = None
    total_revenue: float | None = None
    dividend_per_share: float | None = None
    proxies: list[str] = Field(default_factory=list)


class ScreenResult(BaseModel):
    name: str
    ratio: float | None
    threshold: float
    status: Status


class ShariahResult(BaseModel):
    denominator: Literal["market_cap", "total_assets"]
    screens: list[ScreenResult]
    overall: Status
    non_permissible_income_ratio: float | None
    purification_per_share: float | None
    proxies: list[str]
    disclaimer: str = (
        "Indicative financial screen only, based on AAOIFI Shariah Standard No. 21 style "
        "ratios. It is not a fatwa and does not replace review by a Shariah board."
    )


def _screen(name: str, ratio: float | None, threshold: float) -> ScreenResult:
    if ratio is None:
        return ScreenResult(name=name, ratio=None, threshold=threshold, status="insufficient data")
    return ScreenResult(
        name=name, ratio=ratio, threshold=threshold, status="pass" if ratio < threshold else "fail"
    )


def screen(
    inputs: ShariahInputs,
    denominator: Literal["market_cap", "total_assets"] = "market_cap",
    max_debt: float = 0.30,
    max_cash: float = 0.30,
    max_income: float = 0.05,
) -> ShariahResult:
    """Run the three financial screens and estimate dividend purification per share."""
    base = inputs.market_cap if denominator == "market_cap" else inputs.total_assets
    if base is not None and base <= 0:
        base = None
    income_ratio = safe_div(inputs.non_permissible_income, inputs.total_revenue)
    if income_ratio is not None:
        income_ratio = max(income_ratio, 0.0)
    screens = [
        _screen("interest_bearing_debt", safe_div(inputs.interest_bearing_debt, base), max_debt),
        _screen(
            "cash_and_interest_bearing_securities",
            safe_div(inputs.cash_and_interest_bearing_securities, base),
            max_cash,
        ),
        _screen("non_permissible_income", income_ratio, max_income),
    ]
    statuses = {s.status for s in screens}
    overall: Status = (
        "fail"
        if "fail" in statuses
        else "insufficient data"
        if "insufficient data" in statuses
        else "pass"
    )
    purification = (
        inputs.dividend_per_share * income_ratio
        if inputs.dividend_per_share is not None and income_ratio is not None
        else None
    )
    return ShariahResult(
        denominator=denominator,
        screens=screens,
        overall=overall,
        non_permissible_income_ratio=income_ratio,
        purification_per_share=purification,
        proxies=list(inputs.proxies),
    )


def inputs_from_statements(
    view: StatementView,
    market_cap: float | None,
    dividend_per_share: float | None,
    overrides: dict[str, float] | None = None,
) -> ShariahInputs:
    """Build screen inputs from statements, using conservative proxies where data is missing.

    Overrides (for example from audited notes) replace proxies by field name.
    """
    overrides = overrides or {}
    proxies: list[str] = []

    def value(key: str) -> float | None:
        obs = view.ttm(key)
        return obs.value if obs else None

    debt = value("total_debt")
    if debt is not None and "interest_bearing_debt" not in overrides:
        proxies.append("interest_bearing_debt = total debt (includes any non-interest debt)")
    cash = value("cash_and_short_term_investments")
    if cash is None:
        parts = [value("cash"), value("short_term_investments")]
        cash = sum(p for p in parts if p is not None) if any(p is not None for p in parts) else None
    if cash is not None and "cash_and_interest_bearing_securities" not in overrides:
        proxies.append(
            "cash_and_interest_bearing_securities = cash + short-term investments "
            "(treats all of it as interest-bearing)"
        )
    interest_income = value("interest_income")
    if interest_income is not None and "non_permissible_income" not in overrides:
        proxies.append(
            "non_permissible_income = interest income (other impermissible income "
            "is not reported separately)"
        )
    data = ShariahInputs(
        market_cap=market_cap,
        total_assets=value("total_assets"),
        interest_bearing_debt=debt,
        cash_and_interest_bearing_securities=cash,
        non_permissible_income=abs(interest_income) if interest_income is not None else None,
        total_revenue=value("revenue"),
        dividend_per_share=dividend_per_share,
        proxies=proxies,
    )
    return data.model_copy(update=overrides)
