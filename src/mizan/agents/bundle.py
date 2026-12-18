"""Everything the Data Collector gathered for one ticker and date."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from mizan.facts import FactSet
from mizan.mcp_server import schemas as s


class ResearchBundle(BaseModel):
    ticker: str
    as_of: date
    prices: s.PriceHistoryOutput | None = None
    fundamentals: s.FundamentalsOutput | None = None
    news: s.NewsOutput | None = None
    indicators: s.IndicatorsOutput | None = None
    valuation: s.ValuationOutput | None = None
    shariah: s.ShariahOutput | None = None
    forecast: s.ForecastOutput | None = None
    facts: FactSet = Field(default_factory=FactSet)
    errors: dict[str, str] = Field(default_factory=dict)

    def notes(self, part: str) -> list[str]:
        output = getattr(self, part)
        return list(output.notes) if output is not None else []
