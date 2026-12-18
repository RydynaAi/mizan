"""Command-line interface. `analyze` arrives in Phase 5; `check` verifies data and calculations."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from mizan import DISCLAIMER_EN, __version__
from mizan.basket import load_basket
from mizan.config import MizanConfig, load_config
from mizan.data.cache import DataCache
from mizan.data.providers.rss import RSSProvider
from mizan.data.providers.yahoo import YahooProvider
from mizan.data.service import MarketData
from mizan.finance.analysis import value_company
from mizan.finance.indicators import snapshot
from mizan.finance.returns import trailing_dividends_per_share
from mizan.finance.shariah import inputs_from_statements, screen
from mizan.finance.statements import StatementView


def build_market_data(config: MizanConfig) -> MarketData:
    """Market data service with Yahoo, configured RSS feeds and the local cache."""
    yahoo = YahooProvider()
    cache = DataCache(Path(config.data.cache_dir) / "mizan.duckdb")
    news = [yahoo]
    if config.data.rss_feeds:
        news.append(RSSProvider(config.data.rss_feeds, aliases=load_basket().aliases()))
    return MarketData(config, cache, yahoo, yahoo, news)


def run_check(ticker: str, as_of: date, config: MizanConfig) -> dict:
    """Compute every deterministic output for one ticker and date."""
    md = build_market_data(config)
    profile = md.profile(ticker)
    prices = md.prices(ticker, as_of)
    bench = md.benchmark(as_of)
    statements = md.statements(ticker, as_of)
    valuation = value_company(statements, prices, bench, as_of, config.valuation, profile.sector)
    s = config.shariah
    shariah = screen(
        inputs_from_statements(
            StatementView(statements),
            valuation.multiples.market_cap,
            trailing_dividends_per_share(prices, as_of) or None,
        ),
        denominator=s.denominator,
        max_debt=s.max_interest_bearing_debt_ratio,
        max_cash=s.max_cash_and_interest_securities_ratio,
        max_income=s.max_non_permissible_income_ratio,
    )
    news = md.news(ticker, as_of)
    return {
        "ticker": ticker,
        "as_of": as_of.isoformat(),
        "profile": profile.model_dump(),
        "price_bars": len(prices),
        "benchmark_bars": len(bench),
        "statement_rows": len(statements),
        "latest_statement_period": str(max(statements["period_end"])) if len(statements) else None,
        "indicators": snapshot(prices, config.valuation.trading_days_per_year).model_dump(),
        "valuation": valuation.model_dump(mode="json"),
        "shariah": shariah.model_dump(),
        "news": [n.model_dump(mode="json") for n in news[:10]],
    }


def run_analysts(ticker: str, as_of: date, config: MizanConfig) -> dict:
    """Collect data through MCP and run the five analysts (Phase 3 preview of `analyze`)."""
    import asyncio  # noqa: PLC0415

    from mizan.agents.analysts import (  # noqa: PLC0415
        ForecastAnalyst,
        FundamentalAnalyst,
        NewsAnalyst,
        ShariahScreener,
        TechnicalAnalyst,
    )
    from mizan.agents.data_collector import collect  # noqa: PLC0415
    from mizan.forecasting.kronos import create_forecaster  # noqa: PLC0415
    from mizan.llm import create_provider  # noqa: PLC0415
    from mizan.mcp_server import MizanToolkit, build_server  # noqa: PLC0415
    from mizan.mcp_server.client import MizanToolClient  # noqa: PLC0415
    from mizan.nlp.sentiment import HFSentiment  # noqa: PLC0415

    toolkit = MizanToolkit(build_market_data(config), config, create_forecaster(config.forecast))

    async def gather() -> object:
        async with MizanToolClient(build_server(toolkit)) as client:
            return await collect(client, ticker, as_of)

    bundle = asyncio.run(gather())
    llm = create_provider(config)
    sentiment = HFSentiment(config.sentiment) if config.sentiment.enabled else None
    reports = {}
    for agent in (
        FundamentalAnalyst(llm),
        TechnicalAnalyst(llm),
        ForecastAnalyst(llm),
        NewsAnalyst(llm, sentiment),
        ShariahScreener(llm),
    ):
        reports[agent.name] = agent.run(bundle).model_dump(mode="json")
        if sentiment is not None and isinstance(agent, NewsAnalyst):
            sentiment.release()
    return {
        "ticker": ticker,
        "as_of": as_of.isoformat(),
        "errors": bundle.errors,
        "reports": reports,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mizan", description="Mizan research system")
    parser.add_argument("--version", action="version", version=f"mizan {__version__}")
    parser.add_argument("--config", type=Path, default=None, help="Optional YAML config file")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Fetch data and run all deterministic calculations")
    check.add_argument("ticker", help="Tadawul ticker, for example 2222.SR")
    check.add_argument("--date", type=date.fromisoformat, default=date.today())
    check.add_argument("--out", type=Path, default=None, help="Write JSON here")
    agents = sub.add_parser("analysts", help="Run the data collector and the five analysts")
    agents.add_argument("ticker")
    agents.add_argument("--date", type=date.fromisoformat, default=date.today())
    agents.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    config = load_config(args.config)
    if args.command in {"check", "analysts"}:
        runner = run_check if args.command == "check" else run_analysts
        result = runner(args.ticker, args.date, config)
        text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text + "\n")
        sys.stderr.write(f"\n{DISCLAIMER_EN}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
