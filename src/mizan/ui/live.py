"""Framework-free logic behind the local UI, so it can be tested without Gradio."""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from mizan.agents.schemas import DebateTurn
from mizan.batch import ArchiveEntry, archive_result, load_index
from mizan.graph.result import ProgressEvent, ResearchResult
from mizan.report import PublishedReport, build_published, render_html

TICKER = re.compile(r"^\^?[0-9A-Z]{2,6}\.SR$")
_CITE = re.compile(r"\[(F|S):([^\]]+)\]")

Stream = Callable[[str, date, int | None, str], Iterator[ProgressEvent | ResearchResult]]


@dataclass
class LiveState:
    """What the UI shows at one moment of a run."""

    steps: list[str] = field(default_factory=list)
    done: bool = False
    error: str | None = None
    report: PublishedReport | None = None
    entry: ArchiveEntry | None = None

    def progress_markdown(self) -> str:
        lines = [f"✓ {s}" for s in self.steps]
        if self.error:
            lines.append(f"✗ {self.error}")
        elif not self.done:
            lines.append("… working")
        return "  \n".join(lines) or "_Waiting to start_"


def normalize_ticker(raw: str) -> str:
    """Accept `2222`, `2222.sr` or `2222.SR` and return `2222.SR`."""
    value = raw.strip().upper()
    if value.isdigit():
        value = f"{value}.SR"
    if not TICKER.match(value):
        raise ValueError(f"'{raw}' is not a Tadawul ticker such as 2222 or 2222.SR")
    return value


def run_live(
    stream: Stream,
    ticker: str,
    as_of: date,
    language: str,
    rounds: int | None,
    archive_root: str | Path,
    news_display: str = "gist",
) -> Iterator[LiveState]:
    """Drive one research run, yielding a fresh state after every finished node."""
    state = LiveState()
    try:
        symbol = normalize_ticker(ticker)
        if as_of > date.today():
            raise ValueError("The analysis date cannot be in the future")
        for item in stream(symbol, as_of, rounds, language):
            if isinstance(item, ResearchResult):
                state.entry = archive_result(item, archive_root, news_display)
                state.report = build_published(item, news_display)
            else:
                detail = f" ({item.detail})" if item.detail else ""
                state.steps.append(f"{item.label}{detail}")
            yield state
        if state.report is None:
            raise RuntimeError("The pipeline finished without a report")
    except Exception as exc:  # surface any failure in the UI instead of a stack trace
        state.error = f"{type(exc).__name__}: {exc}"
    state.done = True
    yield state


def _claim_md(text: str) -> str:
    return _CITE.sub(lambda m: f"`{m.group(2)}`", text)


def debate_markdown(turns: list[DebateTurn]) -> str:
    """Bull and bear turns as readable Markdown."""
    if not turns:
        return "_No debate yet_"
    out: list[str] = []
    for turn in turns:
        icon = "🐂 Bull" if turn.side == "bull" else "🐻 Bear"
        out.append(f"### {icon}, round {turn.round}\n\n{_claim_md(turn.thesis)}\n")
        out += [f"- {_claim_md(c.text)}" for c in turn.arguments]
        if turn.rebuttals:
            out.append("\n**Rebuttals**\n")
            out += [f"- {_claim_md(c.text)}" for c in turn.rebuttals]
        out.append("")
    return "\n".join(out)


def report_frame(report: PublishedReport | None, language: str, height: int = 1100) -> str:
    """The self-contained HTML report inside an iframe, so its styles stay isolated."""
    if report is None:
        return ""
    lang = language if language in report.languages else next(iter(report.languages))
    doc = render_html(report, lang)  # type: ignore[arg-type]
    return (
        f'<iframe title="Mizan report" srcdoc="{html.escape(doc, quote=True)}" '
        f'style="width:100%;height:{height}px;border:0;border-radius:12px"></iframe>'
    )


def archive_choices(root: str | Path) -> list[tuple[str, str]]:
    """(label, path) pairs for the archive dropdown, newest first."""
    return [
        (f"{e.ticker} · {e.company or ''} · {e.as_of} · {e.rating}", e.path)
        for e in load_index(root).entries
    ]


def load_archived(root: str | Path, rel_path: str) -> PublishedReport:
    root = Path(root).resolve()
    path = (root / rel_path / "report.json").resolve()
    if root not in path.parents:
        raise ValueError("Invalid archive path")
    return PublishedReport.model_validate_json(path.read_text(encoding="utf-8"))


def default_stream(config: Any) -> Stream:
    """Stream from a real `MizanGraph`, created once and reused across runs."""
    from mizan.graph import MizanGraph  # noqa: PLC0415

    graph = MizanGraph(config)

    def stream(
        ticker: str, as_of: date, rounds: int | None, language: str
    ) -> Iterator[ProgressEvent | ResearchResult]:
        return graph.stream(ticker, as_of, rounds=rounds, language=language)

    return stream
