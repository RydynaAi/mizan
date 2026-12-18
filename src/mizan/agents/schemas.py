"""Typed agent outputs. Drafts are what the LLM returns; reports add fields set by code."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Stance = Literal["positive", "neutral", "negative"]
EventType = Literal[
    "earnings",
    "dividend",
    "guidance",
    "contract",
    "m_and_a",
    "capital_change",
    "management",
    "regulatory",
    "macro",
    "rating",
    "other",
]


class Claim(BaseModel):
    text: str = Field(description="One sentence. Cite facts inline as [F:fact.id].")
    fact_ids: list[str] = Field(default_factory=list, description="Fact ids this claim relies on")
    source_ids: list[str] = Field(default_factory=list, description="Source ids, e.g. news.abc")


class AnalystDraft(BaseModel):
    stance: Stance
    confidence: int = Field(ge=0, le=100)
    summary: str = Field(description="Two to four sentences, citing facts inline")
    key_points: list[Claim] = Field(min_length=1, max_length=6)
    risks: list[Claim] = Field(default_factory=list, max_length=4)


class AnalystReport(AnalystDraft):
    agent: str
    warnings: list[str] = Field(default_factory=list)


class NewsGistDraft(BaseModel):
    source_id: str
    gist: str = Field(description="Short gist in your own words. Never copy the headline.")
    event_type: EventType


class NewsDraft(AnalystDraft):
    items: list[NewsGistDraft] = Field(default_factory=list)


class NewsGist(NewsGistDraft):
    sentiment: Literal["positive", "negative", "neutral"]
    sentiment_score: float
    url: str
    publisher: str | None
    published_at: str


class NewsReport(AnalystReport):
    items: list[NewsGist] = Field(default_factory=list)


class ShariahDraft(BaseModel):
    summary: str = Field(description="Plain explanation of the computed screen, citing facts")
    key_points: list[Claim] = Field(min_length=1, max_length=5)


class ShariahReport(ShariahDraft):
    agent: str = "shariah_screener"
    status: Literal["pass", "fail", "insufficient data"]
    proxies: list[str] = Field(default_factory=list)
    disclaimer: str
    warnings: list[str] = Field(default_factory=list)
