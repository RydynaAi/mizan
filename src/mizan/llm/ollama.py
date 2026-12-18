"""Ollama provider using the native /api/chat endpoint."""

from __future__ import annotations

import contextlib
from typing import Any

import httpx

from mizan.llm.base import ChatMessage, LLMError, LLMProvider


class OllamaProvider(LLMProvider):
    """Local open-weight models served by Ollama. Keeps a single model loaded at a time."""

    name = "ollama"

    def __init__(
        self,
        model: str,
        host: str = "http://localhost:11434",
        keep_alive: str = "2m",
        num_ctx: int = 8192,
        think: bool = False,
        timeout_s: float = 600.0,
        client: httpx.Client | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(model, **kwargs)
        self.host = host.rstrip("/")
        self.keep_alive = keep_alive
        self.num_ctx = num_ctx
        self.think = think
        self._client = client or httpx.Client(timeout=timeout_s)

    def _chat(self, messages: list[ChatMessage], json_schema: dict[str, Any] | None) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
            "stream": False,
            "think": self.think,
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": self.temperature,
                "num_predict": self.max_tokens,
                "num_ctx": self.num_ctx,
            },
        }
        if json_schema is not None:
            payload["format"] = json_schema
        try:
            response = self._client.post(f"{self.host}/api/chat", json=payload)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(f"Ollama request failed: {exc}") from exc
        data = response.json()
        return str(data.get("message", {}).get("content", ""))

    def unload(self) -> None:
        """Ask Ollama to release the model from memory now."""
        with contextlib.suppress(httpx.HTTPError):
            self._client.post(
                f"{self.host}/api/generate", json={"model": self.model, "keep_alive": 0}
            )
