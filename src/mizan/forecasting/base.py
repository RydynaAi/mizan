"""Forecaster protocol, forecast summary and a statistical baseline."""

from __future__ import annotations

import math
from typing import Protocol, runtime_checkable

import numpy as np
import pandas as pd
from pydantic import BaseModel

QUANTILES = (0.1, 0.5, 0.9)


class Forecast(BaseModel):
    """Distribution of simulated closing prices over the next `horizon` trading days."""

    model: str
    horizon: int
    samples: int
    last_close: float
    p10: list[float]
    p50: list[float]
    p90: list[float]
    expected_return: float
    prob_up: float
    p10_return: float
    p90_return: float
    forecast_volatility: float
    historical_volatility: float


@runtime_checkable
class Forecaster(Protocol):
    name: str

    def sample_paths(self, prices: pd.DataFrame, horizon: int, samples: int) -> np.ndarray:
        """Simulated close paths with shape (samples, horizon)."""
        ...


def summarize(
    paths: np.ndarray, prices: pd.DataFrame, model: str, periods_per_year: int = 250
) -> Forecast:
    """Turn simulated close paths into quantile bands and risk statistics."""
    if paths.ndim != 2 or paths.shape[1] == 0:
        raise ValueError("paths must have shape (samples, horizon)")
    last = float(prices["close"].iloc[-1])
    q = np.quantile(paths, QUANTILES, axis=0)
    final = paths[:, -1] / last - 1
    with_start = np.concatenate([np.full((paths.shape[0], 1), last), paths], axis=1)
    path_vol = np.diff(np.log(with_start), axis=1).std(axis=1, ddof=1).mean()
    hist = np.log(prices["close"]).diff().dropna().tail(60).std(ddof=1)
    return Forecast(
        model=model,
        horizon=paths.shape[1],
        samples=paths.shape[0],
        last_close=last,
        p10=q[0].tolist(),
        p50=q[1].tolist(),
        p90=q[2].tolist(),
        expected_return=float(final.mean()),
        prob_up=float((final > 0).mean()),
        p10_return=float(np.quantile(final, 0.1)),
        p90_return=float(np.quantile(final, 0.9)),
        forecast_volatility=float(path_vol * math.sqrt(periods_per_year)),
        historical_volatility=float(hist * math.sqrt(periods_per_year)),
    )


class BootstrapForecaster:
    """Baseline: resamples historical daily log returns. Used when Kronos is unavailable."""

    name = "historical-bootstrap"

    def __init__(self, window: int = 250, seed: int = 0) -> None:
        self.window = window
        self.seed = seed

    def sample_paths(self, prices: pd.DataFrame, horizon: int, samples: int) -> np.ndarray:
        rets = np.log(prices["close"]).diff().dropna().tail(self.window).to_numpy()
        if len(rets) < 20:
            raise ValueError("Need at least 20 daily returns to forecast")
        rng = np.random.default_rng(self.seed)
        draws = rng.choice(rets, size=(samples, horizon), replace=True)
        return float(prices["close"].iloc[-1]) * np.exp(np.cumsum(draws, axis=1))


class FallbackForecaster:
    """Tries the primary forecaster and falls back when it cannot run. `name` reports which ran."""

    def __init__(self, primary: Forecaster, fallback: Forecaster) -> None:
        self.primary = primary
        self.fallback = fallback
        self.name = primary.name
        self.last_error: str | None = None

    def sample_paths(self, prices: pd.DataFrame, horizon: int, samples: int) -> np.ndarray:
        try:
            paths = self.primary.sample_paths(prices, horizon, samples)
            self.name = self.primary.name
            self.last_error = None
        except Exception as exc:
            self.last_error = f"{self.primary.name} unavailable: {exc}"
            self.name = self.fallback.name
            return self.fallback.sample_paths(prices, horizon, samples)
        finally:
            release = getattr(self.primary, "release", None)
            if callable(release):
                release()
        return paths
