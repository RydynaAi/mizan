"""Optional provider for any OpenAI-compatible /chat/completions endpoint."""

from __future__ import annotations

from typing import Any

import httpx

from mizan.llm.base import ChatMessage, LLMError, LLMProvider


class OpenAICompatibleProvider(LLMProvider):
    """Calls an OpenAI-compatible endpoint. Falls back to JSON mode if JSON schema is rejected."""

    name = "openai_compatible"

    def __init__(
        self,
        model: str,
        base_url: str,
        api_key: str | None = None,
        timeout_s: float = 120.0,
        client: httpx.Client | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(model, **kwargs)
        self.base_url = base_url.rstrip("/")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = client or httpx.Client(timeout=timeout_s, headers=headers)
        self._schema_supported = True

    def _post(self, payload: dict[str, Any]) -> httpx.Response:
        try:
            return self._client.post(f"{self.base_url}/chat/completions", json=payload)
        except httpx.HTTPError as exc:
            raise LLMError(f"OpenAI-compatible request failed: {exc}") from exc

    def _chat(self, messages: list[ChatMessage], json_schema: dict[str, Any] | None) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        if json_schema is not None:
            if self._schema_supported:
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "output", "schema": json_schema},
                }
            else:
                payload["response_format"] = {"type": "json_object"}
        response = self._post(payload)
        if response.status_code == 400 and json_schema is not None and self._schema_supported:
            self._schema_supported = False
            payload["response_format"] = {"type": "json_object"}
            response = self._post(payload)
        if response.status_code >= 400:
            raise LLMError(
                f"OpenAI-compatible endpoint returned {response.status_code}: {response.text[:300]}"
            )
        choices = response.json().get("choices") or []
        if not choices:
            raise LLMError("OpenAI-compatible endpoint returned no choices")
        return str(choices[0].get("message", {}).get("content") or "")
