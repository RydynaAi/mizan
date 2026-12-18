"""Backtest engine.

Signals are produced only from data that `MarketData` returns for the signal date, which
already enforces the point-in-time rules (prices up to the close, statements after their
disclosure deadline, news before the cutoff). Forward returns are measured separately from
the full price history, entering at the close of the next trading day, so a signal never
trades on the bar it was computed from.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, Protocol

import pandas as pd
from pydantic import BaseModel, Field

from mizan import DISCLAIMER_EN
from mizan.agents.schemas import RATING_SCORE
from mizan.data.service import MarketData
from mizan.finance.indicators import rsi, sma
from mizan.finance.returns import total_return

Mode = Literal["rules", "llm"]
SCORE_RATING = {v: k for k, v in RATING_SCORE.items()}


class Signal(BaseModel):
    ticker: str
    as_of: date
    rating: str
    score: int = Field(ge=-2, le=2)
    confidence: int | None = None
    detail: dict[str, Any] = Field(default_factory=dict)


class SignalSource(Protocol):
    mode: Mode

    def __call__(self, md: MarketData, ticker: str, as_of: date) -> Signal: ...


class RulesSignal:
    """Transparent price-only baseline: trend, 12-1 momentum and RSI extremes.

    It is the yardstick the LLM pipeline must beat, and it runs in seconds for the full basket.
    """

    mode: Mode = "rules"

    def __call__(self, md: MarketData, ticker: str, as_of: date) -> Signal:
        prices = md.prices(ticker, as_of)
        close = prices["close"].astype(float)
        parts: dict[str, int] = {}
        if len(close) >= 200:
            parts["trend"] = 1 if close.iloc[-1] > sma(close, 200).iloc[-1] else -1
        if len(close) >= 253:
            momentum = close.iloc[-22] / close.iloc[-253] - 1
            parts["momentum_12_1"] = 1 if momentum > 0 else -1
        if len(close) >= 15:
            value = rsi(close, 14).iloc[-1]
            if not math.isnan(value):
                parts["rsi"] = -1 if value > 70 else 1 if value < 30 else 0
        raw = sum(parts.values())
        score = 2 if raw >= 2 else -2 if raw <= -2 else raw
        return Signal(
            ticker=ticker, as_of=as_of, rating=SCORE_RATING[score], score=score, detail=parts
        )


class LLMSignal:
    """Runs the full research graph on each date. Use with a replay cache for reruns."""

    mode: Mode = "llm"

    def __init__(self, run: Callable[[str, date], Any]) -> None:
        self.run = run

    def __call__(self, md: MarketData, ticker: str, as_of: date) -> Signal:
        result = self.run(ticker, as_of)
        return Signal(
            ticker=ticker,
            as_of=as_of,
            rating=result.rating,
            score=RATING_SCORE[result.rating],
            confidence=result.confidence,
        )


class BacktestSettings(BaseModel):
    start: date
    end: date
    horizons: list[int] = Field(default_factory=lambda: [21, 63])
    tickers: list[str]
    benchmark: str = "^TASI.SR"
    mode: Mode = "rules"
    every_months: int = Field(1, ge=1, description="Use every Nth month-end (thins LLM runs)")


class Observation(BaseModel):
    ticker: str
    as_of: date
    horizon: int
    rating: str
    score: int
    confidence: int | None = None
    entry: date
    exit: date
    ret: float
    benchmark_ret: float
    excess: float


class CurvePoint(BaseModel):
    """Value of 100 riyals at the end of each holding period."""

    date: date
    strategy: float
    basket: float
    benchmark: float


class HorizonMetrics(BaseModel):
    horizon: int
    observations: int
    directional_signals: int
    hit_rate: float | None = Field(
        None, description="Share of non-neutral signals whose excess return had the same sign"
    )
    hit_rate_positive: float | None = Field(
        None, description="Share of positive ratings that beat the benchmark"
    )
    hit_rate_negative: float | None = Field(
        None, description="Share of negative ratings that lagged the benchmark"
    )
    mean_excess_positive: float | None = None
    mean_excess_negative: float | None = None
    rank_ic: float | None = Field(
        None, description="Mean per-date Spearman correlation of score and excess return"
    )
    periods: int = Field(0, description="Non-overlapping holding periods used for compounding")
    strategy_return: float | None = Field(
        None, description="Compounded equal-weight return of positive-rated names"
    )
    basket_return: float | None = Field(
        None, description="Compounded equal-weight return of every name (buy and hold)"
    )
    benchmark_return: float | None = Field(None, description="Compounded TASI return")
    max_drawdown_strategy: float | None = None
    max_drawdown_basket: float | None = None
    max_drawdown_benchmark: float | None = None
    curve: list[CurvePoint] = Field(default_factory=list)


class BacktestReport(BaseModel):
    settings: BacktestSettings
    generated_at: datetime
    dates: list[date]
    signals: list[Signal]
    observations: list[Observation]
    metrics: list[HorizonMetrics]
    errors: dict[str, str] = Field(default_factory=dict)
    disclaimer: str = DISCLAIMER_EN

    def save(self, folder: str | Path, stem: str | None = None) -> list[Path]:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        stem = stem or f"{self.settings.mode}-{self.settings.start}-{self.settings.end}"
        json_path = folder / f"{stem}.json"
        json_path.write_text(self.model_dump_json(indent=2), encoding="utf-8")
        md_path = folder / f"{stem}.md"
        md_path.write_text(self.markdown(), encoding="utf-8")
        return [json_path, md_path]

    def markdown(self) -> str:
        s = self.settings

        def pct(value: float | None) -> str:
            return "n/a" if value is None else f"{value * 100:.2f}%"

        def num(value: float | None) -> str:
            return "n/a" if value is None else f"{value:.3f}"

        lines = [
            f"# Mizan backtest ({s.mode} mode)",
            "",
            f"- Period: {s.start} to {s.end}, {len(self.dates)} month-end signal dates "
            f"(every {s.every_months} month(s))",
            f"- Tickers: {', '.join(s.tickers)}",
            f"- Benchmark: {s.benchmark}",
            "- Entry at the close of the next trading day after each signal date; "
            "dividends reinvested.",
            "",
            "| Horizon | Obs. | Hit rate | Excess (positive) | Excess (negative) | Rank IC "
            "| Periods | Strategy | Basket | TASI |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for m in self.metrics:
            lines.append(
                f"| {m.horizon}d | {m.observations} | {pct(m.hit_rate)} "
                f"| {pct(m.mean_excess_positive)} | {pct(m.mean_excess_negative)} "
                f"| {num(m.rank_ic)} | {m.periods} | {pct(m.strategy_return)} "
                f"| {pct(m.basket_return)} | {pct(m.benchmark_return)} |"
            )
        if self.errors:
            lines += ["", "## Errors", ""]
            lines += [f"- {k}: {v}" for k, v in sorted(self.errors.items())]
        lines += ["", f"_{self.disclaimer}_", ""]
        return "\n".join(lines)


def rebalance_dates(
    trading_days: Sequence[date] | pd.DatetimeIndex, start: date, end: date
) -> list[date]:
    """Last trading day of each calendar month between `start` and `end`."""
    days = pd.Series(sorted({pd.Timestamp(d).date() for d in trading_days}))
    days = days[(days >= start) & (days <= end)]
    if days.empty:
        return []
    months = days.map(lambda d: (d.year, d.month))
    return list(days.groupby(months).max())


def forward_return(
    prices: pd.DataFrame, as_of: date, horizon: int
) -> tuple[date, date, float] | None:
    """Total return from the next trading day's close to `horizon` trading days later."""
    days = [d.date() for d in pd.DatetimeIndex(prices.index)]
    after = [i for i, d in enumerate(days) if d > as_of]
    if not after or after[0] + horizon >= len(days):
        return None
    entry, exit_ = days[after[0]], days[after[0] + horizon]
    value = total_return(prices, entry, exit_)
    return None if value is None else (entry, exit_, value)


