from datetime import date

import pytest

from mizan import cli
from mizan.basket import load_basket
from mizan.config import MizanConfig
from mizan.data.cache import DataCache
from mizan.data.service import MarketData
from tests.data.test_service import CountingProvider


def test_basket_covers_requested_sectors():
    basket = load_basket()
    sectors = {s.sector for s in basket.stocks}
    assert {
        "Energy",
        "Banks",
        "Petrochemicals",
        "Telecom",
        "Food",
        "Retail",
        "Mining",
        "Utilities",
        "Health Care",
    } <= sectors
    assert all(s.ticker.endswith(".SR") for s in basket.stocks)
    assert "أرامكو" in basket.aliases()["2222.SR"]


def test_check_runs_end_to_end_offline(tmp_path, monkeypatch):
    provider = CountingProvider()
    config = MizanConfig(data={"cache_dir": tmp_path})

    def fake_build(cfg):
        return MarketData(cfg, DataCache(tmp_path / "c.duckdb"), provider, provider, [])

    monkeypatch.setattr(cli, "build_market_data", fake_build)
    out = cli.run_check("2222.SR", date(2024, 12, 15), config)
    assert out["price_bars"] > 200
    assert out["latest_statement_period"] == "2024-09-30"
    assert out["valuation"]["dcf"] is not None
    assert out["shariah"]["overall"] in {"pass", "fail", "insufficient data"}


def test_version_flag(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--version"])
    assert "mizan" in capsys.readouterr().out
