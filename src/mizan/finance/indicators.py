"""Technical indicators implemented with pandas, using Wilder smoothing where standard."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from pydantic import BaseModel


def sma(series: pd.Series, window: int) -> pd.Series:
    return series.rolling(window, min_periods=window).mean()


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False, min_periods=span).mean()


def wilder(series: pd.Series, period: int) -> pd.Series:
    """Wilder's smoothing, seeded with the simple mean of the first `period` values."""
    values = series.to_numpy(dtype=float)
    out = np.full(len(values), np.nan)
    valid = np.flatnonzero(~np.isnan(values))
    if len(valid) < period:
        return pd.Series(out, index=series.index)
    start = valid[0]
    seed_end = start + period
    out[seed_end - 1] = values[start:seed_end].mean()
    for i in range(seed_end, len(values)):
        out[i] = (out[i - 1] * (period - 1) + values[i]) / period
    return pd.Series(out, index=series.index)


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = wilder(delta.clip(lower=0), period)
    loss = wilder((-delta).clip(lower=0), period)
    rs = gain / loss
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0).where(gain.notna())


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def bollinger(close: pd.Series, window: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, window)
    std = close.rolling(window, min_periods=window).std(ddof=0)
    upper, lower = mid + k * std, mid - k * std
    return pd.DataFrame(
        {"mid": mid, "upper": upper, "lower": lower, "pct_b": (close - lower) / (upper - lower)}
    )


def true_range(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    prev = close.shift(1)
    return (
        pd.concat([high - low, (high - prev).abs(), (low - prev).abs()], axis=1)
        .max(axis=1, skipna=False)
        .fillna(high - low)
    )


def atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.Series:
    return wilder(true_range(high, low, close), period)


def adx(high: pd.Series, low: pd.Series, close: pd.Series, period: int = 14) -> pd.DataFrame:
    up = high.diff()
    down = -low.diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=high.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=high.index)
    plus_dm.iloc[0] = minus_dm.iloc[0] = np.nan
    tr = true_range(high, low, close)
    tr.iloc[0] = np.nan
    atr_ = wilder(tr, period)
    plus_di = 100 * wilder(plus_dm, period) / atr_
    minus_di = 100 * wilder(minus_dm, period) / atr_
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
    return pd.DataFrame({"plus_di": plus_di, "minus_di": minus_di, "adx": wilder(dx, period)})


def obv(close: pd.Series, volume: pd.Series) -> pd.Series:
    direction = np.sign(close.diff()).fillna(0.0)
    return (direction * volume).cumsum()


def log_returns(close: pd.Series) -> pd.Series:
    return np.log(close / close.shift(1))


def realized_volatility(
    close: pd.Series, window: int = 20, periods_per_year: int = 250
) -> pd.Series:
    return log_returns(close).rolling(window, min_periods=window).std() * math.sqrt(
        periods_per_year
    )


def drawdown(close: pd.Series) -> pd.Series:
    return close / close.cummax() - 1.0


def amihud_illiquidity(close: pd.Series, volume: pd.Series, window: int = 60) -> float | None:
    """Mean of |return| / traded value over the window, scaled by 1e6 (per million SAR)."""
    traded = close * volume
    ratio = (close.pct_change().abs() / traded.replace(0, np.nan)).tail(window).dropna()
    return float(ratio.mean() * 1e6) if not ratio.empty else None


class IndicatorSnapshot(BaseModel):
    """Latest indicator values on the analysis date."""

    as_of: str
    close: float
    sma_20: float | None = None
    sma_50: float | None = None
    sma_200: float | None = None
    ema_12: float | None = None
    ema_26: float | None = None
    rsi_14: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_hist: float | None = None
    bb_upper: float | None = None
    bb_lower: float | None = None
    bb_pct_b: float | None = None
    atr_14: float | None = None
    atr_pct: float | None = None
    adx_14: float | None = None
    plus_di: float | None = None
    minus_di: float | None = None
    obv_slope_20: float | None = None
    realized_vol_20: float | None = None
    realized_vol_60: float | None = None
    return_1m: float | None = None
    return_3m: float | None = None
    return_6m: float | None = None
    return_12m: float | None = None
    max_drawdown_12m: float | None = None
    pct_from_52w_high: float | None = None
    pct_from_52w_low: float | None = None
    avg_volume_20: float | None = None
    avg_traded_value_20: float | None = None
    amihud_illiquidity_60: float | None = None
    trend: str = "insufficient data"
    bars: int = 0


def snapshot(prices: pd.DataFrame, periods_per_year: int = 250) -> IndicatorSnapshot:
    """Compute every indicator on point-in-time filtered daily bars and return the last values."""
    if prices.empty:
        raise ValueError("No price data")
    close, high, low, vol = prices["close"], prices["high"], prices["low"], prices["volume"]
    m = macd(close)
    bb = bollinger(close)
    ad = adx(high, low, close)
    atr_ = atr(high, low, close)
    obv_ = obv(close, vol)
    last = float(close.iloc[-1])
    year = close.tail(periods_per_year)

    def at(series: pd.Series) -> float | None:
        value = series.iloc[-1] if len(series) else np.nan
        return None if pd.isna(value) else float(value)

    def ret(days: int) -> float | None:
        return float(last / close.iloc[-days - 1] - 1) if len(close) > days else None

    sma50, sma200 = at(sma(close, 50)), at(sma(close, 200))
    obv_slope = None
    if len(obv_) >= 20:
        y = obv_.tail(20).to_numpy(dtype=float)
        obv_slope = float(np.polyfit(np.arange(20), y, 1)[0])

    snap = IndicatorSnapshot(
        as_of=str(pd.Timestamp(prices.index[-1]).date()),
        close=last,
        sma_20=at(sma(close, 20)),
        sma_50=sma50,
        sma_200=sma200,
        ema_12=at(ema(close, 12)),
        ema_26=at(ema(close, 26)),
        rsi_14=at(rsi(close)),
        macd=at(m["macd"]),
        macd_signal=at(m["signal"]),
        macd_hist=at(m["hist"]),
        bb_upper=at(bb["upper"]),
        bb_lower=at(bb["lower"]),
        bb_pct_b=at(bb["pct_b"]),
        atr_14=at(atr_),
        adx_14=at(ad["adx"]),
        plus_di=at(ad["plus_di"]),
        minus_di=at(ad["minus_di"]),
        obv_slope_20=obv_slope,
        realized_vol_20=at(realized_volatility(close, 20, periods_per_year)),
        realized_vol_60=at(realized_volatility(close, 60, periods_per_year)),
        return_1m=ret(21),
        return_3m=ret(63),
        return_6m=ret(126),
        return_12m=ret(250),
        max_drawdown_12m=float(drawdown(year).min()),
        pct_from_52w_high=float(last / year.max() - 1),
        pct_from_52w_low=float(last / year.min() - 1),
        avg_volume_20=at(vol.rolling(20, min_periods=20).mean()),
        avg_traded_value_20=at((close * vol).rolling(20, min_periods=20).mean()),
        amihud_illiquidity_60=amihud_illiquidity(close, vol),
        bars=len(close),
    )
    if snap.atr_14 is not None:
        snap.atr_pct = snap.atr_14 / last
    snap.trend = classify_trend(last, sma50, sma200)
    return snap


def classify_trend(close: float, sma50: float | None, sma200: float | None) -> str:
    """Rule-based trend label from price versus its 50 and 200 day averages."""
    if sma50 is None or sma200 is None:
        return "insufficient data"
    if close > sma50 > sma200:
        return "uptrend"
    if close < sma50 < sma200:
        return "downtrend"
    return "sideways"
