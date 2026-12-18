"""Tool output schemas. Every tool returns data plus the citable facts derived from it."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from mizan.data.models import CompanyProfile
from mizan.facts import Fact, Source
from mizan.finance.analysis import ValuationReport
from mizan.finance.indicators import IndicatorSnapshot
from mizan.finance.ratios import FundamentalRatios
from mizan.finance.shariah import ShariahResult
from mizan.forecasting.base import Forecast


class ToolOutput(BaseModel):
    ticker: str
    as_of: date
    facts: list[Fact] = Field(default_factory=list)
    sources: list[Source] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class Bar(BaseModel):
    date: date
    open: float
    high: float
    low: float
    close: float
    volume: float


class PriceHistoryOutput(ToolOutput):
    bars: list[Bar]
    benchmark: str
    benchmark_bars: list[Bar] = Field(default_factory=list)


class StatementLine(BaseModel):
    item: str
    values: dict[str, float]


class FundamentalsOutput(ToolOutput):
    profile: CompanyProfile
    ratios: FundamentalRatios
    latest_period: date | None
    annual_summary: list[StatementLine] = Field(default_factory=list)


class Headline(BaseModel):
    id: str
    source_id: str
    title: str | None
    url: str
    publisher: str | None
    published_at: str
    lang: str


class NewsOutput(ToolOutput):
    display: str
    items: list[Headline]


class IndicatorsOutput(ToolOutput):
    indicators: IndicatorSnapshot


class ValuationOutput(ToolOutput):
    valuation: ValuationReport


class ShariahOutput(ToolOutput):
    screen: ShariahResult


class ForecastOutput(ToolOutput):
    forecast: Forecast
