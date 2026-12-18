"""Configuration loaded from defaults, an optional YAML file and environment variables."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

ProviderName = Literal["ollama", "openai_compatible", "transformers", "fake"]
ProfileName = Literal["default", "dev"]

PROFILE_MODELS: dict[str, str] = {"default": "qwen3:4b", "dev": "qwen3:1.7b"}
PROFILE_HF_MODELS: dict[str, str] = {"default": "Qwen/Qwen3-4B", "dev": "Qwen/Qwen3-1.7B"}


class LLMSettings(BaseModel):
    provider: ProviderName = "ollama"
    model: str | None = None
    temperature: float = 0.2
    max_tokens: int = 2048  # debate turns ran past 1200 and were cut off
    timeout_s: float = 600.0
    think: bool = False
    structured_retries: int = 2
    ollama_host: str = "http://localhost:11434"
    ollama_keep_alive: str = "2m"
    ollama_num_ctx: int = 8192
    openai_base_url: str | None = None
    openai_api_key: SecretStr | None = Field(default=None, repr=False)
    hf_model: str | None = None


class DataSettings(BaseModel):
    cache_dir: Path = Path(".mizan")
    price_lookback_days: int = 900
    benchmark_ticker: str = "^TASI.SR"
    interim_report_lag_days: int = 30
    annual_report_lag_days: int = 90
    include_as_of_bar: bool = True
    news_max_items: int = 40
    rss_feeds: list[str] = Field(default_factory=list)
    allow_personal_use_only_sources: bool = True
    news_display: Literal["gist", "headline", "link_only"] = "gist"
    shariah_overrides_path: Path | None = None


class ValuationSettings(BaseModel):
    risk_free_rate: float = 0.05
    equity_risk_premium: float = 0.065
    terminal_growth: float = 0.025
    explicit_years: int = 5
    max_initial_growth: float = 0.15
    min_initial_growth: float = -0.05
    beta_lookback_weeks: int = 104
    blume_adjust_beta: bool = True
    default_tax_rate: float = 0.025
    trading_days_per_year: int = 250


class ShariahSettings(BaseModel):
    denominator: Literal["market_cap", "total_assets"] = "market_cap"
    max_interest_bearing_debt_ratio: float = 0.30
    max_cash_and_interest_securities_ratio: float = 0.30
    max_non_permissible_income_ratio: float = 0.05


class ForecastSettings(BaseModel):
    engine: Literal["auto", "kronos", "bootstrap"] = "auto"
    model_id: str = "NeoQuasar/Kronos-small"
    tokenizer_id: str = "NeoQuasar/Kronos-Tokenizer-base"
    max_context: int = 512
    horizon_days: int = 20
    samples: int = 32
    batch_size: int = 16
    temperature: float = 1.0
    top_p: float = 0.9
    device: str | None = None


class SentimentSettings(BaseModel):
    enabled: bool = True
    arabic_model: str = "CAMeL-Lab/bert-base-arabic-camelbert-msa-sentiment"
    english_model: str = "ProsusAI/finbert"


class DebateSettings(BaseModel):
    rounds: int = Field(default=1, ge=1, le=5)
    verifier_max_retries: int = Field(default=2, ge=0, le=5)
    parallel_analysts: bool = False
    checkpoint_path: Path | None = None


class ObservabilitySettings(BaseModel):
    langfuse_enabled: bool = False


class MizanConfig(BaseSettings):
    """Top-level configuration. Environment variables use the MIZAN_ prefix and `__` nesting."""

    model_config = SettingsConfigDict(
        env_prefix="MIZAN_",
        env_nested_delimiter="__",
        env_file=".env",
        extra="ignore",
    )

    profile: ProfileName = "default"
    language: Literal["ar", "en", "both"] = "both"
    llm: LLMSettings = Field(default_factory=LLMSettings)
    data: DataSettings = Field(default_factory=DataSettings)
    valuation: ValuationSettings = Field(default_factory=ValuationSettings)
    shariah: ShariahSettings = Field(default_factory=ShariahSettings)
    debate: DebateSettings = Field(default_factory=DebateSettings)
    forecast: ForecastSettings = Field(default_factory=ForecastSettings)
    sentiment: SentimentSettings = Field(default_factory=SentimentSettings)
    observability: ObservabilitySettings = Field(default_factory=ObservabilitySettings)

    @property
    def model_name(self) -> str:
        """Model id for Ollama or an OpenAI-compatible endpoint, falling back to the profile."""
        return self.llm.model or PROFILE_MODELS[self.profile]

    @property
    def hf_model_name(self) -> str:
        """Hugging Face model id for the transformers provider, falling back to the profile."""
        return self.llm.hf_model or PROFILE_HF_MODELS[self.profile]

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return init_settings, env_settings, dotenv_settings, file_secret_settings


def load_config(path: str | Path | None = None, **overrides: Any) -> MizanConfig:
    """Build a config from an optional YAML file, environment variables and keyword overrides.

    Keyword overrides win over environment variables, which win over the YAML file.
    """
    file_values: dict[str, Any] = {}
    if path is not None:
        loaded = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        if loaded is not None and not isinstance(loaded, dict):
            raise ValueError(f"Config file {path} must contain a mapping")
        file_values = loaded or {}
    env_only = MizanConfig()
    env_set = env_only.model_dump(exclude_unset=True)
    merged = _deep_merge(_deep_merge(file_values, env_set), overrides)
    return MizanConfig(**merged)


def _deep_merge(base: dict[str, Any], top: dict[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in top.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result
