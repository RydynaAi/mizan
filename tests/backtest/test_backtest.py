from datetime import date

import pandas as pd
import pytest

from mizan.backtest import (
    BacktestReport,
    BacktestSettings,
    LLMSignal,
    RulesSignal,
    forward_return,
    rebalance_dates,
    run_backtest,
)
from mizan.config import MizanConfig
from mizan.data.cache import DataCache
from mizan.data.models import CompanyProfile
from mizan.data.pit import LookAheadError
from mizan.data.service import MarketData
from tests.conftest import make_prices, make_statements, trading_days

SEEDS = {"^TASI.SR": 1, "1111.SR": 2, "2222.SR": 3, "3333.SR": 4}


class SeededProvider:
    name = "seeded"

    def __init__(self):
        self.frames = {
            t: make_prices(start="2020-01-05", end="2024-12-31", seed=s, drift=0.0002 * s)
            for t, s in SEEDS.items()
        }
        self.max_end_seen: dict[str, date] = {}

    def fetch_prices(self, ticker, start, end):
        df = self.frames[ticker]
        return df.loc[(df.index.date >= start) & (df.index.date <= end)]

    def fetch_statements(self, ticker):
        return make_statements()

    def fetch_profile(self, ticker):
        return CompanyProfile(ticker=ticker, name=ticker, sector="Energy")


class PeekingMarketData(MarketData):
    """Records the latest bar any signal saw, to prove nothing after the signal date leaks."""

    signal_mode = False

    def prices(self, ticker, as_of, lookback_days=None):
        df = super().prices(ticker, as_of, lookback_days)
        if self.signal_mode and len(df):
            assert df.index.max().date() <= as_of
        return df


@pytest.fixture
def md(tmp_path):
    provider = SeededProvider()
    cache = DataCache(tmp_path / "c.duckdb")
    service = PeekingMarketData(MizanConfig(), cache, provider, provider)
    yield service
    cache.close()


def test_rebalance_dates_are_last_trading_day_of_month():
    days = trading_days("2024-01-01", "2024-04-15")
    out = rebalance_dates(days, date(2024, 1, 1), date(2024, 4, 15))
    assert out[:3] == [date(2024, 1, 31), date(2024, 2, 29), date(2024, 3, 31)]
    assert out[-1] == date(2024, 4, 15)


def test_forward_return_enters_next_day():
    prices = make_prices(start="2024-01-01", end="2024-03-31")
    as_of = date(2024, 1, 31)
    entry, exit_, value = forward_return(prices, as_of, 5)
    days = [d.date() for d in prices.index]
    assert entry == days[days.index(as_of) + 1]
    assert exit_ == days[days.index(as_of) + 6]
    expected = prices.loc[pd.Timestamp(exit_), "close"] / prices.loc[pd.Timestamp(entry), "close"]
    assert value == pytest.approx(expected - 1)
    assert forward_return(prices, date(2024, 3, 28), 5) is None


def test_rules_backtest_end_to_end(md, tmp_path):
    settings = BacktestSettings(
        start=date(2023, 1, 1),
        end=date(2024, 6, 30),
        horizons=[21, 63],
        tickers=["1111.SR", "2222.SR", "3333.SR"],
    )
    md.signal_mode = True
    report = run_backtest(md, settings, RulesSignal(), log=lambda _: None)
    assert len(report.dates) == 18
    assert len(report.signals) == 18 * 3
    assert not report.errors
    by_h = {m.horizon: m for m in report.metrics}
    assert by_h[21].observations == 18 * 3
    assert by_h[63].periods == 6
    assert by_h[21].basket_return is not None
    assert 0 <= (by_h[21].hit_rate or 0) <= 1
    for o in report.observations:
        assert o.entry > o.as_of
        assert o.excess == pytest.approx(o.ret - o.benchmark_ret)
    files = report.save(tmp_path / "out")
    assert BacktestReport.model_validate_json(files[0].read_text()).settings == settings
    assert "| 21d |" in files[1].read_text()


def test_point_in_time_guard_rejects_future_bars():
    from mizan.data.pit import PointInTime

    pit = PointInTime(as_of=date(2024, 1, 31))
    with pytest.raises(LookAheadError):
        pit.assert_prices(make_prices(start="2024-01-01", end="2024-02-29"))


def test_llm_signal_uses_rating(md):
    class Result:
        rating = "Negative"
        confidence = 60

    seen = []

    def run(ticker, day):
        seen.append((ticker, day))
        return Result()

    settings = BacktestSettings(
        start=date(2024, 3, 1),
        end=date(2024, 5, 31),
        horizons=[21],
        tickers=["1111.SR"],
    )
    report = run_backtest(md, settings, LLMSignal(run), log=lambda _: None)
    assert seen == [("1111.SR", d) for d in report.dates]
    assert {s.score for s in report.signals} == {-1}
    assert report.metrics[0].strategy_return == 0.0


def test_errors_are_recorded_not_raised(md):
    def boom(md_, ticker, day):
        raise RuntimeError("model down")

    boom.mode = "llm"
    settings = BacktestSettings(
        start=date(2024, 3, 1),
        end=date(2024, 4, 30),
        horizons=[21],
        tickers=["1111.SR"],
    )
    report = run_backtest(md, settings, boom, log=lambda _: None)
    assert report.observations == []
    assert any("model down" in v for v in report.errors.values())


def test_every_months_thins_dates(md):
    settings = BacktestSettings(
        start=date(2023, 1, 1),
        end=date(2023, 12, 31),
        horizons=[63],
        tickers=["1111.SR"],
        every_months=3,
    )
    report = run_backtest(md, settings, RulesSignal(), log=lambda _: None)
    assert len(report.dates) == 4
    assert report.metrics[0].periods == 4


def test_curve_and_drawdown(md):
    from mizan.backtest.engine import _max_drawdown

    assert _max_drawdown([100, 120, 90, 130]) == pytest.approx(-0.25)
    assert _max_drawdown([100, 101]) == 0.0
    settings = BacktestSettings(
        start=date(2023, 1, 1),
        end=date(2023, 12, 31),
        horizons=[21],
        tickers=["1111.SR", "2222.SR"],
    )
    m = run_backtest(md, settings, RulesSignal(), log=lambda _: None).metrics[0]
    assert len(m.curve) == m.periods
    assert m.curve[-1].basket == pytest.approx(100 * (1 + m.basket_return), rel=1e-4)
    assert m.max_drawdown_basket <= 0
