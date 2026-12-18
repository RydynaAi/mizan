"""Build the configured provider."""

from __future__ import annotations

from mizan.config import MizanConfig
from mizan.llm.base import LLMError, LLMProvider


def create_provider(config: MizanConfig) -> LLMProvider:
    """Create the configured provider, wrapped in Langfuse tracing when enabled."""
    provider = _create(config)
    if config.observability.langfuse_enabled:
        from mizan.llm.tracing import TracingProvider  # noqa: PLC0415

        return TracingProvider(provider)
    return provider


def _create(config: MizanConfig) -> LLMProvider:
    """Create the LLM provider named in `config.llm.provider`."""
    llm = config.llm
    common = {
        "temperature": llm.temperature,
        "max_tokens": llm.max_tokens,
        "structured_retries": llm.structured_retries,
    }
    if llm.provider == "ollama":
        from mizan.llm.ollama import OllamaProvider  # noqa: PLC0415

        return OllamaProvider(
            config.model_name,
            host=llm.ollama_host,
            keep_alive=llm.ollama_keep_alive,
            num_ctx=llm.ollama_num_ctx,
            think=llm.think,
            timeout_s=llm.timeout_s,
            **common,
        )
    if llm.provider == "openai_compatible":
        if not llm.openai_base_url:
            raise LLMError("MIZAN_LLM__OPENAI_BASE_URL is required for openai_compatible")
        from mizan.llm.openai_compat import OpenAICompatibleProvider  # noqa: PLC0415

        return OpenAICompatibleProvider(
            config.model_name,
            base_url=llm.openai_base_url,
            api_key=llm.openai_api_key.get_secret_value() if llm.openai_api_key else None,
            timeout_s=llm.timeout_s,
            **common,
        )
    if llm.provider == "transformers":
        from mizan.llm.transformers_provider import TransformersProvider  # noqa: PLC0415

        return TransformersProvider(config.hf_model_name, think=llm.think, **common)
    from mizan.llm.fake import FakeProvider  # noqa: PLC0415

    return FakeProvider(**common)
