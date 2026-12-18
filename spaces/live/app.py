"""Mizan live analysis on a Hugging Face ZeroGPU Space.

Settings (Space variables and secrets):
- MIZAN_PROFILE: `dev` (Qwen3-1.7B, default here, fits the free daily GPU quota) or `default`
  (Qwen3-4B).
- MIZAN_ARCHIVE_DATASET: optional dataset id; each live report is saved there for the website.
- HF_TOKEN: secret with write access to that dataset. Not needed without it.
"""

from __future__ import annotations

import os
import re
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
# token". One session also avoids queueing for a GPU between steps.
# Quota is charged as seconds x the GPU's factor (1.5 on the newer GPUs), and visitors
# without a login get about 120 s a day, so 80 s is the most that fits a fresh quota.
GPU_SECONDS = int(os.environ.get("MIZAN_LIVE_GPU_SECONDS", "80"))
MIN_GPU_SECONDS = 30
_QUOTA = re.compile(r"\((\d+)s requested vs\. (\d+)s left\)")
graph = MizanGraph(config, llm=MODEL)

save = None
if os.environ.get("MIZAN_ARCHIVE_DATASET"):
    from mizan.publish import DatasetArchive

    save = DatasetArchive(os.environ["MIZAN_ARCHIVE_DATASET"])


def _requested(ticker: str, as_of: date, rounds: int | None, language: str, seconds: int) -> int:
    return seconds


@spaces.GPU(duration=_requested)
def _gpu_stream(
    ticker: str, as_of: date, rounds: int | None, language: str, seconds: int
) -> Iterator[Any]:
    """Yields progress events from inside the GPU session, as they happen."""
    yield from graph.stream(ticker, as_of, rounds=rounds, language=language)


def fit_to_quota(message: str, seconds: int) -> int | None:
    """A shorter session that fits what is left of a partly used quota, or None."""
    match = _QUOTA.search(message)
    if not match:
        return None
    requested, left = int(match.group(1)), int(match.group(2))
    shorter = seconds * left // max(requested, 1) - 2
    return shorter if MIN_GPU_SECONDS <= shorter < seconds else None


def stream(ticker: str, as_of: date, rounds: int | None, language: str) -> Iterator[Any]:
    seconds = GPU_SECONDS
    while True:
        started = False
        try:
            for event in _gpu_stream(ticker, as_of, rounds, language, seconds):
                started = True
                yield event
            return
        except Exception as exc:  # the quota check fails before the first event
            shorter = None if started else fit_to_quota(str(exc), seconds)
            if shorter is None:
                raise
            seconds = shorter


demo = build_space_app(stream, news_display=config.data.news_display, save=save)
demo.queue(default_concurrency_limit=2).launch()
