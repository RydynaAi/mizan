"""Graph nodes and routing. Each node reads JSON state, runs one agent and writes JSON back."""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

from langgraph.graph import END, START, StateGraph

from mizan.agents.analysts import (
    ForecastAnalyst,
    FundamentalAnalyst,
    NewsAnalyst,
    ShariahScreener,
    TechnicalAnalyst,
)
from mizan.agents.bundle import ResearchBundle
from mizan.agents.data_collector import collect
from mizan.agents.research import ReportWriter, ResearchDirector, Researcher, RiskManager
from mizan.agents.schemas import (
    AnalystReport,
    DebateTurn,
    Decision,
    NewsReport,
    ReportDraft,
    RiskReport,
    ShariahReport,
    VerificationResult,
)
from mizan.agents.translator import Translator
from mizan.agents.verifier import remove_unsupported, sentences, state_verdict, verify
from mizan.facts import Fact, FactSet
from mizan.graph.state import MizanState
from mizan.llm.base import LLMProvider
from mizan.mcp_server import MizanToolkit, build_server
from mizan.mcp_server.client import MizanToolClient
from mizan.nlp.sentiment import SentimentModel

ANALYSTS = (
    "fundamental_analyst",
    "technical_analyst",
    "forecast_analyst",
    "news_analyst",
    "shariah_screener",
)
LABELS = {
    "collect": "Data Collector gathered prices, statements, news and computed metrics",
    "fundamental_analyst": "Fundamental Analyst finished",
    "technical_analyst": "Technical Analyst finished",
    "forecast_analyst": "Forecast Analyst finished",
    "news_analyst": "News & Sentiment Analyst finished",
    "shariah_screener": "Shariah Screener finished",
    "bull": "Bull Researcher argued",
    "bear": "Bear Researcher argued",
    "risk_manager": "Risk Manager assessed downside",
    "research_director": "Research Director issued a rating",
    "report_writer": "Report Writer drafted the report",
    "verifier": "Verifier checked every number and citation",
    "finalize": "Report finalized",
    "translate": "Arabic edition written and re-verified",
}


def load_bundle(state: MizanState) -> ResearchBundle:
    bundle = ResearchBundle.model_validate(state["bundle"])
    extra = [Fact.model_validate(f) for f in state.get("extra_facts", [])]
    if extra:
        bundle.facts = bundle.facts.merge(FactSet(facts=extra))
    return bundle


def load_reports(state: MizanState) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, data in (state.get("reports") or {}).items():
        model = {"news_analyst": NewsReport, "shariah_screener": ShariahReport}.get(
            name, AnalystReport
        )
        out[name] = model.model_validate(data)
    return {k: out[k] for k in ANALYSTS if k in out}


def load_turns(state: MizanState) -> list[DebateTurn]:
    return [DebateTurn.model_validate(t) for t in state.get("debate", [])]


def _event(node: str, detail: str | None = None, text: str | None = None) -> list[dict[str, Any]]:
    event = {"node": node, "label": LABELS[node], "status": "done", "detail": detail}
    if text:
        event["text"] = text
    return [event]


