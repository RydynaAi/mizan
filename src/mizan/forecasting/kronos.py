"""Kronos foundation-model forecaster (NeoQuasar/Kronos-small), run locally on CPU or GPU."""

from __future__ import annotations

import gc
from typing import Any

import numpy as np
import pandas as pd

from mizan.config import ForecastSettings
from mizan.forecasting.calendar import next_trading_days

PRICE_COLUMNS = ["open", "high", "low", "close", "volume"]


class KronosUnavailableError(RuntimeError):
    """Raised when the ml extra is not installed or weights cannot be loaded."""


class KronosForecaster:
    """Draws independent sample paths from Kronos.

    Kronos averages its internal samples, so each path is a separate batch member
    with `sample_count=1`. The model is loaded on first use and can be released.
    """

    name = "kronos-small"

    def __init__(
        self, settings: ForecastSettings | None = None, predictor_factory: Any = None
    ) -> None:
        self.settings = settings or ForecastSettings()
        self.name = self.settings.model_id.split("/")[-1].lower()
        self._factory = predictor_factory or self._load_predictor
        self._predictor: Any = None

    def _load_predictor(self) -> Any:
        try:
            from mizan.forecasting._kronos import (  # noqa: PLC0415
                Kronos,
                KronosPredictor,
                KronosTokenizer,
            )
        except ImportError as exc:
            raise KronosUnavailableError("Install the ml extra: uv sync --extra ml") from exc
        s = self.settings
        try:
            tokenizer = KronosTokenizer.from_pretrained(s.tokenizer_id)
            model = Kronos.from_pretrained(s.model_id)
        except Exception as exc:
            raise KronosUnavailableError(f"Could not load Kronos weights: {exc}") from exc
        return KronosPredictor(model, tokenizer, device=s.device, max_context=s.max_context)

    @property
    def predictor(self) -> Any:
        if self._predictor is None:
            self._predictor = self._factory()
        return self._predictor

    def release(self) -> None:
        """Free model memory."""
        self._predictor = None
        gc.collect()

    def sample_paths(self, prices: pd.DataFrame, horizon: int, samples: int) -> np.ndarray:
        s = self.settings
        history = prices[PRICE_COLUMNS].dropna().tail(s.max_context)
        if len(history) < 60:
            raise ValueError("Kronos needs at least 60 daily bars")
        x_ts = pd.Series(pd.DatetimeIndex(history.index))
        y_ts = pd.Series(next_trading_days(history.index[-1], horizon))
        df = history.reset_index(drop=True)
        paths: list[np.ndarray] = []
        remaining = samples
        while remaining > 0:
            n = min(s.batch_size, remaining)
            preds = self.predictor.predict_batch(
                [df] * n,
                [x_ts] * n,
                [y_ts] * n,
                pred_len=horizon,
                T=s.temperature,
                top_p=s.top_p,
                sample_count=1,
                verbose=False,
            )
            paths.extend(p["close"].to_numpy(dtype=float) for p in preds)
            remaining -= n
        return np.vstack(paths)


def create_forecaster(settings: ForecastSettings) -> Any:
    """Kronos when requested or available, otherwise the bootstrap baseline."""
    from mizan.forecasting.base import BootstrapForecaster, FallbackForecaster  # noqa: PLC0415

    if settings.engine == "bootstrap":
        return BootstrapForecaster()
    if settings.engine == "auto":
        try:
            import einops  # noqa: F401, PLC0415
            import torch  # noqa: F401, PLC0415
        except ImportError:
            return BootstrapForecaster()
        return FallbackForecaster(KronosForecaster(settings), BootstrapForecaster())
    return KronosForecaster(settings)