def _metrics(
    obs: list[Observation], dates: list[date], horizon: int, every_months: int = 1
) -> HorizonMetrics:
    rows = [o for o in obs if o.horizon == horizon]
    metrics = HorizonMetrics(horizon=horizon, observations=len(rows), directional_signals=0)
    if not rows:
        return metrics
    df = pd.DataFrame([o.model_dump() for o in rows])
    directional = df[df["score"] != 0]
    metrics.directional_signals = len(directional)
    if len(directional):
        same = (directional["score"] > 0) == (directional["excess"] > 0)
        metrics.hit_rate = float(same.mean())
    pos, neg = df[df["score"] > 0], df[df["score"] < 0]
    metrics.hit_rate_positive = float((pos["excess"] > 0).mean()) if len(pos) else None
    metrics.hit_rate_negative = float((neg["excess"] < 0).mean()) if len(neg) else None
    metrics.mean_excess_positive = float(pos["excess"].mean()) if len(pos) else None
    metrics.mean_excess_negative = float(neg["excess"].mean()) if len(neg) else None
    ics = []
    for _, group in df.groupby("as_of"):
        if len(group) >= 3 and group["score"].nunique() > 1:
            ics.append(group["score"].rank().corr(group["excess"].rank()))
    ics = [x for x in ics if not math.isnan(x)]
    metrics.rank_ic = float(sum(ics) / len(ics)) if ics else None

    step = max(1, round(horizon / (21 * every_months)))
    chosen = set(dates[::step])
    strategy = basket = bench = 1.0
    curve: list[CurvePoint] = []
    for _, group in df[df["as_of"].isin(chosen)].groupby("as_of"):
        longs = group[group["score"] > 0]
        strategy *= 1 + (float(longs["ret"].mean()) if len(longs) else 0.0)
        basket *= 1 + float(group["ret"].mean())
        bench *= 1 + float(group["benchmark_ret"].iloc[0])
        curve.append(
            CurvePoint(
                date=max(group["exit"]),
                strategy=round(100 * strategy, 4),
                basket=round(100 * basket, 4),
                benchmark=round(100 * bench, 4),
            )
        )
    if curve:
        metrics.periods = len(curve)
        metrics.strategy_return = strategy - 1
        metrics.basket_return = basket - 1
        metrics.benchmark_return = bench - 1
        metrics.curve = curve
        for name in ("strategy", "basket", "benchmark"):
            values = [100.0, *(getattr(p, name) for p in curve)]
            setattr(metrics, f"max_drawdown_{name}", _max_drawdown(values))
    return metrics


