"""Deterministic provider for tests and offline demos."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from mizan.llm.base import ChatMessage, LLMProvider

Responder = Callable[[list[ChatMessage], dict[str, Any] | None], Any]


class FakeProvider(LLMProvider):
    """Returns scripted replies. Replies can be keyed by schema title or produced by a callable."""

    name = "fake"

    def __init__(
        self,
        replies: dict[str, Any] | None = None,
        default: str = "OK",
        responder: Responder | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(kwargs.pop("model", "fake"), **kwargs)
        self.replies = dict(replies or {})
        self.default = default
        self.responder = responder
        self.calls: list[tuple[list[ChatMessage], dict[str, Any] | None]] = []

    def _chat(self, messages: list[ChatMessage], json_schema: dict[str, Any] | None) -> str:
        self.calls.append((messages, json_schema))
        if self.responder is not None:
            out = self.responder(messages, json_schema)
            return out if isinstance(out, str) else json.dumps(out)
        key = (json_schema or {}).get("title", "__text__")
        reply = self.replies.get(key, self.default)
        if isinstance(reply, list):
            reply = reply.pop(0) if len(reply) > 1 else reply[0]
        return reply if isinstance(reply, str) else json.dumps(reply)
