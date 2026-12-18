"""Provider protocol and shared structured-output logic."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal, TypeVar

from pydantic import BaseModel, ValidationError

Role = Literal["system", "user", "assistant"]
T = TypeVar("T", bound=BaseModel)

_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


class ChatMessage(BaseModel):
    role: Role
    content: str


class LLMError(RuntimeError):
    """Raised when a provider call fails."""


class StructuredOutputError(LLMError):
    """Raised when the model cannot produce output matching the requested schema."""


class LLMProvider(ABC):
    """Base class for chat providers. Subclasses implement `_chat`."""

    name: str = "base"

    def __init__(
        self,
        model: str,
        temperature: float = 0.2,
        max_tokens: int = 1200,
        structured_retries: int = 2,
    ) -> None:
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.structured_retries = structured_retries

    @abstractmethod
    def _chat(self, messages: list[ChatMessage], json_schema: dict[str, Any] | None) -> str:
        """Send messages and return the raw text reply."""

    @contextmanager
    def budget(self, max_tokens: int | None) -> Iterator[None]:
        """Temporarily raise the output limit for long replies, wrapped providers included."""
        if max_tokens is None or max_tokens <= self.max_tokens:
            yield
            return
        chain: list[LLMProvider] = []
        node: LLMProvider | None = self
        while isinstance(node, LLMProvider):
            chain.append(node)
            node = node.__dict__.get("inner")
        saved = [p.max_tokens for p in chain]
        for p in chain:
            p.max_tokens = max_tokens
        try:
            yield
        finally:
            for p, value in zip(chain, saved, strict=True):
                p.max_tokens = value

    def complete(self, messages: list[ChatMessage]) -> str:
        """Return a free-text reply."""
        return clean_text(self._chat(messages, None))

    def structured(self, messages: list[ChatMessage], schema: type[T]) -> T:
        """Return a reply parsed into `schema`, retrying with the validation error on failure."""
        json_schema = schema.model_json_schema()
        attempt_messages = list(messages)
        last_error = ""
        for _ in range(self.structured_retries + 1):
            raw = self._chat(attempt_messages, json_schema)
            try:
                return schema.model_validate(extract_json(raw))
            except (ValueError, ValidationError) as exc:
                last_error = str(exc)
                attempt_messages = [
                    *messages,
                    ChatMessage(role="assistant", content=raw),
                    ChatMessage(
                        role="user",
                        content=(
                            "Your reply did not match the required JSON schema. Error:\n"
                            f"{last_error}\nReply again with only valid JSON for the schema."
                        ),
                    ),
                ]
        raise StructuredOutputError(
            f"{self.name}:{self.model} failed to produce {schema.__name__}: {last_error}"
        )


def clean_text(text: str) -> str:
    """Strip reasoning blocks that some open models emit."""
    return _THINK_BLOCK.sub("", text).strip()


def extract_json(text: str) -> Any:
    """Parse the first JSON object or array in a model reply."""
    cleaned = _FENCE.sub("", clean_text(text)).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass
    starts = [i for i in (cleaned.find("{"), cleaned.find("[")) if i >= 0]
    if not starts:
        raise ValueError("No JSON found in model reply")
    decoder = json.JSONDecoder()
    value, _ = decoder.raw_decode(cleaned[min(starts) :])
    return value
