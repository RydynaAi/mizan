"""Run the Mizan website on your own computer, with unlimited live analysis.

`mizan serve` serves the same website as the public site (the owner's design) and, under
`/live/`, the same streaming API as the ZeroGPU Space, backed by your local model (Ollama
by default). Live reports are saved to your archive and show up in the website at once.
Everything listens on 127.0.0.1 only; no key or account is needed.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import webbrowser
from pathlib import Path
from typing import Any

from mizan.batch import archive_published
from mizan.config import MizanConfig, load_config
from mizan.ui.live import Stream, default_stream

LIVE_PATH = "/live"


def build_local_app(
    config: MizanConfig,
    outputs: str | Path = "outputs",
    stream: Stream | None = None,
    site_dir: str | Path | None = None,
) -> Any:
    """A FastAPI app: the website at `/`, its data at `/data/`, live analysis at `/live/`."""
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")  # local-first: no telemetry
    import gradio as gr  # noqa: PLC0415
    from fastapi import FastAPI, HTTPException  # noqa: PLC0415
    from fastapi.responses import FileResponse  # noqa: PLC0415
    from fastapi.staticfiles import StaticFiles  # noqa: PLC0415

    from mizan.site import SiteConfig, build_site  # noqa: PLC0415
    from mizan.ui.space import build_space_app  # noqa: PLC0415

    outputs = Path(outputs).resolve()
    outputs.mkdir(parents=True, exist_ok=True)
    site = Path(site_dir or tempfile.mkdtemp(prefix="mizan-site-"))
    build_site(site, outputs, None, SiteConfig(data=["data/"], live_space=f"{LIVE_PATH}/"))

    holder: dict[str, Stream] = {}

    def lazy_stream(*args: Any) -> Any:
        if "s" not in holder:  # load models on the first analysis, not at start-up
            holder["s"] = stream or default_stream(config)
        return holder["s"](*args)

    live = build_space_app(
        lazy_stream,
        news_display=config.data.news_display,
        save=lambda report: archive_published(report, outputs),
    )
    live.queue(default_concurrency_limit=1)  # one model at a time on a laptop

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    built_data = (site / "data").resolve()

    @app.get("/data/{path:path}")
    def data(path: str) -> FileResponse:
        # Reports and the index come from the live archive; tickers and peers from the build.
        for root in (outputs, built_data):
            candidate = (root / path).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return FileResponse(candidate, headers={"Cache-Control": "no-store"})
        raise HTTPException(status_code=404)

    app = gr.mount_gradio_app(app, live, path=LIVE_PATH)
    app.mount("/", StaticFiles(directory=site, html=True), name="site")
    return app


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="mizan serve", description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--no-browser", action="store_true", help="Do not open the browser")
    args = parser.parse_args(argv)
    run(load_config(args.config), args.outputs, args.port, open_browser=not args.no_browser)


def run(config: MizanConfig, outputs: Path, port: int, *, open_browser: bool = True) -> None:
    import uvicorn  # noqa: PLC0415

    url = f"http://127.0.0.1:{port}/"
    app = build_local_app(config, outputs)
    sys.stdout.write(f"Mizan is running at {url}  (press Ctrl+C to stop)\n")
    sys.stdout.flush()
    if open_browser:
        threading.Timer(1.5, webbrowser.open, [url]).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
