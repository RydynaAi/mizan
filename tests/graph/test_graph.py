import json
import re
from datetime import date

import pytest

from mizan.config import MizanConfig
from mizan.data.cache import DataCache
from mizan.data.service import MarketData
from mizan.graph import MizanGraph, ProgressEvent, ResearchResult
from mizan.graph.nodes import ANALYSTS
from mizan.llm.fake import FakeProvider
from mizan.mcp_server import MizanToolkit
from mizan.nlp.sentiment import SentimentScore
from tests.data.test_service import CountingProvider, StaticNews

AS_OF = date(2024, 12, 15)
ROW = re.compile(r"^([a-z_]+\.[\w.]+) \| [^|]+ \| ([^|]+) \| (\w+/?\w*) \|", re.M)


def fact_values(messages):
    text = messages[-1].content
    return {m.group(1): m.group(2).strip() for m in ROW.finditer(text)}


def pct(raw):
    inner = re.search(r"\(([-\d.]+)%\)", raw)
    return inner.group(1) + "%" if inner else raw


class ScriptedLLM:
    """Schema-aware fake: cites real fact ids, and can write a bad first report draft."""

    def __init__(self, bad_drafts=1, fail_director_once=False):
        self.bad_drafts = bad_drafts
        self.fail_director_once = fail_director_once
        self.counts = {}

    def __call__(self, messages, schema):
        title = (schema or {}).get("title", "text")
        self.counts[title] = self.counts.get(title, 0) + 1
        values = fact_values(messages)
        claim = {"text": "Return on equity matters [F:fund.roe].", "fact_ids": ["fund.roe"]}
        if title == "AnalystDraft":
            return {
                "stance": "positive",
                "confidence": 60,
                "summary": "Fine [F:fund.roe].",
                "key_points": [claim],
                "risks": [],
            }
        if title == "NewsDraft":
            return {
                "stance": "neutral",
                "confidence": 30,
                "summary": "Quiet news.",
                "key_points": [{"text": "Little coverage."}],
                "items": [],
            }
        if title == "ShariahDraft":
            return {
                "summary": "Screen explained [F:shariah.overall].",
                "key_points": [{"text": "Status computed in code [F:shariah.overall]."}],
            }
        if title == "DebateDraft":
            return {"thesis": "Case [F:price.close].", "arguments": [claim, claim], "rebuttals": []}
        if title == "RiskDraft":
            return {
                "summary": "Moderate risk.",
                "scenarios": [{"text": "Oil prices fall."}],
                "risk_level": "moderate",
            }
        if title == "DecisionDraft":
            if self.fail_director_once:
                self.fail_director_once = False
                raise RuntimeError("simulated crash")
            return {
                "rating": "Positive",
                "confidence": 64,
                "rationale": "Balanced [F:fund.roe].",
                "key_reasons": [claim, claim],
            }
        if title == "ReportDraft" and "Arabic financial editor" in messages[0].content:
            self.counts["translate"] = self.counts.get("translate", 0) + 1
            english = json.loads(
                messages[-1]
                .content.split("English report:\n", 1)[1]
                .split("\n\nYour previous", 1)[0]
            )
            english["title"] = "تقرير " + english["title"]
            english["executive_summary"] = english["executive_summary"].replace(
                "ROE stands at", "العائد على حقوق الملكية"
            )
            return english
        if title == "ReportDraft":
            self.counts["writer"] = self.counts.get("writer", 0) + 1
            roe = pct(values.get("fund.roe", "0"))
            bad = self.counts["writer"] <= self.bad_drafts
            figure = "99.9%" if bad else roe
            return {
                "title": "Test Co (2222.SR): Positive",
                "executive_summary": f"Rating Positive. ROE stands at {figure} [F:fund.roe].",
                "sections": [
                    {"heading": "Investment view", "paragraphs": ["Evidence leans positive."]},
                    {"heading": "Fundamentals", "paragraphs": [f"ROE is {roe} [F:fund.roe]."]},
                    {"heading": "Risks", "paragraphs": ["Volatility could rise."]},
                ],
            }
        return "ok"


class FakeSentiment:
    def score(self, texts, lang):
        return [
            SentimentScore(
                label="neutral", score=0.0, positive=0.3, negative=0.3, neutral=0.4, model="fake"
            )
            for _ in texts
        ]


