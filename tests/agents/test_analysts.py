import asyncio
import json
from datetime import date

import pytest

from mizan.agents.analysts import (
    ForecastAnalyst,
    FundamentalAnalyst,
    NewsAnalyst,
    ShariahScreener,
    TechnicalAnalyst,
)
from mizan.agents.base import check_claims, cited_ids, fact_table, load_prompt
from mizan.agents.data_collector import collect
from mizan.agents.schemas import Claim
from mizan.llm.fake import FakeProvider
from mizan.mcp_server import build_server
from mizan.mcp_server.client import MizanToolClient
from mizan.nlp.sentiment import SentimentScore
from tests.mcp.test_tools import toolkit  # noqa: F401

AS_OF = date.today()


@pytest.fixture
def bundle(toolkit):  # noqa: F811
    server = build_server(toolkit)

    async def run():
        async with MizanToolClient(server) as client:
            return await collect(
                client, "2222.SR", date(2024, 12, 15), {"forecast_kronos": {"samples": 16}}
            )

    b = asyncio.run(run())
    news = toolkit.get_news("2222.SR", AS_OF)
    b.news = news
    b.facts = b.facts.merge(type(b.facts)(facts=news.facts, sources=news.sources))
    return b


def analyst_reply(fact_id):
    return {
        "stance": "positive",
        "confidence": 60,
        "summary": f"Solid profile [F:{fact_id}].",
        "key_points": [
            {"text": f"Key metric stands out [F:{fact_id}].", "fact_ids": []},
            {"text": "Margins are 99% and rising.", "fact_ids": []},
            {"text": "Bogus [F:made.up].", "fact_ids": ["also.fake"]},
        ],
        "risks": [],
    }


def test_collector_gathers_all_tools_and_facts(bundle):
    assert not bundle.errors
    ids = {f.id for f in bundle.facts.facts}
    assert {
        "price.close",
        "fund.roe",
        "val.wacc",
        "ind.rsi_14",
        "shariah.overall",
        "fc.p50_price",
    } <= ids


def test_collector_records_failed_tool(toolkit):  # noqa: F811
    async def run():
        async with MizanToolClient(build_server(toolkit)) as client:
            return await collect(
                client, "2222.SR", date(2024, 12, 15), {"forecast_kronos": {"samples": 2}}
            )

    b = asyncio.run(run())
    assert "forecast_kronos" in b.errors
    assert b.forecast is None
    assert b.valuation is not None


@pytest.mark.parametrize(
    ("cls", "fact_id", "expected_prefix"),
    [
        (FundamentalAnalyst, "fund.roe", "fund."),
        (TechnicalAnalyst, "ind.rsi_14", "ind."),
        (ForecastAnalyst, "fc.prob_up", "fc."),
    ],
)
def test_fact_analysts_cite_and_get_checked(bundle, cls, fact_id, expected_prefix):
    llm = FakeProvider(replies={"AnalystDraft": analyst_reply(fact_id)})
    report = cls(llm).run(bundle)
    assert report.agent == cls.name
    assert report.key_points[0].fact_ids == [fact_id]
    assert report.key_points[2].fact_ids == []
    assert any("made.up" in w for w in report.warnings)
    assert any("Number without a fact citation" in w for w in report.warnings)
    prompt = llm.calls[0][0][1].content
    assert expected_prefix in prompt
    assert "Analysis date: 2024-12-15" in prompt


class FakeSentiment:
    def score(self, texts, lang):
        return [
            SentimentScore(
                label="positive", score=0.8, positive=0.9, negative=0.1, neutral=0.0, model="fake"
            )
            for _ in texts
        ]


def test_news_analyst_scores_in_code_and_keeps_gists(bundle):
    item = bundle.news.items[0]
    reply = {
        "stance": "positive",
        "confidence": 55,
        "summary": "Tone is upbeat [F:news.sentiment_mean].",
        "key_points": [
            {
                "text": "Coverage is positive [F:news.positive_count].",
                "source_ids": [item.source_id],
            }
        ],
        "items": [
            {
                "source_id": item.source_id,
                "gist": "Company shared an update",
                "event_type": "other",
            },
            {"source_id": "news.nope", "gist": "x", "event_type": "other"},
            {"source_id": item.source_id, "gist": item.title, "event_type": "other"},
        ],
    }
    report = NewsAnalyst(FakeProvider(replies={"NewsDraft": reply}), FakeSentiment()).run(bundle)
    assert report.items[0].sentiment == "positive"
    assert report.items[0].url == item.url
    assert len(report.items) == 2
    assert any("unknown headlines" in w for w in report.warnings)
    assert any("verbatim" in w for w in report.warnings)
    ids = {f.id for f in bundle.facts.facts}
    assert {"news.sentiment_mean", "news.positive_count"} <= ids
    assert report.key_points[0].fact_ids == ["news.positive_count"]


def test_news_analyst_without_headlines(bundle):
    bundle.news = None
    llm = FakeProvider()
    report = NewsAnalyst(llm, FakeSentiment()).run(bundle)
    assert report.confidence == 0
    assert llm.calls == []


def test_shariah_status_comes_from_code(bundle):
    reply = {
        "summary": "Screen explained [F:shariah.overall].",
        "key_points": [{"text": "Debt ratio checked [F:shariah.interest_bearing_debt_ratio]."}],
    }
    report = ShariahScreener(FakeProvider(replies={"ShariahDraft": reply})).run(bundle)
    assert report.status == bundle.shariah.screen.overall
    assert "not a fatwa" in report.disclaimer
    assert report.proxies


def test_prompts_include_shared_rules():
    for name in ("fundamental", "technical", "forecast", "news", "shariah"):
        text = load_prompt(name)
        assert "Never compute" in text
        assert "{{rules}}" not in text


def test_citation_helpers(bundle):
    f, s = cited_ids("A [F:val.wacc] and [S:news.ab12] and [F:ind.rsi_14]")
    assert f == {"val.wacc", "ind.rsi_14"}
    assert s == {"news.ab12"}
    table = fact_table(bundle.facts.facts[:3])
    assert table.splitlines()[0].startswith("id |")
    warnings = []
    claims = [Claim(text="No numbers here.")]
    check_claims(claims, set(), set(), warnings)
    assert warnings == []
    assert json.dumps([c.model_dump() for c in claims])
