"""Typed records shared by providers, the cache and the finance module."""

from __future__ import annotations

import hashlib
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

PRICE_COLUMNS = ["open", "high", "low", "close", "volume", "dividends", "splits"]
STATEMENT_COLUMNS = ["statement", "freq", "period_end", "item", "value"]

StatementKind = Literal["income", "balance", "cashflow"]
Frequency = Literal["annual", "quarterly"]


class CompanyProfile(BaseModel):
    """Static descriptive data. Never used for numbers that change over time."""

    ticker: str
    name: str | None = None
    name_ar: str | None = None
    sector: str | None = None
    industry: str | None = None
    currency: str = "SAR"
    source: str = "unknown"


class NewsItem(BaseModel):
    """A headline with its link. Article bodies are never stored."""

    ticker: str
    title: str
    url: str
    publisher: str | None = None
    published_at: datetime
    lang: Literal["ar", "en", "unknown"] = "unknown"
    feed: str = "unknown"
    id: str = Field(default="")

    def model_post_init(self, __context: object) -> None:
        if not self.id:
            digest = hashlib.sha1(f"{self.url}|{self.title}".encode()).hexdigest()
            self.id = digest[:16]


class FetchWindow(BaseModel):
    start: date
    end: date
