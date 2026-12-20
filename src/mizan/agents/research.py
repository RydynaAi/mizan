"""Debate, risk, decision and report-writing agents."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Literal

from mizan.agents.base import Agent, check_claims, fact_table, select
from mizan.agents.bundle import ResearchBundle
from mizan.agents.schemas import (
    AnalystReport,
    DebateDraft,
    DebateTurn,
    Decision,
    DecisionDraft,
    NewsReport,
    ReportDraft,
    RiskDraft,
    RiskReport,
    ShariahReport,
    VerificationResult,
)

DEBATE_FACTS = ("fund.", "val.", "ind.", "fc.", "news.", "shariah.overall", "price.close")
RISK_FACTS = (
    "ind.realized_vol",
    "ind.max_drawdown",
    "ind.atr_pct",
    "ind.avg_traded_value",
    "ind.amihud",
    "val.beta",
    "val.dcf_range",
    "val.dcf_upside",
    "fc.p10",
    "fc.prob_up",
    "fc.forecast_volatility",
    "fund.debt_to_equity",
    "fund.net_debt_to_ebitda",
    "fund.interest_coverage",
    "price.close",
)


def _known(bundle: ResearchBundle) -> tuple[set[str], set[str]]:
    return {f.id for f in bundle.facts.facts}, {s.id for s in bundle.facts.sources}


def _analyst_digest(reports: dict[str, AnalystReport | NewsReport | ShariahReport]) -> str:
    blocks = []
    for name, r in reports.items():
        stance = getattr(r, "stance", None) or getattr(r, "status", "")
        conf = getattr(r, "confidence", None)
        head = f"## {name} ({stance}{f', confidence {conf}' if conf is not None else ''})"
        points = "\n".join(f"- {c.text}" for c in r.key_points)
        risks = "\n".join(f"- {c.text}" for c in getattr(r, "risks", []))
        blocks.append(f"{head}\n{r.summary}\n{points}" + (f"\nRisks:\n{risks}" if risks else ""))
    return "\n\n".join(blocks)


def _debate_digest(turns: Sequence[DebateTurn]) -> str:
    if not turns:
        return "No debate yet."
    out = []
    for t in turns:
        args = "\n".join(f"- {a.text}" for a in t.arguments)
        reb = "\n".join(f"- {a.text}" for a in t.rebuttals)
        out.append(
            f"### {t.side.upper()} round {t.round}\n{t.thesis}\n{args}"
            + (f"\nRebuttals:\n{reb}" if reb else "")
        )
    return "\n\n".join(out)


class Researcher(Agent):
    """Bull or Bear researcher."""

    def __init__(self, llm, side: Literal["bull", "bear"]) -> None:  # noqa: ANN001
        super().__init__(llm)
        self.side = side
        self.name = f"{side}_researcher"
        self.prompt = side

    def run(
        self, bundle: ResearchBundle, reports: dict, turns: Sequence[DebateTurn], round_no: int
    ) -> DebateTurn:
        content = (
            f"Ticker: {bundle.ticker}\nAnalysis date: {bundle.as_of}\nDebate round: {round_no}\n\n"
            f"Analyst findings:\n{_analyst_digest(reports)}\n\nDebate so far:\n"
            f"{_debate_digest(turns)}\n\nFacts:\n{fact_table(select(bundle.facts, DEBATE_FACTS))}"
        )
        draft = self.ask(content, DebateDraft)
        turn = DebateTurn(side=self.side, round=round_no, **draft.model_dump())
        facts, sources = _known(bundle)
        check_claims([*turn.arguments, *turn.rebuttals], facts, sources, turn.warnings)
        return turn


class RiskManager(Agent):
    name = "risk_manager"
    prompt = "risk"

    def run(self, bundle: ResearchBundle, turns: Sequence[DebateTurn]) -> RiskReport:
        content = (
            f"Ticker: {bundle.ticker}\nAnalysis date: {bundle.as_of}\n\n"
            f"Debate:\n{_debate_digest(turns)}\n\nRisk facts:\n"
            f"{fact_table(select(bundle.facts, RISK_FACTS))}"
        )
        report = RiskReport(**self.ask(content, RiskDraft).model_dump())
        facts, sources = _known(bundle)
        check_claims(
            [*report.scenarios, *report.challenges_to_bull, *report.challenges_to_bear],
            facts,
            sources,
            report.warnings,
        )
        return report


class ResearchDirector(Agent):
    name = "research_director"
    prompt = "director"

    def run(
        self, bundle: ResearchBundle, reports: dict, turns: Sequence[DebateTurn], risk: RiskReport
    ) -> Decision:
        content = (
            f"Ticker: {bundle.ticker}\nAnalysis date: {bundle.as_of}\n\n"
            f"Analyst findings:\n{_analyst_digest(reports)}\n\nDebate:\n{_debate_digest(turns)}\n\n"
            f"Risk assessment ({risk.risk_level}):\n{risk.summary}\n\n"
            f"Facts:\n{fact_table(select(bundle.facts, DEBATE_FACTS))}"
        )
        decision = Decision(**self.ask(content, DecisionDraft).model_dump())
        facts, sources = _known(bundle)
        check_claims(
            [*decision.key_reasons, *decision.what_would_change_view],
            facts,
            sources,
            decision.warnings,
        )
        return decision


class ReportWriter(Agent):
    name = "report_writer"
    prompt = "writer"
    max_tokens = 4096  # full reports are long; the provider default truncates them

    def run(
        self,
        bundle: ResearchBundle,
        reports: dict,
        turns: Sequence[DebateTurn],
        risk: RiskReport,
        decision: Decision,
        previous: ReportDraft | None = None,
        verification: VerificationResult | None = None,
    ) -> ReportDraft:
        news = reports.get("news_analyst")
        gists = [
            {
                "source_id": g.source_id,
                "gist": g.gist,
                "event": g.event_type,
                "sentiment": g.sentiment,
                "published_at": g.published_at[:10],
            }
            for g in getattr(news, "items", [])
        ]
        content = (
            f"Ticker: {bundle.ticker}\nAnalysis date: {bundle.as_of}\n\n"
            f"Decision: {decision.rating}, confidence {decision.confidence}\n{decision.rationale}\n"
            f"Deciding factor: {decision.deciding_factor or decision.rationale}\n"
            + "\n".join(f"- {c.text}" for c in decision.key_reasons)
            + f"\n\nAnalyst findings:\n{_analyst_digest(reports)}\n\nDebate:\n"
            f"{_debate_digest(turns)}\n\nRisk ({risk.risk_level}): {risk.summary}\n\n"
            f"News gists:\n{json.dumps(gists, ensure_ascii=False)}\n\n"
            f"Facts:\n{fact_table(bundle.facts.facts)}"
        )
        if previous is not None and verification is not None:
            issues = "\n".join(
                f"- [{i.location}] {i.problem}: {i.sentence}" for i in verification.issues
            )
            content += (
                f"\n\nYour previous draft:\n{previous.model_dump_json()}\n\n"
                f"The Verifier found these issues. Fix them and keep everything else:\n"
                f"{issues}"
            )
        return self.ask(content, ReportDraft)
