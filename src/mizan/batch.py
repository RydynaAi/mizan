"""Pre-generate reports for the whole basket and keep an archive index."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from mizan.basket import load_basket
from mizan.config import MizanConfig
from mizan.graph.result import ResearchResult
from mizan.report import build_published, write_outputs
from mizan.report.contract import PublishedReport

INDEX_NAME = "index.json"


class ArchiveEntry(BaseModel):
    ticker: str
    as_of: date
    company: str | None = None
    sector: str | None = None
    rating: str
    confidence: int
    path: str = Field(description="Folder of the report, relative to the archive root")
    generated_at: datetime
    llm: str


class ArchiveIndex(BaseModel):
    updated_at: datetime
    entries: list[ArchiveEntry] = Field(default_factory=list)

    def upsert(self, entry: ArchiveEntry) -> None:
        self.entries = [
            e for e in self.entries if (e.ticker, e.as_of) != (entry.ticker, entry.as_of)
        ]
        self.entries.append(entry)
        self.entries.sort(key=lambda e: (e.as_of, e.ticker), reverse=True)

    def latest(self) -> dict[str, ArchiveEntry]:
        """Most recent report for each ticker."""
        out: dict[str, ArchiveEntry] = {}
        for entry in self.entries:
            if entry.ticker not in out or entry.as_of > out[entry.ticker].as_of:
                out[entry.ticker] = entry
        return out


def load_index(root: str | Path) -> ArchiveIndex:
    path = Path(root) / INDEX_NAME
    if path.exists():
        return ArchiveIndex.model_validate_json(path.read_text(encoding="utf-8"))
    return ArchiveIndex(updated_at=datetime.now(UTC))


def save_index(index: ArchiveIndex, root: str | Path) -> Path:
    path = Path(root) / INDEX_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    index.updated_at = datetime.now(UTC)
    path.write_text(index.model_dump_json(indent=2), encoding="utf-8")
    return path


def archive_result(result: ResearchResult, root: str | Path, news_display: str) -> ArchiveEntry:
    """Write one result's report files and add it to the archive index."""
    return archive_published(build_published(result, news_display), root)


def archive_published(report: PublishedReport, root: str | Path) -> ArchiveEntry:
    """Write a published report's files and add it to the archive index."""
    root = Path(root)
    files = write_outputs(report, root)
    entry = ArchiveEntry(
        ticker=report.ticker,
        as_of=report.as_of,
        company=report.company,
        sector=report.sector,
        rating=report.rating,
        confidence=report.confidence,
        path=files[0].parent.relative_to(root).as_posix(),
        generated_at=report.generated_at,
        llm=report.llm,
    )
    index = load_index(root)
    index.upsert(entry)
    save_index(index, root)
    return entry


Runner = Callable[[str, date], ResearchResult]


def generate_basket(
    config: MizanConfig,
    as_of: date,
    root: str | Path,
    *,
    tickers: Sequence[str] | None = None,
    runner: Runner | None = None,
    log: Callable[[str], Any] = sys.stderr.write,
) -> dict[str, Any]:
    """Run the pipeline for each basket ticker. One failure does not stop the batch."""
    if runner is None:
        from mizan.graph import MizanGraph  # noqa: PLC0415

        graph = MizanGraph(config)

        def runner(ticker: str, day: date) -> ResearchResult:
            return graph.run(ticker, day)

    symbols = list(tickers) if tickers else [s.ticker for s in load_basket().stocks]
    done: list[dict[str, Any]] = []
    failed: dict[str, str] = {}
    for i, ticker in enumerate(symbols, 1):
        log(f"[{i}/{len(symbols)}] {ticker}\n")
        try:
            entry = archive_result(runner(ticker, as_of), root, config.data.news_display)
        except Exception as exc:  # keep going: one bad ticker must not kill the batch
            failed[ticker] = f"{type(exc).__name__}: {exc}"
            log(f"    failed: {failed[ticker]}\n")
            continue
        done.append({"ticker": ticker, "rating": entry.rating, "path": entry.path})
    summary = {"as_of": as_of.isoformat(), "done": done, "failed": failed}
    Path(root).mkdir(parents=True, exist_ok=True)
    (Path(root) / "last-run.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def rebuild_index(root: str | Path) -> ArchiveIndex:
    """Recreate the archive index from every `{ticker}/{date}/report.json` under `root`."""
    from mizan.report.contract import PublishedReport  # noqa: PLC0415

    root = Path(root)
    index = ArchiveIndex(updated_at=datetime.now(UTC))
    for path in sorted(root.glob("*/*/report.json")):
        report = PublishedReport.model_validate_json(path.read_text(encoding="utf-8"))
        index.upsert(
            ArchiveEntry(
                ticker=report.ticker,
                as_of=report.as_of,
                company=report.company,
                sector=report.sector,
                rating=report.rating,
                confidence=report.confidence,
                path=path.parent.relative_to(root).as_posix(),
                generated_at=report.generated_at,
                llm=report.llm,
            )
        )
    save_index(index, root)
    return index