def _max_drawdown(values: list[float]) -> float:
    """Largest peak-to-trough fall, as a negative fraction (0 when it never fell)."""
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst


def run_backtest(
    md: MarketData,
    settings: BacktestSettings,
    signal: SignalSource,
    *,
    log: Callable[[str], Any] = sys.stderr.write,
) -> BacktestReport:
    """Generate a signal per ticker and month-end, then score it on forward returns."""
    buffer = int(max(settings.horizons) * 1.6) + 10
    eval_end = min(settings.end + timedelta(days=buffer), date.today())
    lookback = (eval_end - settings.start).days + 30
    bench = md.prices(settings.benchmark, eval_end, lookback_days=lookback)
    dates = rebalance_dates(bench.index, settings.start, settings.end)[:: settings.every_months]
    errors: dict[str, str] = {}
    history: dict[str, pd.DataFrame] = {}
    for ticker in settings.tickers:
        try:
            history[ticker] = md.prices(ticker, eval_end, lookback_days=lookback)
        except Exception as exc:
            errors[ticker] = f"{type(exc).__name__}: {exc}"
    signals: list[Signal] = []
    observations: list[Observation] = []
    for i, day in enumerate(dates, 1):
        log(f"[{i}/{len(dates)}] {day}\n")
        for ticker, prices in history.items():
            try:
                sig = signal(md, ticker, day)
            except Exception as exc:
                errors[f"{ticker}@{day}"] = f"{type(exc).__name__}: {exc}"
                continue
            signals.append(sig)
            for h in settings.horizons:
                fwd = forward_return(prices, day, h)
                ref = forward_return(bench, day, h)
                if fwd is None or ref is None:
                    continue
                observations.append(
                    Observation(
                        ticker=ticker,
                        as_of=day,
                        horizon=h,
                        rating=sig.rating,
                        score=sig.score,
                        confidence=sig.confidence,
                        entry=fwd[0],
                        exit=fwd[1],
                        ret=fwd[2],
                        benchmark_ret=ref[2],
                        excess=fwd[2] - ref[2],
                    )
                )
    return BacktestReport(
        settings=settings,
        generated_at=datetime.now(UTC),
        dates=dates,
        signals=signals,
        observations=observations,
        metrics=[
            _metrics(observations, dates, h, settings.every_months) for h in settings.horizons
        ],
        errors=errors,
    )
