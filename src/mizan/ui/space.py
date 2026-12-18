"""Live-analysis API for the public website, served as a Gradio app on a ZeroGPU Space.

The website calls the `/analyze` endpoint with `@gradio/client`. The endpoint streams one
JSON string per event:

- `{"type": "progress", "node", "label", "detail", "text"}` after each finished agent,
- `{"type": "report", "report": <PublishedReport>}` once the report is verified,
- `{"type": "error", "message"}` if anything fails.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
from collections.abc import Callable, Iterator
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from mizan.graph.result import ResearchResult
from mizan.report import build_published
from mizan.report.contract import PublishedReport
from mizan.ui.live import Stream, normalize_ticker

RIYADH = ZoneInfo("Asia/Riyadh")
Saver = Callable[[PublishedReport], Any]
_SAFE = re.compile(r"[^\w .,:%()\-]")


def latest_session_date(now: datetime | None = None) -> date:
    """Most recent Tadawul session whose close is final (after 15:30 Riyadh, Sunday to Thursday)."""
    now = (now or datetime.now(RIYADH)).astimezone(RIYADH)
    day = now.date()
    if (now.hour, now.minute) < (15, 30):
        day -= timedelta(days=1)
    while day.weekday() in (4, 5):  # Friday and Saturday are the weekend
        day -= timedelta(days=1)
    return day


def _clean_error(exc: BaseException) -> str:
    """Short, safe message for the public page (no paths or stack traces)."""
    text = f"{type(exc).__name__}: {exc}".splitlines()[0][:200]
    return _SAFE.sub("", text)


def analyze_events(
    stream: Stream,
    ticker: str,
    *,
    as_of: date | None = None,
    news_display: str = "gist",
    save: Saver | None = None,
    language: str = "both",
) -> Iterator[str]:
    """Run one analysis and yield website events as JSON strings.

    `language` "en" skips the Arabic edition, which roughly halves the GPU time of a run.
    """
    try:
        symbol = normalize_ticker(ticker)
        day = as_of or latest_session_date()
        lang = language if language in {"en", "ar", "both"} else "both"
        for item in stream(symbol, day, None, lang):
            if isinstance(item, ResearchResult):
                report = build_published(item, news_display)
                if save is not None:
                    # Saving is best effort; the visitor still gets the report.
                    with contextlib.suppress(Exception):
                        save(report)
                yield json.dumps(
                    {"type": "report", "report": report.model_dump(mode="json")}, ensure_ascii=False
                )
                return
            yield json.dumps({"type": "progress", **item.model_dump()}, ensure_ascii=False)
        yield json.dumps({"type": "error", "message": "The pipeline finished without a report"})
    except Exception as exc:  # report every failure to the page instead of a stack trace
        yield json.dumps({"type": "error", "message": _clean_error(exc)}, ensure_ascii=False)


def build_space_app(
    stream: Stream, *, news_display: str = "gist", save: Saver | None = None
) -> Any:
    """Minimal Gradio app: one streaming API endpoint plus a plain page for humans."""
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
    import gradio as gr  # noqa: PLC0415

    def analyze(ticker: str, language: str = "both") -> Iterator[str]:
        yield from analyze_events(
            stream, ticker, news_display=news_display, save=save, language=language
        )

    with gr.Blocks(title="Mizan live analysis") as app:
        gr.Markdown(
            "# Mizan live analysis\nThe API behind the Mizan website. "
            "Research and education only, not investment advice."
        )
        ticker = gr.Textbox(label="Ticker", placeholder="2222")
        language = gr.Radio(["both", "en", "ar"], value="both", label="Language")
        out = gr.Textbox(label="Events", lines=12)
        gr.Button("Analyse").click(analyze, [ticker, language], out, api_name="analyze")
    return app
