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


Rating = Literal["Strong Positive", "Positive", "Neutral", "Negative", "Strong Negative"]
RATING_SCORE: dict[str, int] = {
    "Strong Positive": 2,
    "Positive": 1,
    "Neutral": 0,
    "Negative": -1,
    "Strong Negative": -2,
}


class DebateDraft(BaseModel):
    thesis: str = Field(description="The case in two or three sentences, citing facts")
    arguments: list[Claim] = Field(min_length=2, max_length=5)
    rebuttals: list[Claim] = Field(
        default_factory=list,
        max_length=3,
        description="Direct answers to the other side's last turn",
    )


class DebateTurn(DebateDraft):
    side: Literal["bull", "bear"]
    round: int
    warnings: list[str] = Field(default_factory=list)


class RiskDraft(BaseModel):
    summary: str
    scenarios: list[Claim] = Field(
        min_length=1, max_length=4, description="Plausible downside scenarios"
    )
    challenges_to_bull: list[Claim] = Field(default_factory=list, max_length=3)
    challenges_to_bear: list[Claim] = Field(default_factory=list, max_length=3)
    risk_level: Literal["low", "moderate", "elevated", "high"]


class RiskReport(RiskDraft):
    agent: str = "risk_manager"
    warnings: list[str] = Field(default_factory=list)


class DecisionDraft(BaseModel):
    rating: Rating
    confidence: int = Field(ge=0, le=100)
    rationale: str = Field(description="Why this rating, citing facts")
    deciding_factor: str = Field(
        default="",
        description=(
            "One sentence: what decides the rating and why it outweighs the strongest argument "
            "the other way, e.g. 'High net debt [F:...] outweighs the DCF upside [F:...]'"
        ),
    )
    key_reasons: list[Claim] = Field(min_length=2, max_length=5)
    what_would_change_view: list[Claim] = Field(default_factory=list, max_length=3)


class Decision(DecisionDraft):
    agent: str = "research_director"
    warnings: list[str] = Field(default_factory=list)


class ReportSection(BaseModel):
    heading: str
    paragraphs: list[str] = Field(
        min_length=1, max_length=4, description="Prose with inline [F:...] and [S:...] citations"
    )


class ReportDraft(BaseModel):
    title: str
    executive_summary: str
    bull_case: str = Field(
        default="", description="The strongest argument for the stock in one sentence, cited"
    )
    bear_case: str = Field(
        default="", description="The strongest argument against the stock in one sentence, cited"
    )
    sections: list[ReportSection] = Field(min_length=3, max_length=9)


class VerificationIssue(BaseModel):
    location: str
    sentence: str
    problem: str


class VerificationResult(BaseModel):
    passed: bool
    checked_sentences: int
    checked_numbers: int
    issues: list[VerificationIssue] = Field(default_factory=list)
