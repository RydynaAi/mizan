"""Final output of a research run and progress events for live interfaces."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field

from mizan import DISCLAIMER_AR, DISCLAIMER_EN
from mizan.agents.schemas import (
    AnalystReport,
    DebateTurn,
    Decision,
    NewsReport,
    Rating,
    ReportDraft,
    RiskReport,
    ShariahReport,
    VerificationResult,
)
from mizan.facts import FactSet
from mizan.forecasting.base import Forecast
from mizan.mcp_server.schemas import PriceHistoryOutput


class ProgressEvent(BaseModel):
    node: str
    label: str
    status: str = "done"
    detail: str | None = None
    text: str | None = Field(None, description="Short excerpt, e.g. a debate thesis")


class ResearchResult(BaseModel):
    ticker: str
    as_of: date
    company: str | None = None
    sector: str | None = None
    rating: Rating
    confidence: int
    decision: Decision
    analysts: dict[str, AnalystReport]
    news: NewsReport | None = None
    shariah: ShariahReport | None = None
    debate: list[DebateTurn]
    risk: RiskReport
    report: ReportDraft
    report_ar: ReportDraft | None = None
    verification: VerificationResult
    verification_ar: VerificationResult | None = None
    prices: PriceHistoryOutput | None = None
    forecast: Forecast | None = None
    verification_attempts: int
    facts: FactSet
    warnings: list[str] = Field(default_factory=list)
    errors: dict[str, str] = Field(default_factory=dict)
    llm: str
    forecast_model: str | None = None
    generated_at: datetime
    disclaimer_en: str = DISCLAIMER_EN
    disclaimer_ar: str = DISCLAIMER_AR