@pytest.fixture
def toolkit(tmp_path):
    provider = CountingProvider()
    cache = DataCache(tmp_path / "c.duckdb")
    md = MarketData(MizanConfig(), cache, provider, provider, [StaticNews()])
    yield MizanToolkit(md, MizanConfig())
    cache.close()


def make_graph(toolkit, script, **config_overrides):
    config = MizanConfig(**config_overrides)
    llm = FakeProvider(responder=script)
    return MizanGraph(
        config,
        llm=llm,
        toolkit=toolkit,
        sentiment=FakeSentiment(),
        checkpoint_path=config.debate.checkpoint_path,
    )


def test_full_run_with_debate_rounds_and_verifier_retry(toolkit):
    script = ScriptedLLM(bad_drafts=1)
    graph = make_graph(toolkit, script)
    events = list(graph.stream("2222.SR", AS_OF, rounds=2))
    result = events[-1]
    assert isinstance(result, ResearchResult)
    nodes = [e.node for e in events if isinstance(e, ProgressEvent)]
    assert nodes[:6] == ["collect", *ANALYSTS]
    assert nodes.count("bull") == 2
    assert nodes.count("bear") == 2
    assert nodes.count("report_writer") == 2
    assert nodes[-2:] == ["finalize", "translate"]
    assert result.report_ar is not None
    assert result.report_ar.title.startswith("تقرير")
    assert result.verification_ar.passed
    assert result.prices is not None
    assert result.forecast is not None
    assert [t.side for t in result.debate] == ["bull", "bear", "bull", "bear"]
    assert result.rating == "Positive"
    assert result.verification.passed
    assert result.verification_attempts == 2
    assert "99.9%" not in result.report.executive_summary
    assert result.shariah.status in {"pass", "fail", "insufficient data"}
    assert result.forecast_model == "historical-bootstrap"
    assert "not investment advice" in result.disclaimer_en


def test_verifier_gives_up_and_removes_unsupported_sentences(toolkit):
    graph = make_graph(toolkit, ScriptedLLM(bad_drafts=99), debate={"verifier_max_retries": 1})
    result = graph.run("2222.SR", AS_OF)
    assert result.verification_attempts == 2
    assert not result.verification.passed
    assert "99.9%" not in result.report.executive_summary
    assert any("removed" in w for w in result.warnings)


def test_parallel_analysts(toolkit):
    graph = make_graph(toolkit, ScriptedLLM(bad_drafts=0), debate={"parallel_analysts": True})
    result = graph.run("2222.SR", AS_OF)
    assert set(result.analysts) == {"fundamental_analyst", "technical_analyst", "forecast_analyst"}
    assert result.verification.passed


def test_resume_after_crash_skips_completed_nodes(toolkit, tmp_path):
    script = ScriptedLLM(bad_drafts=0, fail_director_once=True)
    path = tmp_path / "ckpt.sqlite"
    graph = make_graph(toolkit, script, debate={"checkpoint_path": str(path)})
    tid = "2222.SR:2024-12-15:test"
    with pytest.raises(RuntimeError, match="simulated crash"):
        graph.run("2222.SR", AS_OF, thread_id=tid)
    analyst_calls = script.counts["AnalystDraft"]
    fresh = make_graph(toolkit, script, debate={"checkpoint_path": str(path)})
    result = fresh.resume(tid)
    assert result.rating == "Positive"
    assert script.counts["AnalystDraft"] == analyst_calls


def test_english_only_skips_translation(toolkit):
    script = ScriptedLLM(bad_drafts=0)
    result = make_graph(toolkit, script).run("2222.SR", AS_OF, language="en")
    assert result.report_ar is None
    assert "translate" not in script.counts


def test_resume_unknown_thread_fails(toolkit):
    graph = make_graph(toolkit, ScriptedLLM())
    with pytest.raises(RuntimeError, match="Nothing to resume"):
        graph.resume("nope")


def test_precollected_bundle_skips_the_data_step(toolkit, monkeypatch):
    graph = make_graph(toolkit, ScriptedLLM(bad_drafts=0))
    bundle = graph.collect("2222.SR", AS_OF)

    def no_fetch(*args, **kwargs):
        raise AssertionError("data step ran again")

    monkeypatch.setattr(graph._builder, "fetch", no_fetch)
    events = list(graph.stream("2222.SR", AS_OF, language="en", bundle=bundle))
    assert isinstance(events[-1], ResearchResult)
    assert events[0].node == "collect"
    with pytest.raises(ValueError, match="another ticker"):
        list(graph.stream("1120.SR", AS_OF, bundle=bundle))
