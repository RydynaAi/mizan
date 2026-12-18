"""Headline sentiment with open Hugging Face models, one per language, loaded lazily."""

from __future__ import annotations

import gc
from collections.abc import Callable, Sequence
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from mizan.config import SentimentSettings

Label = Literal["positive", "negative", "neutral"]


class SentimentScore(BaseModel):
    label: Label
    score: float
    positive: float
    negative: float
    neutral: float
    model: str


class SentimentModel(Protocol):
    def score(self, texts: Sequence[str], lang: str) -> list[SentimentScore]:
        """Score texts written in `lang` ("ar" or "en")."""
        ...


def from_probabilities(probs: dict[str, float], model: str) -> SentimentScore:
    """Normalize label probabilities into a score in [-1, 1] (positive minus negative)."""
    p = {k.lower(): v for k, v in probs.items()}
    pos, neg = p.get("positive", 0.0), p.get("negative", 0.0)
    neu = p.get("neutral", max(0.0, 1.0 - pos - neg))
    label: Label = max(
        (("positive", pos), ("negative", neg), ("neutral", neu)), key=lambda kv: kv[1]
    )[0]
    return SentimentScore(
        label=label, score=pos - neg, positive=pos, negative=neg, neutral=neu, model=model
    )


class HFSentiment:
    """Transformers text-classification pipelines, created on first use and releasable."""

    def __init__(
        self,
        settings: SentimentSettings | None = None,
        pipeline_factory: Callable[[str], Any] | None = None,
    ) -> None:
        self.settings = settings or SentimentSettings()
        self._factory = pipeline_factory or _hf_pipeline
        self._pipes: dict[str, Any] = {}

    def _model_for(self, lang: str) -> str:
        return self.settings.arabic_model if lang == "ar" else self.settings.english_model

    def score(self, texts: Sequence[str], lang: str) -> list[SentimentScore]:
        if not texts:
            return []
        model = self._model_for(lang)
        if model not in self._pipes:
            self._pipes[model] = self._factory(model)
        raw = self._pipes[model](list(texts), top_k=None, truncation=True)
        return [from_probabilities({d["label"]: d["score"] for d in row}, model) for row in raw]

    def release(self) -> None:
        self._pipes.clear()
        gc.collect()


def _hf_pipeline(model: str) -> Any:
    try:
        from transformers import pipeline  # noqa: PLC0415
    except ImportError as exc:
        raise RuntimeError("Install the ml extra: uv sync --extra ml") from exc
    return pipeline("text-classification", model=model, device="cpu")
