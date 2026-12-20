"""Versioned JSON contract between the research pipeline and the website."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel, Field

from mizan import DISCLAIMER_AR, DISCLAIMER_EN
from mizan.agents.schemas import (
    AnalystReport,
    DebateTurn,
    Decision,
    NewsGist,
    Rating,
    ReportSection,
    RiskReport,
    ShariahReport,
    VerificationResult,
)
from mizan.agents.translator import HEADINGS_AR, RATING_AR
from mizan.facts import Fact, Source
from mizan.finance.indicators import sma
from mizan.graph.result import ResearchResult

SCHEMA_VERSION = "1.2"  # 1.2: decision.deciding_factor (optional)
Lang = Literal["en", "ar"]


class LocalizedReport(BaseModel):
    title: str
    executive_summary: str
    bull_case: str = ""
    bear_case: str = ""
    sections: list[ReportSection]
    verified: bool


class PriceChart(BaseModel):
    dates: list[str]
    close: list[float]
    sma50: list[float | None]
    sma200: list[float | None]
    volume: list[float]


class ForecastBand(BaseModel):
    model: str
    dates: list[str]
    p10: list[float]
    p50: list[float]
    p90: list[float]
    prob_up: float


class PublishedReport(BaseModel):
    """Everything the website needs to show one report. Bump SCHEMA_VERSION on breaking changes."""

    schema_version: str = SCHEMA_VERSION
    ticker: str
    as_of: date
    company: str | None
    sector: str | None
    rating: Rating
    rating_ar: str
    confidence: int
    risk_level: str
    generated_at: datetime
    llm: str
    forecast_model: str | None
    languages: dict[Lang, LocalizedReport]
    headings_ar: dict[str, str] = Field(default_factory=lambda: dict(HEADINGS_AR))
    decision: Decision
    analysts: dict[str, AnalystReport]
    news: list[NewsGist] = Field(default_factory=list)
    news_summary: str | None = None
    shariah: ShariahReport | None
    debate: list[DebateTurn]
    risk: RiskReport
    verification: dict[Lang, VerificationResult]
    chart: PriceChart | None = None
    forecast: ForecastBand | None = None
    facts: list[Fact]
    sources: list[Source]
    warnings: list[str] = Field(default_factory=list)
    errors: dict[str, str] = Field(default_factory=dict)
    disclaimer_en: str = DISCLAIMER_EN
    disclaimer_ar: str = DISCLAIMER_AR

    def save(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.model_dump_json(indent=2), encoding="utf-8")
        return out


def _chart(result: ResearchResult, bars: int = 250) -> PriceChart | None:
    if result.prices is None or not result.prices.bars:
        return None
    df = pd.DataFrame([b.model_dump() for b in result.prices.bars])
    close = df["close"].astype(float)
    s50, s200 = sma(close, 50), sma(close, 200)
    tail = slice(-bars, None)

    def clean(series: pd.Series) -> list[float | None]:
        return [None if pd.isna(v) else round(float(v), 4) for v in series.iloc[tail]]

    return PriceChart(
        dates=[d.isoformat() for d in df["date"].iloc[tail]],
        close=[round(float(v), 4) for v in close.iloc[tail]],
        sma50=clean(s50),
        sma200=clean(s200),
        volume=[float(v) for v in df["volume"].iloc[tail]],
    )


def _band(result: ResearchResult) -> ForecastBand | None:
    fc = result.forecast
    if fc is None or result.prices is None or not result.prices.bars:
        return None
    from mizan.forecasting.calendar import next_trading_days  # noqa: PLC0415

    last = pd.Timestamp(result.prices.bars[-1].date)
    days = [d.date().isoformat() for d in next_trading_days(last, fc.horizon)]
    return ForecastBand(
        model=fc.model, dates=days, p10=fc.p10, p50=fc.p50, p90=fc.p90, prob_up=fc.prob_up
    )


def build_published(result: ResearchResult, news_display: str = "gist") -> PublishedReport:
    """Convert a research result into the public contract.

    With the default `gist` display, publisher headlines are removed from sources so that
    only Mizan's own wording, the publisher name, the date and the link are published.
    """
    sources = list(result.facts.sources)
    if news_display != "headline":
        sources = [s.model_copy(update={"title": None}) if s.kind == "news" else s for s in sources]
    if news_display == "link_only":
        news_items = [
            g.model_copy(update={"gist": ""}) for g in (result.news.items if result.news else [])
        ]
    else:
        news_items = list(result.news.items) if result.news else []
    languages: dict[Lang, LocalizedReport] = {
        "en": LocalizedReport(**result.report.model_dump(), verified=result.verification.passed)
    }
    verification: dict[Lang, VerificationResult] = {"en": result.verification}
    if result.report_ar is not None and result.verification_ar is not None:
        languages["ar"] = LocalizedReport(
            **result.report_ar.model_dump(), verified=result.verification_ar.passed
        )
        verification["ar"] = result.verification_ar
    return PublishedReport(
        ticker=result.ticker,
        as_of=result.as_of,
        company=result.company,
        sector=result.sector,
        rating=result.rating,
        rating_ar=RATING_AR[result.rating],
        confidence=result.confidence,
        risk_level=result.risk.risk_level,
        generated_at=result.generated_at,
        llm=result.llm,
        forecast_model=result.forecast_model,
        languages=languages,
        decision=result.decision,
        analysts=result.analysts,
        news=news_items,
        news_summary=result.news.summary if result.news else None,
        shariah=result.shariah,
        debate=result.debate,
        risk=result.risk,
        verification=verification,
        chart=_chart(result),
        forecast=_band(result),
        facts=list(result.facts.facts),
        sources=sources,
        warnings=result.warnings,
        errors=result.errors,
    )


def json_schema() -> str:
    """JSON Schema of the contract, for the website and other consumers."""
    return json.dumps(PublishedReport.model_json_schema(), indent=2)
