"""Mizan live analysis on a Hugging Face ZeroGPU Space.

Settings (Space variables and secrets):
- MIZAN_PROFILE: `dev` (Qwen3-1.7B, default here, fits the free daily GPU quota) or `default`
  (Qwen3-4B).
- MIZAN_ARCHIVE_DATASET: optional dataset id; each live report is saved there for the website.
- HF_TOKEN: secret with write access to that dataset. Not needed without it.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from datetime import date
from typing import Any

os.environ.setdefault("MIZAN_PROFILE", "dev")
os.environ.setdefault("MIZAN_LLM__PROVIDER", "transformers")
os.environ.setdefault("MIZAN_FORECAST__DEVICE", "cpu")  # GPU time is reserved for the LLM
os.environ.setdefault("MIZAN_DATA__CACHE_DIR", "/tmp/mizan")

import spaces  # must be imported before torch touches CUDA

from mizan.config import load_config
from mizan.graph import MizanGraph
from mizan.llm.transformers_provider import TransformersProvider
from mizan.ui.space import build_space_app

config = load_config()
# Loaded on "cuda" at import time, as ZeroGPU requires; real GPU only inside @spaces.GPU.
MODEL = TransformersProvider(
    config.hf_model_name,
    device="cuda",
    think=False,
    temperature=config.llm.temperature,
    max_tokens=config.llm.max_tokens,
    structured_retries=config.llm.structured_retries,
)


# The whole analysis runs in ONE GPU session. ZeroGPU checks the visitor's token each time
# a GPU task is scheduled, and that token expires a few minutes after the request starts,
# so many short GPU calls spread over a long run fail late with "Expired ZeroGPU proxy
# token". One session also avoids queueing for a GPU between steps. Visitors without a
# Hugging Face login get about 2 minutes of GPU a day, so keep this at or below 120.
GPU_SECONDS = int(os.environ.get("MIZAN_LIVE_GPU_SECONDS", "120"))
graph = MizanGraph(config, llm=MODEL)

save = None
if os.environ.get("MIZAN_ARCHIVE_DATASET"):
    from mizan.publish import DatasetArchive

    save = DatasetArchive(os.environ["MIZAN_ARCHIVE_DATASET"])


@spaces.GPU(duration=GPU_SECONDS)
def stream(ticker: str, as_of: date, rounds: int | None, language: str) -> Iterator[Any]:
    """Yields progress events from inside the GPU session, as they happen."""
    yield from graph.stream(ticker, as_of, rounds=rounds, language=language)


demo = build_space_app(stream, news_display=config.data.news_display, save=save)
demo.queue(default_concurrency_limit=2).launch()
