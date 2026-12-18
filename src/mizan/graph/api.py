"""Public Python API: `MizanGraph(config).run(ticker, date)`."""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver

from mizan.agents.schemas import Decision, ReportDraft, RiskReport, VerificationResult
from mizan.config import MizanConfig, load_config
from mizan.graph.nodes import GraphBuilder, load_bundle, load_reports, load_turns
from mizan.graph.result import ProgressEvent, ResearchResult
from mizan.llm.base import LLMProvider
from mizan.mcp_server import MizanToolkit
from mizan.nlp.sentiment import SentimentModel


class MizanGraph:
    """Runs the full research pipeline for one ticker and date, with resumable checkpoints."""

    def __init__(
        self,
        config: MizanConfig | None = None,
        *,
        llm: LLMProvider | None = None,
        toolkit: MizanToolkit | None = None,
        sentiment: SentimentModel | None = None,
        checkpoint_path: str | Path | None = None,
    ) -> None:
        self.config = config or load_config()
        if llm is None:
            from mizan.llm import create_provider  # noqa: PLC0415

            llm = create_provider(self.config)
        if toolkit is None:
            from mizan.cli import build_market_data  # noqa: PLC0415
            from mizan.forecasting.kronos import create_forecaster  # noqa: PLC0415

            toolkit = MizanToolkit(
                build_market_data(self.config), self.config, create_forecaster(self.config.forecast)
            )
        if sentiment is None and self.config.sentiment.enabled:
            from mizan.nlp.sentiment import HFSentiment  # noqa: PLC0415

            sentiment = HFSentiment(self.config.sentiment)
        self.llm = llm
        self.toolkit = toolkit
        path = checkpoint_path or self.config.debate.checkpoint_path
        if path is not None:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(path), check_same_thread=False)
            saver: Any = SqliteSaver(self._conn)
        else:
            saver = InMemorySaver()
        builder = GraphBuilder(
            llm,
            toolkit,
            sentiment,
            self.config.debate.verifier_max_retries,
            self.config.debate.parallel_analysts,
        )
        self._builder = builder
        self.graph = builder.build().compile(checkpointer=saver)

    def collect(self, ticker: str, as_of: date | str) -> dict[str, Any]:
        """Run only the data step and return the bundle, to pass to `stream(bundle=...)`."""
        day = as_of if isinstance(as_of, date) else date.fromisoformat(as_of)
        return self._builder.fetch(ticker, day).model_dump(mode="json")

    @staticmethod
    def thread_id(ticker: str, as_of: date) -> str:
        return f"{ticker}:{as_of.isoformat()}:{uuid.uuid4().hex[:8]}"

    def _inputs(
        self,
        ticker: str,
        as_of: date | str,
        rounds: int | None,
        language: str | None,
        bundle: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        day = as_of if isinstance(as_of, date) else date.fromisoformat(as_of)
        inputs: dict[str, Any] = {
            "ticker": ticker,
            "as_of": day.isoformat(),
            "rounds": rounds or self.config.debate.rounds,
            "language": language or self.config.language,
        }
        if bundle is not None:
            if bundle.get("ticker") != ticker or bundle.get("as_of") != day.isoformat():
                raise ValueError("The bundle was collected for another ticker or date")
            inputs["bundle"] = bundle
        return inputs

    def stream(
        self,
        ticker: str,
        as_of: date | str,
        *,
        rounds: int | None = None,
        language: str | None = None,
        thread_id: str | None = None,
        bundle: dict[str, Any] | None = None,
    ) -> Iterator[ProgressEvent | ResearchResult]:
        """Yield a progress event after every node, then the final result.

        `language` is "en", "ar" or "both"; "ar" and "both" add a verified Arabic edition.
        `bundle` (from `collect`) skips the data step.
        """
        inputs = self._inputs(ticker, as_of, rounds, language, bundle)
        tid = thread_id or self.thread_id(ticker, date.fromisoformat(inputs["as_of"]))
        yield from self._drive(inputs, tid)

    def run(
        self,
        ticker: str,
        as_of: date | str,
        *,
        rounds: int | None = None,
        language: str | None = None,
        thread_id: str | None = None,
    ) -> ResearchResult:
        """Run the pipeline and return the verified result."""
        result = None
        stream = self.stream(ticker, as_of, rounds=rounds, language=language, thread_id=thread_id)
        for item in stream:
            if isinstance(item, ResearchResult):
                result = item
        assert result is not None
        return result

    def resume(self, thread_id: str) -> ResearchResult:
        """Continue a run that stopped part-way, from its last completed node."""
        cfg = {"configurable": {"thread_id": thread_id}}
        if not self.graph.get_state(cfg).values:
            raise RuntimeError(f"Nothing to resume for {thread_id}")
        result = None
        for item in self._drive(None, thread_id):
            if isinstance(item, ResearchResult):
                result = item
        if result is None:
            raise RuntimeError(f"Nothing to resume for {thread_id}")
        return result

    def _drive(
        self, inputs: dict[str, Any] | None, thread_id: str
    ) -> Iterator[ProgressEvent | ResearchResult]:
        cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}
        for update in self.graph.stream(inputs, cfg, stream_mode="updates"):
            for payload in update.values():
                for event in (payload or {}).get("progress", []):
                    yield ProgressEvent.model_validate(event)
        snapshot = self.graph.get_state(cfg)
        if snapshot.values.get("final_report") and not snapshot.next:
            yield self._result(snapshot.values)

    def _result(self, state: dict[str, Any]) -> ResearchResult:
        bundle = load_bundle(state)
        reports = load_reports(state)
        decision = Decision.model_validate(state["decision"])
        warnings = [w for r in reports.values() for w in getattr(r, "warnings", [])]
        warnings += decision.warnings
        verification = VerificationResult.model_validate(state["verification"])
        if not verification.passed:
            warnings.append(
                f"{len(verification.issues)} unsupported sentence(s) were removed "
                "after the verifier's retries ran out"
            )
        profile = bundle.fundamentals.profile if bundle.fundamentals else None
        forecast_model = bundle.forecast.forecast.model if bundle.forecast else None
        return ResearchResult(
            ticker=bundle.ticker,
            as_of=bundle.as_of,
            company=profile.name if profile else None,
            sector=profile.sector if profile else None,
            rating=decision.rating,
            confidence=decision.confidence,
            decision=decision,
            analysts={
                k: v for k, v in reports.items() if k not in {"news_analyst", "shariah_screener"}
            },
            news=reports.get("news_analyst"),
            shariah=reports.get("shariah_screener"),
            debate=load_turns(state),
            risk=RiskReport.model_validate(state["risk"]),
            report=ReportDraft.model_validate(state["final_report"]),
            report_ar=(
                ReportDraft.model_validate(state["final_report_ar"])
                if state.get("final_report_ar")
                else None
            ),
            verification_ar=(
                VerificationResult.model_validate(state["verification_ar"])
                if state.get("verification_ar")
                else None
            ),
            prices=bundle.prices,
            forecast=bundle.forecast.forecast if bundle.forecast else None,
            verification=verification,
            verification_attempts=state["attempts"],
            facts=bundle.facts,
            warnings=warnings,
            errors=bundle.errors,
            llm=f"{self.llm.name}:{self.llm.model}",
            forecast_model=forecast_model,
            generated_at=datetime.now(UTC),
        )
