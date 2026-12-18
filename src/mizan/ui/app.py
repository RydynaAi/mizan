"""Local Gradio app: run an analysis with live progress, read the debate and the report,
and browse the archive. The public website (Phase 6) follows the owner's own design."""

from __future__ import annotations

import argparse
import os
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

from mizan import DISCLAIMER_AR, DISCLAIMER_EN, __version__
from mizan.config import MizanConfig, load_config
from mizan.ui.live import (
    Stream,
    archive_choices,
    debate_markdown,
    default_stream,
    load_archived,
    report_frame,
    run_live,
)


def build_app(
    config: MizanConfig, stream: Stream | None = None, archive_root: str | Path = "outputs"
) -> Any:
    """Create the Gradio Blocks app. `stream` defaults to a real `MizanGraph`."""
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")  # local-first: no telemetry
    import gradio as gr  # noqa: PLC0415

    holder: dict[str, Stream] = {}

    def get_stream() -> Stream:
        if "s" not in holder:
            holder["s"] = stream or default_stream(config)
        return holder["s"]

    def analyze(
        ticker: str, day: str, language: str, rounds: float
    ) -> Iterator[tuple[str, str, str]]:
        try:
            as_of = date.fromisoformat(day.strip()) if day.strip() else date.today()
        except ValueError:
            yield "✗ Use the date format YYYY-MM-DD", "", ""
            return
        for state in run_live(
            get_stream(),
            ticker,
            as_of,
            language,
            int(rounds),
            archive_root,
            config.data.news_display,
        ):
            debate = debate_markdown(state.report.debate) if state.report else ""
            frame = report_frame(state.report, "ar" if language == "ar" else "en")
            yield state.progress_markdown(), debate, frame

    def show_archived(rel_path: str | None, language: str) -> str:
        if not rel_path:
            return ""
        return report_frame(load_archived(archive_root, rel_path), language)

    def refresh() -> Any:
        return gr.Dropdown(choices=archive_choices(archive_root))

    with gr.Blocks(title="Mizan") as app:
        gr.Markdown(f"# ⚖️ Mizan\nMulti-agent research for Tadawul stocks · v{__version__}")
        with gr.Tab("Analyze"):
            with gr.Row():
                ticker = gr.Textbox(label="Ticker", placeholder="2222 or 2222.SR", scale=2)
                day = gr.Textbox(label="Analysis date", value=date.today().isoformat(), scale=2)
                language = gr.Radio(["en", "ar", "both"], value=config.language, label="Language")
                rounds = gr.Slider(1, 3, value=config.debate.rounds, step=1, label="Debate rounds")
            run = gr.Button("Run analysis", variant="primary")
            with gr.Row():
                with gr.Column(scale=1):
                    progress = gr.Markdown("_Waiting to start_", label="Progress")
                    debate = gr.Markdown(label="Debate")
                with gr.Column(scale=3):
                    report = gr.HTML()
            run.click(analyze, [ticker, day, language, rounds], [progress, debate, report])
        with gr.Tab("Archive"):
            with gr.Row():
                picker = gr.Dropdown(choices=archive_choices(archive_root), label="Report", scale=4)
                archive_lang = gr.Radio(["en", "ar"], value="en", label="Language")
                reload = gr.Button("Refresh")
            archived = gr.HTML()
            picker.change(show_archived, [picker, archive_lang], archived)
            archive_lang.change(show_archived, [picker, archive_lang], archived)
            reload.click(refresh, None, picker)
        with gr.Tab("Disclaimer"):
            gr.Markdown(f"{DISCLAIMER_EN}\n\n<div dir='rtl'>{DISCLAIMER_AR}</div>")
    return app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="mizan-ui", description="Local Mizan web UI")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args(argv)
    app = build_app(load_config(args.config), archive_root=args.outputs)
    app.queue(default_concurrency_limit=1).launch(server_name=args.host, server_port=args.port)


if __name__ == "__main__":
    main()
