"""Replay cache for LLM calls, so backtests and reruns are reproducible and cheap."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from mizan.llm.base import ChatMessage, LLMProvider


class CachingProvider(LLMProvider):
    """Wraps a provider and stores each reply keyed by model, messages and schema.

    Identical prompts return the stored reply without calling the model. Because prompts
    embed the analysis date and the facts, a cached reply can never leak a later date's data.
    """

    def __init__(self, inner: LLMProvider, path: str | Path) -> None:
        super().__init__(
            inner.model,
            temperature=inner.temperature,
            max_tokens=inner.max_tokens,
            structured_retries=inner.structured_retries,
        )
        self.inner = inner
        self.name = f"cached:{inner.name}"
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute("CREATE TABLE IF NOT EXISTS replies (key TEXT PRIMARY KEY, reply TEXT)")
        self._db.commit()
        self.hits = 0
        self.misses = 0

    def key(self, messages: list[ChatMessage], json_schema: dict[str, Any] | None) -> str:
        payload = {
            "provider": self.inner.name,
            "model": self.inner.model,
            "temperature": self.inner.temperature,
            "messages": [m.model_dump() for m in messages],
            "schema": json_schema,
        }
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _chat(self, messages: list[ChatMessage], json_schema: dict[str, Any] | None) -> str:
        key = self.key(messages, json_schema)
        with self._lock:
            row = self._db.execute("SELECT reply FROM replies WHERE key = ?", (key,)).fetchone()
        if row is not None:
            self.hits += 1
            return row[0]
        reply = self.inner._chat(messages, json_schema)
        self.misses += 1
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO replies VALUES (?, ?)", (key, reply))
            self._db.commit()
        return reply

    def __getattr__(self, name: str) -> Any:
        if name == "inner":
            raise AttributeError(name)
        return getattr(self.inner, name)
