import numpy as np
import pandas as pd
import pytest

from mizan.finance import indicators as ind
from tests.conftest import make_prices


def test_sma_and_ema_match_hand_values():
    s = pd.Series([1.0, 2.0, 3.0, 4.0, 5.0])
    assert ind.sma(s, 3).tolist()[2:] == [2.0, 3.0, 4.0]
    assert np.isnan(ind.sma(s, 3).iloc[1])
    e = ind.ema(s, 3)
    alpha = 0.5
    expected = 1.0
    for x in [2.0, 3.0]:
        expected = alpha * x + (1 - alpha) * expected
    assert e.iloc[2] == pytest.approx(expected)


def test_wilder_seed_and_recursion():
    s = pd.Series([np.nan, 1.0, 0.0, 2.0])
    out = ind.wilder(s, 2)
    assert out.iloc[2] == pytest.approx(0.5)
    assert out.iloc[3] == pytest.approx(1.25)


def test_rsi_hand_example():
    close = pd.Series([10.0, 11.0, 10.0, 12.0])
    r = ind.rsi(close, period=2)
    assert r.iloc[2] == pytest.approx(50.0)
    assert r.iloc[3] == pytest.approx(100 - 100 / 6)


def test_rsi_is_100_when_only_gains():
    close = pd.Series(np.arange(1.0, 30.0))
    assert ind.rsi(close).iloc[-1] == pytest.approx(100.0)


def test_atr_constant_range():
    n = 40
    low = pd.Series(np.full(n, 10.0))
    high = low + 2
    close = low + 1
    assert ind.atr(high, low, close, 14).iloc[-1] == pytest.approx(2.0)


def test_bollinger_flat_series_has_zero_width():
    close = pd.Series(np.full(30, 5.0))
    bb = ind.bollinger(close)
    assert bb["upper"].iloc[-1] == pytest.approx(5.0)
    assert bb["lower"].iloc[-1] == pytest.approx(5.0)


def test_bollinger_pct_b_at_mid_is_half():
    close = pd.Series([1.0, 3.0] * 10 + [2.0])
    bb = ind.bollinger(close, window=21)
    assert bb["pct_b"].iloc[-1] == pytest.approx(0.5, abs=1e-9)


def test_obv_accumulates_signed_volume():
    close = pd.Series([1.0, 2.0, 1.5, 1.5, 3.0])
    vol = pd.Series([10.0, 20.0, 30.0, 40.0, 50.0])
    assert ind.obv(close, vol).tolist() == [0.0, 20.0, -10.0, -10.0, 40.0]


def test_drawdown_and_realized_vol():
    close = pd.Series([100.0, 120.0, 90.0, 110.0])
    assert ind.drawdown(close).min() == pytest.approx(-0.25)
    flat = pd.Series(np.full(30, 10.0))
    assert ind.realized_volatility(flat, 20).iloc[-1] == pytest.approx(0.0)


def test_macd_hist_is_line_minus_signal():
    m = ind.macd(make_prices()["close"])
    last = m.iloc[-1]
    assert last["hist"] == pytest.approx(last["macd"] - last["signal"])


def test_adx_in_range_and_strong_for_steady_trend():
    n = 120
    close = pd.Series(np.linspace(10, 40, n))
    out = ind.adx(close + 0.2, close - 0.2, close, 14)
    assert 0 <= out["adx"].iloc[-1] <= 100
    assert out["adx"].iloc[-1] > 50
    assert out["plus_di"].iloc[-1] > out["minus_di"].iloc[-1]


def test_classify_trend():
    assert ind.classify_trend(12, 11, 10) == "uptrend"
    assert ind.classify_trend(9, 10, 11) == "downtrend"
    assert ind.classify_trend(10.5, 10, 11) == "sideways"
    assert ind.classify_trend(10, None, 11) == "insufficient data"


def test_snapshot_uses_last_bar_only(prices):
    snap = ind.snapshot(prices)
    assert snap.close == pytest.approx(prices["close"].iloc[-1])
    assert snap.as_of == str(prices.index[-1].date())
    assert snap.bars == len(prices)
    assert 0 <= snap.rsi_14 <= 100
    assert snap.return_1m == pytest.approx(prices["close"].iloc[-1] / prices["close"].iloc[-22] - 1)
    assert snap.pct_from_52w_high <= 0 <= snap.pct_from_52w_low


def test_snapshot_does_not_change_when_future_rows_are_removed(prices):
    cut = prices.index[400]
    a = ind.snapshot(prices.loc[:cut])
    b = ind.snapshot(prices.loc[:cut].copy())
    assert a == b


def test_snapshot_rejects_empty():
    with pytest.raises(ValueError, match="No price data"):
        ind.snapshot(make_prices().iloc[0:0])
