"""Mizan live analysis on a Hugging Face ZeroGPU Space.

Settings (Space variables and secrets):
- MIZAN_PROFILE: `dev` (Qwen3-1.7B, default here, fits the free daily GPU quota) or `default`
  (Qwen3-4B).
- MIZAN_ARCHIVE_DATASET: optional dataset id; each live report is saved there for the website.
- HF_TOKEN: secret with write access to that dataset. Not needed without it.
"""

from __future__ import annotations

import json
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
from mizan.llm.base import ChatMessage, LLMProvider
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


def gpu_seconds(messages: str, schema: str, max_tokens: int) -> int:
    """GPU time to reserve: long report calls get more, short analyst calls less."""
    return min(120, 30 + max_tokens // 50)


@spaces.GPU(duration=gpu_seconds)
def generate(messages: str, schema: str, max_tokens: int) -> str:
    """One model call on the GPU. Inputs are JSON so they cross the process boundary cleanly."""
    msgs = [ChatMessage.model_validate(m) for m in json.loads(messages)]
    MODEL.max_tokens = max_tokens  # the caller's budget, e.g. 4096 for the full report
    return MODEL._chat(msgs, json.loads(schema) if schema else None)


class ZeroGPUProvider(LLMProvider):
    """Routes each chat call through the GPU-decorated function above."""

    name = "transformers-zerogpu"

    def _chat(self, messages: list[ChatMessage], json_schema: dict | None) -> str:
        payload = json.dumps([m.model_dump() for m in messages], ensure_ascii=False)
        return generate(payload, json.dumps(json_schema) if json_schema else "", self.max_tokens)


llm = ZeroGPUProvider(
    config.hf_model_name,
    temperature=config.llm.temperature,
    max_tokens=config.llm.max_tokens,
    structured_retries=config.llm.structured_retries,
)
graph = MizanGraph(config, llm=llm)

save = None
if os.environ.get("MIZAN_ARCHIVE_DATASET"):
    from mizan.publish import DatasetArchive

    save = DatasetArchive(os.environ["MIZAN_ARCHIVE_DATASET"])


def stream(ticker: str, as_of: date, rounds: int | None, language: str) -> Iterator[Any]:
    return graph.stream(ticker, as_of, rounds=rounds, language=language)


demo = build_space_app(stream, news_display=config.data.news_display, save=save)
demo.queue(default_concurrency_limit=2).launch()
