"""The five analysts. Numbers come from the bundle's facts; the LLM only interprets them."""

from __future__ import annotations

import json
from statistics import mean

from mizan.agents.base import Agent, check_claims, fact_table, select
from mizan.agents.bundle import ResearchBundle
from mizan.agents.schemas import (
    AnalystDraft,
    AnalystReport,
    NewsDraft,
    NewsGist,
    NewsReport,
    ShariahDraft,
    ShariahReport,
)
from mizan.facts import FactSet
from mizan.nlp.sentiment import SentimentModel


def _header(bundle: ResearchBundle) -> str:
    name = None
    sector = None
    if bundle.fundamentals is not None:
        name = bundle.fundamentals.profile.name
        sector = bundle.fundamentals.profile.sector
    return (
        f"Ticker: {bundle.ticker}\nCompany: {name or 'unknown'}\nSector: {sector or 'unknown'}\n"
        f"Analysis date: {bundle.as_of.isoformat()}\n"
    )


def _known(bundle: ResearchBundle) -> tuple[set[str], set[str]]:
    return {f.id for f in bundle.facts.facts}, {s.id for s in bundle.facts.sources}


class _FactAnalyst(Agent):
    prefixes: tuple[str, ...] = ()
    parts: tuple[str, ...] = ()

    def context(self, bundle: ResearchBundle) -> str:
        notes = [n for p in self.parts for n in bundle.notes(p)]
        missing = [p for p in self.parts if getattr(bundle, p) is None]
        text = _header(bundle) + "\nFacts:\n" + fact_table(select(bundle.facts, self.prefixes))
        if notes:
            text += "\n\nNotes from the calculations:\n- " + "\n- ".join(notes)
        if missing:
            text += f"\n\nUnavailable data: {', '.join(missing)}"
        return text

    def run(self, bundle: ResearchBundle) -> AnalystReport:
        draft = self.ask(self.context(bundle), AnalystDraft)
        report = AnalystReport(agent=self.name, **draft.model_dump())
        facts, sources = _known(bundle)
        check_claims([*report.key_points, *report.risks], facts, sources, report.warnings)
        return report


class FundamentalAnalyst(_FactAnalyst):
    name = "fundamental_analyst"
    prompt = "fundamental"
    prefixes = ("fund.", "stmt.", "val.", "price.close")
    parts = ("fundamentals", "valuation")


class TechnicalAnalyst(_FactAnalyst):
    name = "technical_analyst"
    prompt = "technical"
    prefixes = ("ind.", "price.")
    parts = ("indicators", "prices")


class ForecastAnalyst(_FactAnalyst):
    name = "forecast_analyst"
    prompt = "forecast"
    prefixes = ("fc.", "price.close", "ind.realized_vol")
    parts = ("forecast",)


class NewsAnalyst(Agent):
    """Scores headlines with a sentiment model in code, then asks the LLM for gists and events."""

    name = "news_analyst"
    prompt = "news"

    def __init__(self, llm, sentiment: SentimentModel | None) -> None:  # noqa: ANN001
        super().__init__(llm)
        self.sentiment = sentiment

    def score(self, bundle: ResearchBundle) -> dict[str, tuple[str, float]]:
        """Sentiment per source id, adding aggregate facts to the bundle."""
        items = bundle.news.items if bundle.news is not None else []
        scores: dict[str, tuple[str, float]] = {}
        if self.sentiment is not None:
            for lang in ("ar", "en"):
                batch = [i for i in items if (i.lang if i.lang in {"ar", "en"} else "en") == lang]
                results = self.sentiment.score([i.title or "" for i in batch], lang)
                for item, result in zip(batch, results, strict=True):
                    scores[item.source_id] = (result.label, result.score)
        extra = FactSet()
        if scores:
            values = [v for _, v in scores.values()]
            labels = [lab for lab, _ in scores.values()]
            as_of = bundle.as_of
            extra.add(
                "news.sentiment_mean",
                "Average headline sentiment (-1 to 1)",
                mean(values),
                "score",
                as_of,
                "mizan:nlp.sentiment",
            )
            for lab in ("positive", "negative", "neutral"):
                extra.add(
                    f"news.{lab}_count",
                    f"{lab.capitalize()} headlines",
                    float(labels.count(lab)),
                    "count",
                    as_of,
                    "mizan:nlp.sentiment",
                )
        bundle.facts = bundle.facts.merge(extra)
        return scores

    def run(self, bundle: ResearchBundle) -> NewsReport:
        scores = self.score(bundle)
        items = bundle.news.items if bundle.news is not None else []
        if not items:
            return NewsReport(
                agent=self.name,
                stance="neutral",
                confidence=0,
                summary="No headlines were found up to the analysis date.",
                key_points=[{"text": "No news coverage was available for this period."}],
            )
        listing = [
            {
                "source_id": i.source_id,
                "headline": i.title,
                "publisher": i.publisher,
                "published_at": i.published_at,
                "sentiment": scores.get(i.source_id, ("n/a", 0))[0],
            }
            for i in items
        ]
        content = (
            _header(bundle)
            + "\nSentiment facts:\n"
            + fact_table(select(bundle.facts, ("news.",)))
            + "\n\nHeadlines:\n"
            + json.dumps(listing, ensure_ascii=False, indent=1)
        )
        draft = self.ask(content, NewsDraft)
        by_id = {i.source_id: i for i in items}
        gists = []
        for g in draft.items:
            src = by_id.get(g.source_id)
            if src is None:
                continue
            label, value = scores.get(g.source_id, ("neutral", 0.0))
            gists.append(
                NewsGist(
                    **g.model_dump(),
                    sentiment=label,
                    sentiment_score=value,
                    url=src.url,
                    publisher=src.publisher,
                    published_at=src.published_at,
                )
            )
        report = NewsReport(agent=self.name, items=gists, **draft.model_dump(exclude={"items"}))
        dropped = len(draft.items) - len(gists)
        if dropped:
            report.warnings.append(
                f"{dropped} gist(s) referred to unknown headlines and were dropped"
            )
        for g in gists:
            title = (by_id[g.source_id].title or "").strip().lower()
            if title and g.gist.strip().lower() == title:
                report.warnings.append(f"Gist copied the headline verbatim: {g.source_id}")
        facts, sources = _known(bundle)
        check_claims([*report.key_points, *report.risks], facts, sources, report.warnings)
        return report


class ShariahScreener(Agent):
    """Explains the computed screen. The status always comes from code."""

    name = "shariah_screener"
    prompt = "shariah"

    def run(self, bundle: ResearchBundle) -> ShariahReport:
        if bundle.shariah is None:
            return ShariahReport(
                status="insufficient data",
                summary="The Shariah screen could not be computed for this date.",
                key_points=[{"text": "Required financial statement data was unavailable."}],
                disclaimer="Indicative financial screen only; not a fatwa.",
            )
        result = bundle.shariah.screen
        content = (
            _header(bundle)
            + "\nFacts:\n"
            + fact_table(select(bundle.facts, ("shariah.",)))
            + "\n\nProxies used:\n- "
            + "\n- ".join(result.proxies or ["none"])
        )
        draft = self.ask(content, ShariahDraft)
        report = ShariahReport(
            **draft.model_dump(),
            status=result.overall,
            proxies=result.proxies,
            disclaimer=result.disclaimer,
        )
        facts, sources = _known(bundle)
        check_claims(report.key_points, facts, sources, report.warnings)
        return report
