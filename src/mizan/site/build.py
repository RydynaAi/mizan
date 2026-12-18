"""Build the static website into a folder that any static host can serve.

The site is plain HTML, CSS and JavaScript with no build toolchain. This step copies the
assets and bundles the data the pages read: the archive index, each report's JSON and
Markdown, basket tickers for search, basket medians for key numbers, and the latest
backtest.
"""

from __future__ import annotations

import json
import shutil
import statistics
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, Field

from mizan import __version__
from mizan.basket import load_basket
from mizan.batch import load_index

STATIC = Path(__file__).resolve().parent / "static"
PEER_FACTS = ("val.pe_ttm", "fund.roe", "val.dividend_yield_ttm")


class SiteConfig(BaseModel):
    """Runtime settings written to `config.js`. Nothing here is secret."""

    data: list[str] = Field(
        default_factory=lambda: ["data/"],
        description="Base URLs of report archives, merged in order (e.g. a HF dataset)",
    )
    live_space: str | None = Field(
        None, description="Hugging Face Space id for live analysis, e.g. user/mizan-live"
    )
    rating_style: str = Field("outlook", pattern="^(outlook|action)$")
    version: str = __version__


def _origin(url: str) -> str | None:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme in {"http", "https"} else None


def connect_sources(config: SiteConfig) -> list[str]:
    """Hosts the page may fetch from (Content-Security-Policy). Everything else is blocked."""
    hosts: list[str] = []
    for base in config.data:
        origin = _origin(base)
        if origin:
            hosts.append(origin)
            if origin == "https://huggingface.co":  # files may redirect to HF's CDN hosts
                hosts += ["https://*.huggingface.co", "https://*.hf.co"]
    live = config.live_space
    if live and live.startswith("/"):
        pass  # served by the same server (`mizan serve`): 'self' already allows it
    elif live:
        origin = _origin(live)
        if origin:
            hosts += [origin, origin.replace("http", "ws", 1)]
        else:
            hosts += ["https://huggingface.co", "https://*.hf.space", "wss://*.hf.space"]
    return list(dict.fromkeys(hosts))


def _peer_medians(root: Path, paths: list[str]) -> dict[str, float]:
    values: dict[str, list[float]] = {k: [] for k in PEER_FACTS}
    for rel in paths:
        path = root / rel / "report.json"
        if not path.exists():
            continue
        facts = {f["id"]: f for f in json.loads(path.read_text(encoding="utf-8"))["facts"]}
        for key in PEER_FACTS:
            value = facts.get(key, {}).get("value")
            if isinstance(value, int | float):
                values[key].append(float(value))
    return {k: statistics.median(v) for k, v in values.items() if len(v) >= 3}


def build_site(
    dest: str | Path,
    outputs: str | Path | None = "outputs",
    backtest: str | Path | None = None,
    config: SiteConfig | None = None,
) -> Path:
    """Write the site to `dest`, replacing it. Returns the folder."""
    dest = Path(dest)
    config = config or SiteConfig()
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(STATIC, dest)
    data = dest / "data"
    data.mkdir(parents=True, exist_ok=True)

    index = load_index(outputs) if outputs and Path(outputs).exists() else None
    entries = index.entries if index else []
    for entry in entries:
        src = Path(outputs) / entry.path  # type: ignore[arg-type]
        target = data / entry.path
        target.mkdir(parents=True, exist_ok=True)
        for name in ("report.json", "report.en.md", "report.ar.md"):
            if (src / name).exists():
                shutil.copy2(src / name, target / name)
    if index is not None:
        (data / "index.json").write_text(index.model_dump_json(indent=2), encoding="utf-8")
        latest = [e.path for e in index.latest().values()]
        peers = _peer_medians(Path(outputs), latest)  # type: ignore[arg-type]
    else:
        (data / "index.json").write_text('{"updated_at": null, "entries": []}', encoding="utf-8")
        peers = {}
    (data / "peers.json").write_text(json.dumps(peers, indent=2), encoding="utf-8")

    basket = load_basket()
    tickers = [s.model_dump() for s in basket.stocks]
    (data / "tickers.json").write_text(
        json.dumps(tickers, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    if backtest is not None and Path(backtest).exists():
        source = Path(backtest)
        if source.is_dir():
            files = sorted(source.glob("*.json"), key=lambda p: p.stat().st_mtime)
            source = files[-1] if files else None  # type: ignore[assignment]
        if source is not None:
            shutil.copy2(source, data / "backtest.json")

    page = dest / "index.html"
    page.write_text(
        page.read_text(encoding="utf-8").replace("__CONNECT__", " ".join(connect_sources(config))),
        encoding="utf-8",
    )
    payload = json.dumps(config.model_dump(), ensure_ascii=False, indent=2)
    (dest / "config.js").write_text(f"window.MIZAN_CONFIG = {payload};\n", encoding="utf-8")
    return dest
