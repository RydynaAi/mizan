import asyncio
from datetime import date, timedelta

import numpy as np
import pytest
from fastmcp.exceptions import ToolError

from mizan.config import MizanConfig
from mizan.data.cache import DataCache
from mizan.data.service import MarketData
from mizan.forecasting.base import BootstrapForecaster, summarize
from mizan.mcp_server import MizanToolkit, build_server
from mizan.mcp_server.client import OUTPUT_TYPES, MizanToolClient
from tests.data.test_service import CountingProvider, StaticNews

AS_OF = date(2024, 12, 15)
TOOLS = set(OUTPUT_TYPES)


@pytest.fixture
def toolkit(tmp_path):
    provider = CountingProvider()
    cache = DataCache(tmp_path / "c.duckdb")
    md = MarketData(MizanConfig(), cache, provider, provider, [StaticNews()])
    yield MizanToolkit(md, MizanConfig())
    cache.close()


def ids(output):
    return {f.id for f in output.facts}


def test_price_history_is_point_in_time(toolkit):
    out = toolkit.get_price_history("2222.SR", AS_OF, 200)
    assert out.bars[-1].date <= AS_OF
    assert out.benchmark_bars
    assert {"price.close", "price.bars"} <= ids(out)
    close = next(f for f in out.facts if f.id == "price.close")
    assert close.value == pytest.approx(out.bars[-1].close)


def test_fundamentals_only_use_published_statements(toolkit):
    early = toolkit.get_fundamentals("2222.SR", date(2024, 5, 15))
    assert early.latest_period == date(2024, 3, 31)
    late = toolkit.get_fundamentals("2222.SR", AS_OF)
    assert late.latest_period == date(2024, 9, 30)
    assert "fund.roe" in ids(late)
    assert "stmt.revenue.2023" in ids(late)


def test_news_outputs_sources_and_respects_date(toolkit):
    out = toolkit.get_news("2222.SR", date.today())
    assert out.display == "gist"
    assert {s.id for s in out.sources} == {h.source_id for h in out.items}
    assert all(h.published_at <= date.today().isoformat() + "T23:59:59+03:00" for h in out.items)


def test_indicators_and_valuation_facts(toolkit):
    ind = toolkit.compute_indicators("2222.SR", AS_OF)
    assert {"ind.rsi_14", "ind.trend", "ind.realized_vol_20"} <= ids(ind)
    val = toolkit.compute_valuation("2222.SR", AS_OF)
    assert {"val.wacc", "val.dcf_value_per_share", "val.dcf_range_low", "val.pe_ttm"} <= ids(val)
    low = next(f.value for f in val.facts if f.id == "val.dcf_range_low")
    high = next(f.value for f in val.facts if f.id == "val.dcf_range_high")
    mid = next(f.value for f in val.facts if f.id == "val.dcf_value_per_share")
    assert low <= mid <= high


def test_shariah_with_overrides(toolkit, tmp_path):
    base = toolkit.shariah_screen("2222.SR", AS_OF)
    assert "shariah.overall" in ids(base)
    assert any("not a fatwa" in n for n in base.notes)
    path = tmp_path / "overrides.yaml"
    path.write_text('"2222.SR":\n  interest_bearing_debt: 0\n')
    toolkit.config.data.shariah_overrides_path = path
    out = toolkit.shariah_screen("2222.SR", AS_OF)
    assert out.screen.screens[0].ratio == 0


def test_forecast_shape_and_ordering(toolkit):
    out = toolkit.forecast("2222.SR", AS_OF, horizon_days=10, samples=200)
    fc = out.forecast
    assert len(fc.p50) == 10
    assert all(a <= b <= c for a, b, c in zip(fc.p10, fc.p50, fc.p90, strict=True))
    assert 0 <= fc.prob_up <= 1
    with pytest.raises(ValueError, match="horizon"):
        toolkit.forecast("2222.SR", AS_OF, horizon_days=0)


def test_future_dates_are_rejected(toolkit):
    with pytest.raises(ValueError, match="future"):
        toolkit.get_price_history("2222.SR", date.today() + timedelta(days=1))


def test_bootstrap_is_reproducible_and_summary_is_consistent():
    from tests.conftest import make_prices

    prices = make_prices()
    f = BootstrapForecaster(seed=3)
    a = f.sample_paths(prices, 5, 50)
    assert np.array_equal(a, f.sample_paths(prices, 5, 50))
    s = summarize(a, prices, f.name)
    assert s.horizon == 5
    assert s.samples == 50
    assert s.last_close == pytest.approx(prices["close"].iloc[-1])


def test_mcp_server_lists_and_calls_all_tools(toolkit):
    server = build_server(toolkit)

    async def run():
        async with MizanToolClient(server) as client:
            assert set(await client.list_tools()) == TOOLS
            outputs = {}
            for tool in TOOLS:
                kwargs = {"samples": 16} if tool == "forecast_kronos" else {}
                as_of = date.today() if tool == "get_news" else AS_OF
                outputs[tool] = await client.call(tool, "2222.SR", as_of, **kwargs)
            return outputs

    outputs = asyncio.run(run())
    for tool, out in outputs.items():
        assert isinstance(out, OUTPUT_TYPES[tool])
        assert out.ticker == "2222.SR"


def test_mcp_rejects_bad_input(toolkit):
    server = build_server(toolkit)

    async def run(args):
        from fastmcp import Client

        async with Client(server) as c:
            await c.call_tool("get_price_history", args)

    with pytest.raises(ToolError):
        asyncio.run(run({"ticker": "AAPL", "as_of": "2024-01-01"}))
    with pytest.raises(ToolError):
        asyncio.run(run({"ticker": "2222.SR", "as_of": "2999-01-01"}))


def test_standalone_server_over_stdio(tmp_path):
    import sys

    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport

    transport = StdioTransport(
        command=sys.executable,
        args=["-m", "mizan.mcp_server"],
        env={"MIZAN_DATA__CACHE_DIR": str(tmp_path)},
    )

    async def run():
        async with Client(transport) as c:
            return {t.name for t in await c.list_tools()}

    assert asyncio.run(run()) == TOOLS