def run_async(coro: Any) -> Any:
    """Run a coroutine from sync code, even when the caller is inside an event loop."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


class GraphBuilder:
    """Builds the research graph with its dependencies bound into the nodes."""

    def __init__(
        self,
        llm: LLMProvider,
        toolkit: MizanToolkit,
        sentiment: SentimentModel | None,
        max_retries: int,
        parallel_analysts: bool,
    ) -> None:
        self.llm = llm
        self.toolkit = toolkit
        self.sentiment = sentiment
        self.max_retries = max_retries
        self.parallel = parallel_analysts
        self.server = build_server(toolkit)

    def fetch(self, ticker: str, as_of: date) -> ResearchBundle:
        """Gather every fact through the MCP tools. No LLM involved."""

        async def gather() -> ResearchBundle:
            async with MizanToolClient(self.server) as client:
                return await collect(client, ticker, as_of)

        return run_async(gather())

    def collect(self, state: MizanState) -> dict[str, Any]:
        if state.get("bundle"):  # collected beforehand, e.g. outside a GPU session
            bundle = load_bundle(state)
        else:
            bundle = self.fetch(state["ticker"], date.fromisoformat(state["as_of"]))
        detail = f"{len(bundle.facts.facts)} facts" + (
            f"; failed: {', '.join(bundle.errors)}" if bundle.errors else ""
        )
        return {
            "bundle": bundle.model_dump(mode="json"),
            "round": 1,
            "attempts": 0,
            "progress": _event("collect", detail),
        }

    def _analyst(self, name: str) -> Callable[[MizanState], dict[str, Any]]:
        def node(state: MizanState) -> dict[str, Any]:
            bundle = load_bundle(state)
            update: dict[str, Any] = {}
            if name == "fundamental_analyst":
                report = FundamentalAnalyst(self.llm).run(bundle)
            elif name == "technical_analyst":
                report = TechnicalAnalyst(self.llm).run(bundle)
            elif name == "forecast_analyst":
                report = ForecastAnalyst(self.llm).run(bundle)
            elif name == "news_analyst":
                before = {f.id for f in bundle.facts.facts}
                report = NewsAnalyst(self.llm, self.sentiment).run(bundle)
                release = getattr(self.sentiment, "release", None)
                if callable(release):
                    release()
                update["extra_facts"] = [
                    f.model_dump(mode="json") for f in bundle.facts.facts if f.id not in before
                ]
            else:
                report = ShariahScreener(self.llm).run(bundle)
            stance = getattr(report, "stance", None) or getattr(report, "status", "")
            update["reports"] = {name: report.model_dump(mode="json")}
            update["progress"] = _event(name, str(stance))
            return update

        return node

    def _researcher(self, side: str) -> Callable[[MizanState], dict[str, Any]]:
        def node(state: MizanState) -> dict[str, Any]:
            turn = Researcher(self.llm, side).run(  # type: ignore[arg-type]
                load_bundle(state), load_reports(state), load_turns(state), state["round"]
            )
            update: dict[str, Any] = {
                "debate": [turn.model_dump(mode="json")],
                "progress": _event(side, f"round {state['round']}", turn.thesis),
            }
            if side == "bear":
                update["round"] = state["round"] + 1
            return update

        return node

    def risk(self, state: MizanState) -> dict[str, Any]:
        report = RiskManager(self.llm).run(load_bundle(state), load_turns(state))
        return {
            "risk": report.model_dump(mode="json"),
            "progress": _event("risk_manager", report.risk_level),
        }

    def director(self, state: MizanState) -> dict[str, Any]:
        decision = ResearchDirector(self.llm).run(
            load_bundle(state),
            load_reports(state),
            load_turns(state),
            RiskReport.model_validate(state["risk"]),
        )
        return {
            "decision": decision.model_dump(mode="json"),
            "progress": _event("research_director", f"{decision.rating} ({decision.confidence})"),
        }

    def writer(self, state: MizanState) -> dict[str, Any]:
        previous = ReportDraft.model_validate(state["draft"]) if state.get("draft") else None
        verification = (
            VerificationResult.model_validate(state["verification"])
            if state.get("verification")
            else None
        )
        decision = Decision.model_validate(state["decision"])
        draft = ReportWriter(self.llm).run(
            load_bundle(state),
            load_reports(state),
            load_turns(state),
            RiskReport.model_validate(state["risk"]),
            decision,
            previous,
            verification,
        )
        draft = state_verdict(
            draft,
            decision.rating,
            decision.confidence,
            decision.deciding_factor or next(iter(sentences(decision.rationale)), ""),
        )
        attempt = state.get("attempts", 0) + 1
        return {
            "draft": draft.model_dump(mode="json"),
            "attempts": attempt,
            "progress": _event("report_writer", f"draft {attempt}"),
        }

    def verifier(self, state: MizanState) -> dict[str, Any]:
        bundle = load_bundle(state)
        result = verify(
            ReportDraft.model_validate(state["draft"]),
            bundle.facts.by_id(),
            {s.id for s in bundle.facts.sources},
            rating=Decision.model_validate(state["decision"]).rating,
        )
        detail = (
            "all claims supported"
            if result.passed
            else f"{len(result.issues)} unsupported claim(s)"
        )
        return {
            "verification": result.model_dump(mode="json"),
            "progress": _event("verifier", detail),
        }

    def route_after_verifier(self, state: MizanState) -> str:
        if state["verification"]["passed"]:
            return "finalize"
        return "report_writer" if state["attempts"] <= self.max_retries else "finalize"

    def route_after_bear(self, state: MizanState) -> str:
        return "bull" if state["round"] <= state["rounds"] else "risk_manager"

    def finalize(self, state: MizanState) -> dict[str, Any]:
        draft = ReportDraft.model_validate(state["draft"])
        result = VerificationResult.model_validate(state["verification"])
        if not result.passed:
            draft = remove_unsupported(draft, result)
        return {
            "final_report": draft.model_dump(mode="json"),
            "progress": _event(
                "finalize", None if result.passed else "unsupported sentences removed"
            ),
        }

    def translate(self, state: MizanState) -> dict[str, Any]:
        bundle = load_bundle(state)
        facts, sources = bundle.facts.by_id(), {s.id for s in bundle.facts.sources}
        english = ReportDraft.model_validate(state["final_report"])
        rating = state["decision"]["rating"]
        translator = Translator(self.llm)
        arabic = translator.run(english, rating)
        result = verify(arabic, facts, sources)
        if not result.passed:
            arabic = translator.run(english, rating, result, arabic)
            result = verify(arabic, facts, sources)
            if not result.passed:
                arabic = remove_unsupported(arabic, result, language="ar")
        detail = "verified" if result.passed else f"{len(result.issues)} sentence(s) removed"
        return {
            "final_report_ar": arabic.model_dump(mode="json"),
            "verification_ar": result.model_dump(mode="json"),
            "progress": _event("translate", detail),
        }

    def route_after_finalize(self, state: MizanState) -> str:
        return "translate" if state.get("language", "both") in {"ar", "both"} else END

    def build(self) -> StateGraph:
        g = StateGraph(MizanState)
        g.add_node("collect", self.collect)
        for name in ANALYSTS:
            g.add_node(name, self._analyst(name))
        g.add_node("bull", self._researcher("bull"))
        g.add_node("bear", self._researcher("bear"))
        g.add_node("risk_manager", self.risk)
        g.add_node("research_director", self.director)
        g.add_node("report_writer", self.writer)
        g.add_node("verifier", self.verifier)
        g.add_node("finalize", self.finalize)
        g.add_node("translate", self.translate)

        g.add_edge(START, "collect")
        if self.parallel:
            for name in ANALYSTS:
                g.add_edge("collect", name)
            g.add_edge(list(ANALYSTS), "bull")
        else:
            chain = ["collect", *ANALYSTS, "bull"]
            for a, b in itertools.pairwise(chain):
                g.add_edge(a, b)
        g.add_edge("bull", "bear")
        g.add_conditional_edges("bear", self.route_after_bear, ["bull", "risk_manager"])
        g.add_edge("risk_manager", "research_director")
        g.add_edge("research_director", "report_writer")
        g.add_edge("report_writer", "verifier")
        g.add_conditional_edges(
            "verifier", self.route_after_verifier, ["report_writer", "finalize"]
        )
        g.add_conditional_edges("finalize", self.route_after_finalize, ["translate", END])
        g.add_edge("translate", END)
        return g
