"""Optional Langfuse tracing: one generation per model call, with input, output and errors.

Enable with `MIZAN_OBSERVABILITY__LANGFUSE_ENABLED=true` plus `LANGFUSE_PUBLIC_KEY`,
`LANGFUSE_SECRET_KEY` and `LANGFUSE_BASE_URL` (self-hosted Langfuse is free and MIT licensed).
Requires the `tracing` extra.
"""

from __future__ import annotations

from typing import Any

from mizan.llm.base import ChatMessage, LLMError, LLMProvider


class TracingProvider(LLMProvider):
    """Wraps a provider and records every call as a Langfuse generation."""

    def __init__(self, inner: LLMProvider, client: Any | None = None) -> None:
        super().__init__(
            inner.model,
            temperature=inner.temperature,
            max_tokens=inner.max_tokens,
            structured_retries=inner.structured_retries,
        )
        self.inner = inner
        self.name = inner.name
        if client is None:
            try:
                from langfuse import get_client  # noqa: PLC0415
            except ImportError as exc:
                raise LLMError("Install the tracing extra: uv sync --extra tracing") from exc
            client = get_client()
        self.client = client

    def _chat(self, messages: list[ChatMessage], json_schema: dict[str, Any] | None) -> str:
        title = (json_schema or {}).get("title", "text")
        with self.client.start_as_current_observation(
            name=f"llm:{title}",
            as_type="generation",
            model=self.inner.model,
            input=[m.model_dump() for m in messages],
            metadata={"provider": self.inner.name, "schema": title},
            model_parameters={
                "temperature": self.inner.temperature,
                "max_tokens": self.inner.max_tokens,
            },
        ) as generation:
            try:
                reply = self.inner._chat(messages, json_schema)
            except Exception as exc:
                generation.update(level="ERROR", status_message=str(exc)[:500])
                raise
            generation.update(output=reply)
            return reply

    def flush(self) -> None:
        self.client.flush()

    def __getattr__(self, name: str) -> Any:
        if name == "inner":
            raise AttributeError(name)
        return getattr(self.inner, name)
