"""Command-line interface: check, analysts, analyze, basket and backtest."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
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


def run_analyze(
    ticker: str, as_of: date, config: MizanConfig, rounds: int | None, lang: str, out_dir: Path
) -> dict:
    """Full pipeline with live progress on stderr; writes JSON, Markdown and HTML."""
    from mizan.graph import MizanGraph, ResearchResult  # noqa: PLC0415
    from mizan.report import build_published, write_outputs  # noqa: PLC0415

    graph = MizanGraph(config)
    result = None
    for item in graph.stream(ticker, as_of, rounds=rounds, language=lang):
        if isinstance(item, ResearchResult):
            result = item
        else:
            detail = f" ({item.detail})" if item.detail else ""
            sys.stderr.write(f"  ✓ {item.label}{detail}\n")
    if result is None:
        raise RuntimeError("The pipeline finished without a report")
    published = build_published(result, config.data.news_display)
    files = write_outputs(published, out_dir)
    return {
        "ticker": ticker,
        "as_of": as_of.isoformat(),
        "rating": result.rating,
        "confidence": result.confidence,
        "files": [str(f) for f in files],
        "warnings": result.warnings,
    }


def run_basket(as_of: date, config: MizanConfig, out_dir: Path, tickers: list[str] | None) -> dict:
    """Pre-generate reports for the basket and update the archive index."""
    from mizan.batch import generate_basket  # noqa: PLC0415

    return generate_basket(config, as_of, out_dir, tickers=tickers)


def run_backtest_cli(args: argparse.Namespace, config: MizanConfig) -> dict:
    """Run the point-in-time backtest in rules or llm mode."""
    from mizan.backtest import BacktestSettings, LLMSignal, RulesSignal, run_backtest  # noqa: PLC0415

    end = args.end
    start = args.start or date(end.year - args.years, end.month, min(end.day, 28))
    tickers = args.tickers or [s.ticker for s in load_basket().stocks]
    settings = BacktestSettings(
        start=start,
        end=end,
        horizons=args.horizons,
        tickers=tickers,
        benchmark=config.data.benchmark_ticker,
        mode=args.mode,
        every_months=args.every,
    )
    md = build_market_data(config)
    if args.mode == "rules":
        signal = RulesSignal()
    else:
        from mizan.graph import MizanGraph  # noqa: PLC0415
        from mizan.llm import create_provider  # noqa: PLC0415
        from mizan.llm.cache import CachingProvider  # noqa: PLC0415

        cache = Path(config.data.cache_dir) / "llm-replay.sqlite"
        graph = MizanGraph(config, llm=CachingProvider(create_provider(config), cache))
        signal = LLMSignal(lambda t, d: graph.run(t, d, language="en"))
    report = run_backtest(md, settings, signal)
    files = report.save(args.out)
    return {
        "files": [str(f) for f in files],
        "metrics": [m.model_dump() for m in report.metrics],
        "errors": report.errors,
    }


def run_hosting(args: argparse.Namespace, parser: argparse.ArgumentParser) -> int:
    """`site`, `archive` and `publish`: build the website and sync with Hugging Face."""
    if args.command == "site":
        from mizan.site import SiteConfig, build_site  # noqa: PLC0415

        cfg = SiteConfig(data=["data/", *(args.data_url or [])], live_space=args.live_space)
        out = build_site(args.dest, args.outputs, args.backtest, cfg)
        sys.stdout.write(f"Website written to {out}\n")
        return 0
    if args.command == "archive":
        if args.action == "pull":
            if not args.dataset:
                parser.error("archive pull needs --dataset")
            from mizan.publish import pull_archive  # noqa: PLC0415

            pull_archive(args.dataset, args.outputs)
        from mizan.batch import rebuild_index  # noqa: PLC0415

        index = rebuild_index(args.outputs)
        sys.stdout.write(f"Archive has {len(index.entries)} report(s)\n")
        return 0
    if args.command == "publish":
        from mizan import publish  # noqa: PLC0415

        if args.outputs and args.dataset:
            url = publish.publish_archive(args.outputs, args.dataset)
            sys.stdout.write(f"Reports uploaded: {url}\n")
        if args.site and args.space:
            url = publish.publish_site(args.site, args.space)
            sys.stdout.write(f"Website uploaded: {url}\n")
        if args.live_space:
            url = publish.publish_live(args.live_folder, args.live_space, args.dataset)
            sys.stdout.write(f"Live analysis Space uploaded: {url}\n")
        return 0
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mizan", description="Mizan research system")
    parser.add_argument("--version", action="version", version=f"mizan {__version__}")
    parser.add_argument("--config", type=Path, default=None, help="Optional YAML config file")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="Fetch data and run all deterministic calculations")
    check.add_argument("ticker", help="Tadawul ticker, for example 2222.SR")
    check.add_argument("--date", type=date.fromisoformat, default=date.today())
    check.add_argument("--out", type=Path, default=None, help="Write JSON here")
    analyze = sub.add_parser("analyze", help="Run the full research pipeline and write reports")
    analyze.add_argument("ticker")
    analyze.add_argument("--date", type=date.fromisoformat, default=date.today())
    analyze.add_argument("--rounds", type=int, default=None, help="Bull vs. bear rounds")
    analyze.add_argument("--lang", choices=["ar", "en", "both"], default=None)
    analyze.add_argument("--out", type=Path, default=Path("outputs"), help="Output folder")
    basket = sub.add_parser("basket", help="Pre-generate reports for the basket (archive)")
    basket.add_argument("--date", type=date.fromisoformat, default=date.today())
    basket.add_argument("--out", type=Path, default=Path("outputs"))
    basket.add_argument("--tickers", nargs="*", default=None, help="Subset of the basket")
    bt = sub.add_parser("backtest", help="Point-in-time backtest of ratings vs. TASI")
    bt.add_argument("--mode", choices=["rules", "llm"], default="rules")
    bt.add_argument("--end", type=date.fromisoformat, default=date.today() - timedelta(days=100))
    bt.add_argument("--start", type=date.fromisoformat, default=None)
    bt.add_argument("--years", type=int, default=3, help="Used when --start is not given")
    bt.add_argument("--horizons", type=int, nargs="+", default=[21, 63])
    bt.add_argument("--every", type=int, default=1, help="Use every Nth month-end")
    bt.add_argument("--tickers", nargs="*", default=None)
    bt.add_argument("--out", type=Path, default=Path("backtest/results"))
    site = sub.add_parser("site", help="Build the static public website")
    site.add_argument("--outputs", type=Path, default=Path("outputs"), help="Report archive")
    site.add_argument("--backtest", type=Path, default=Path("backtest/results"))
    site.add_argument("--dest", type=Path, default=Path("dist/site"))
    site.add_argument("--live-space", default=None, help="HF Space id for live analysis")
    site.add_argument(
        "--data-url",
        action="append",
        default=None,
        help="Extra archive base URL (e.g. a HF dataset), repeatable",
    )
    serve = sub.add_parser("serve", help="Run the website locally with unlimited live analysis")
    serve.add_argument("--outputs", type=Path, default=Path("outputs"))
    serve.add_argument("--port", type=int, default=7860)
    serve.add_argument("--no-browser", action="store_true", help="Do not open the browser")
    pub = sub.add_parser("publish", help="Upload the website and/or reports to Hugging Face")
    pub.add_argument("--site", type=Path, default=None, help="Built website folder")
    pub.add_argument("--space", default=None, help="Static Space id for the website")
    pub.add_argument("--outputs", type=Path, default=None, help="Report archive to upload")
    pub.add_argument("--dataset", default=None, help="Dataset id for the reports")
    pub.add_argument("--live-space", default=None, help="ZeroGPU Space id for live analysis")
    pub.add_argument("--live-folder", type=Path, default=Path("spaces/live"))
    arc = sub.add_parser("archive", help="Maintain the report archive")
    arc.add_argument("action", choices=["pull", "reindex"])
    arc.add_argument("--outputs", type=Path, default=Path("outputs"))
    arc.add_argument("--dataset", default=None, help="Dataset id (for pull)")
    agents = sub.add_parser("analysts", help="Run the data collector and the five analysts")
    agents.add_argument("ticker")
    agents.add_argument("--date", type=date.fromisoformat, default=date.today())
    agents.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    config = load_config(args.config)
    if args.command == "analyze":
        sys.stderr.write(f"Mizan · {args.ticker} · {args.date}\n")
        summary = run_analyze(
            args.ticker, args.date, config, args.rounds, args.lang or config.language, args.out
        )
        sys.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
        sys.stderr.write(f"\n{DISCLAIMER_EN}\n")
        return 0
    if args.command == "serve":
        from mizan.ui.local import run  # noqa: PLC0415

        run(config, args.outputs, args.port, open_browser=not args.no_browser)
        return 0
    if args.command in {"site", "archive", "publish"}:
        return run_hosting(args, parser)
    if args.command in {"basket", "backtest"}:
        if args.command == "basket":
            summary = run_basket(args.date, config, args.out, args.tickers)
        else:
            summary = run_backtest_cli(args, config)
        sys.stdout.write(json.dumps(summary, ensure_ascii=False, indent=2, default=str) + "\n")
        sys.stderr.write(f"\n{DISCLAIMER_EN}\n")
        # a basket where every stock failed is a failed run (shows red in Actions)
        return 1 if args.command == "basket" and summary["failed"] and not summary["done"] else 0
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
