"""Tool implementations. The MCP server exposes these; tests call them directly too."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import yaml

from mizan.config import MizanConfig
from mizan.data.service import MarketData
from mizan.facts import FactSet, Source, Unit
from mizan.finance.analysis import value_company
from mizan.finance.indicators import snapshot
from mizan.finance.ratios import compute_ratios
from mizan.finance.returns import trailing_dividends_per_share
from mizan.finance.shariah import inputs_from_statements, screen
from mizan.finance.statements import StatementView
from mizan.forecasting.base import BootstrapForecaster, Forecaster, summarize
from mizan.mcp_server import schemas as s

INDICATOR_FACTS: dict[str, tuple[str, Unit]] = {
    "close": ("Closing price", "SAR/share"),
    "sma_50": ("50-day simple moving average", "SAR/share"),
    "sma_200": ("200-day simple moving average", "SAR/share"),
    "rsi_14": ("14-day RSI", "index"),
    "macd": ("MACD line", "index"),
    "macd_signal": ("MACD signal line", "index"),
    "macd_hist": ("MACD histogram", "index"),
    "bb_pct_b": ("Bollinger %B", "ratio"),
    "atr_pct": ("14-day ATR as share of price", "ratio"),
    "adx_14": ("14-day ADX", "index"),
    "realized_vol_20": ("20-day realized volatility, annualized", "ratio"),
    "realized_vol_60": ("60-day realized volatility, annualized", "ratio"),
    "return_1m": ("1-month price return", "ratio"),
    "return_3m": ("3-month price return", "ratio"),
    "return_6m": ("6-month price return", "ratio"),
    "return_12m": ("12-month price return", "ratio"),
    "max_drawdown_12m": ("Maximum drawdown over 12 months", "ratio"),
    "pct_from_52w_high": ("Distance from 52-week high", "ratio"),
    "pct_from_52w_low": ("Distance from 52-week low", "ratio"),
    "avg_traded_value_20": ("20-day average traded value", "SAR"),
    "amihud_illiquidity_60": ("Amihud illiquidity (per SAR million)", "ratio"),
    "trend": ("Trend classification", "text"),
}

RATIO_FACTS: dict[str, tuple[str, Unit]] = {
    "revenue_ttm": ("Revenue, trailing twelve months", "SAR"),
    "net_income_ttm": ("Net income, trailing twelve months", "SAR"),
    "ebitda_ttm": ("EBITDA, trailing twelve months", "SAR"),
    "gross_margin": ("Gross margin", "ratio"),
    "operating_margin": ("Operating margin", "ratio"),
    "net_margin": ("Net margin", "ratio"),
    "roe": ("Return on equity", "ratio"),
    "roa": ("Return on assets", "ratio"),
    "debt_to_equity": ("Debt to equity", "x"),
    "net_debt": ("Net debt", "SAR"),
    "net_debt_to_ebitda": ("Net debt to EBITDA", "x"),
    "interest_coverage": ("Interest coverage (operating income / interest)", "x"),
    "current_ratio": ("Current ratio", "x"),
    "revenue_growth_yoy": ("Revenue growth, latest fiscal year", "ratio"),
    "net_income_growth_yoy": ("Net income growth, latest fiscal year", "ratio"),
    "revenue_cagr_3y": ("Revenue CAGR, 3 years", "ratio"),
    "fcf_ttm": ("Free cash flow, trailing twelve months", "SAR"),
    "fcf_margin": ("Free cash flow margin", "ratio"),
}

MULTIPLE_FACTS: dict[str, tuple[str, Unit]] = {
    "market_cap": ("Market capitalization", "SAR"),
    "enterprise_value": ("Enterprise value", "SAR"),
    "pe_ttm": ("Price to earnings, TTM", "x"),
    "pb": ("Price to book", "x"),
    "ps_ttm": ("Price to sales, TTM", "x"),
    "ev_ebitda": ("EV to EBITDA", "x"),
    "dividend_yield_ttm": ("Dividend yield, TTM", "ratio"),
    "fcf_yield": ("Free cash flow yield", "ratio"),
}


class MizanToolkit:
    """Deterministic tools over point-in-time market data."""

    def __init__(
        self, market_data: MarketData, config: MizanConfig, forecaster: Forecaster | None = None
    ) -> None:
        self.md = market_data
        self.config = config
        self.forecaster = forecaster or BootstrapForecaster()

    def _check_date(self, as_of: date) -> None:
        if as_of > date.today():
            raise ValueError(f"Analysis date {as_of} is in the future")

    def get_price_history(
        self, ticker: str, as_of: date, lookback_days: int = 365
    ) -> s.PriceHistoryOutput:
        self._check_date(as_of)
        prices = self.md.prices(ticker, as_of, lookback_days)
        if prices.empty:
            raise ValueError(f"No prices for {ticker} on or before {as_of}")
        bench = self.md.benchmark(as_of, lookback_days)
        facts = FactSet()
        src = "yahoo:history"
        last = prices.iloc[-1]
        facts.add(
            "price.close",
            "Closing price",
            float(last["close"]),
            "SAR/share",
            as_of,
            src,
            period=str(prices.index[-1].date()),
        )
        facts.add(
            "price.high_period",
            f"Highest close, last {lookback_days} days",
            float(prices["close"].max()),
            "SAR/share",
            as_of,
            src,
        )
        facts.add(
            "price.low_period",
            f"Lowest close, last {lookback_days} days",
            float(prices["close"].min()),
            "SAR/share",
            as_of,
            src,
        )
        facts.add("price.bars", "Trading days in window", float(len(prices)), "count", as_of, src)
        notes = (
            []
            if not bench.empty
            else [f"Benchmark {self.config.data.benchmark_ticker} unavailable"]
        )
        return s.PriceHistoryOutput(
            ticker=ticker,
            as_of=as_of,
            bars=_bars(prices),
            benchmark=self.config.data.benchmark_ticker,
            benchmark_bars=_bars(bench),
            facts=facts.facts,
            notes=notes,
        )

    def get_fundamentals(self, ticker: str, as_of: date) -> s.FundamentalsOutput:
        self._check_date(as_of)
        profile = self.md.profile(ticker)
        rows = self.md.statements(ticker, as_of)
        view = StatementView(rows)
        ratios = compute_ratios(view)
        facts = FactSet()
        for key, (label, unit) in RATIO_FACTS.items():
            facts.add(
                f"fund.{key}",
                label,
                getattr(ratios, key),
                unit,
                as_of,
                "mizan:finance.ratios",
                method=ratios.inputs.get(key.removesuffix("_ttm")),
            )
        summary = []
        for key in (
            "revenue",
            "gross_profit",
            "operating_income",
            "net_income",
            "free_cash_flow",
            "total_debt",
            "equity",
        ):
            series = view.series(key, "annual")
            if not series.empty:
                summary.append(
                    s.StatementLine(
                        item=key, values={str(k): float(v) for k, v in series.tail(4).items()}
                    )
                )
                for period, value in series.tail(4).items():
                    facts.add(
                        f"stmt.{key}.{period.year}",
                        f"{key.replace('_', ' ')} FY{period.year}",
                        float(value),
                        "SAR",
                        as_of,
                        "yahoo:statements",
                        period=str(period),
                    )
        latest = max(rows["period_end"]) if not rows.empty else None
        notes = [] if not rows.empty else ["No published statements on or before this date."]
        return s.FundamentalsOutput(
            ticker=ticker,
            as_of=as_of,
            profile=profile,
            ratios=ratios,
            latest_period=latest,
            annual_summary=summary,
            facts=facts.facts,
            notes=notes,
        )

    def get_news(self, ticker: str, as_of: date, limit: int = 20) -> s.NewsOutput:
        self._check_date(as_of)
        items = self.md.news(ticker, as_of)[:limit]
        display = self.config.data.news_display
        facts = FactSet()
        facts.add(
            "news.count",
            "Headlines found up to the analysis date",
            float(len(items)),
            "count",
            as_of,
            "mizan:news",
        )
        heads, sources = [], []
        for n in items:
            sid = f"news.{n.id}"
            sources.append(
                Source(
                    id=sid,
                    kind="news",
                    title=n.title,
                    url=n.url,
                    publisher=n.publisher,
                    published_at=n.published_at,
                )
            )
            heads.append(
                s.Headline(
                    id=n.id,
                    source_id=sid,
                    title=n.title,
                    url=n.url,
                    publisher=n.publisher,
                    published_at=n.published_at.isoformat(),
                    lang=n.lang,
                )
            )
        return s.NewsOutput(
            ticker=ticker,
            as_of=as_of,
            display=display,
            items=heads,
            facts=facts.facts,
            sources=sources,
        )

    def compute_indicators(self, ticker: str, as_of: date) -> s.IndicatorsOutput:
        self._check_date(as_of)
        prices = self.md.prices(ticker, as_of, max(self.config.data.price_lookback_days, 400))
        snap = snapshot(prices, self.config.valuation.trading_days_per_year)
        facts = FactSet()
        for key, (label, unit) in INDICATOR_FACTS.items():
            facts.add(
                f"ind.{key}",
                label,
                getattr(snap, key),
                unit,
                as_of,
                "mizan:finance.indicators",
                period=snap.as_of,
            )
        notes = [] if snap.bars >= 200 else [f"Only {snap.bars} trading days of history."]
        return s.IndicatorsOutput(
            ticker=ticker, as_of=as_of, indicators=snap, facts=facts.facts, notes=notes
        )

    def compute_valuation(self, ticker: str, as_of: date) -> s.ValuationOutput:
        self._check_date(as_of)
        profile = self.md.profile(ticker)
        lookback = max(self.config.data.price_lookback_days, 800)
        report = value_company(
            self.md.statements(ticker, as_of),
            self.md.prices(ticker, as_of, lookback),
            self.md.benchmark(as_of, lookback),
            as_of,
            self.config.valuation,
            profile.sector,
        )
        facts = FactSet()
        src = "mizan:finance.valuation"
        for key, (label, unit) in MULTIPLE_FACTS.items():
            facts.add(f"val.{key}", label, getattr(report.multiples, key), unit, as_of, src)
        facts.add(
            "val.beta", "Beta vs. TASI (weekly, Blume-adjusted)", report.beta, "x", as_of, src
        )
        facts.add(
            "val.cost_of_equity",
            "Cost of equity (CAPM)",
            report.cost_of_equity,
            "ratio",
            as_of,
            src,
        )
        facts.add(
            "val.cost_of_debt", "Pre-tax cost of debt", report.cost_of_debt, "ratio", as_of, src
        )
        facts.add("val.wacc", "Weighted average cost of capital", report.wacc, "ratio", as_of, src)
        facts.add(
            "val.risk_free_rate",
            "Risk-free rate (configured)",
            self.config.valuation.risk_free_rate,
            "ratio",
            as_of,
            "config",
        )
        facts.add(
            "val.equity_risk_premium",
            "Equity risk premium (configured)",
            self.config.valuation.equity_risk_premium,
            "ratio",
            as_of,
            "config",
        )
        facts.add("val.method", "Valuation method", report.method, "text", as_of, src)
        if report.dcf is not None:
            d = report.dcf
            facts.add(
                "val.dcf_value_per_share",
                "DCF intrinsic value per share",
                d.value_per_share,
                "SAR/share",
                as_of,
                src,
            )
            facts.add(
                "val.dcf_upside",
                "DCF value vs. price",
                d.value_per_share / report.price - 1,
                "ratio",
                as_of,
                src,
            )
            facts.add(
                "val.terminal_growth",
                "Terminal growth",
                d.terminal_growth,
                "ratio",
                as_of,
                "config",
            )
            facts.add(
                "val.terminal_share_of_ev",
                "Terminal value share of EV",
                d.terminal_share_of_ev,
                "ratio",
                as_of,
                src,
            )
        if report.sensitivity is not None:
            flat = [v for row in report.sensitivity.values_per_share for v in row if v is not None]
            facts.add(
                "val.dcf_range_low",
                "DCF sensitivity range, low",
                min(flat),
                "SAR/share",
                as_of,
                src,
            )
            facts.add(
                "val.dcf_range_high",
                "DCF sensitivity range, high",
                max(flat),
                "SAR/share",
                as_of,
                src,
            )
        if report.justified_price_pb is not None:
            facts.add("val.justified_pb", "Justified P/B", report.justified_pb, "x", as_of, src)
            facts.add(
                "val.justified_price",
                "Price implied by justified P/B",
                report.justified_price_pb,
                "SAR/share",
                as_of,
                src,
            )
            facts.add(
                "val.justified_upside",
                "Justified P/B value vs. price",
                report.justified_price_pb / report.price - 1,
                "ratio",
                as_of,
                src,
            )
        return s.ValuationOutput(
            ticker=ticker,
            as_of=as_of,
            valuation=report,
            facts=facts.facts,
            notes=list(report.notes),
        )

    def shariah_screen(self, ticker: str, as_of: date) -> s.ShariahOutput:
        self._check_date(as_of)
        prices = self.md.prices(ticker, as_of, 400)
        rows = self.md.statements(ticker, as_of)
        view = StatementView(rows)
        shares = view.latest("shares_outstanding")
        price = float(prices["close"].iloc[-1]) if not prices.empty else None
        market_cap = price * shares.value if price is not None and shares else None
        dps = trailing_dividends_per_share(prices, as_of)
        cfg = self.config.shariah
        result = screen(
            inputs_from_statements(view, market_cap, dps or None, self._overrides(ticker)),
            denominator=cfg.denominator,
            max_debt=cfg.max_interest_bearing_debt_ratio,
            max_cash=cfg.max_cash_and_interest_securities_ratio,
            max_income=cfg.max_non_permissible_income_ratio,
        )
        facts = FactSet()
        src = "mizan:finance.shariah"
        for sc in result.screens:
            facts.add(
                f"shariah.{sc.name}_ratio",
                f"{sc.name.replace('_', ' ')} ratio",
                sc.ratio,
                "ratio",
                as_of,
                src,
            )
            facts.add(
                f"shariah.{sc.name}_status",
                f"{sc.name.replace('_', ' ')} screen",
                sc.status,
                "text",
                as_of,
                src,
            )
        facts.add("shariah.overall", "Overall Shariah screen", result.overall, "text", as_of, src)
        facts.add(
            "shariah.denominator", "Screen denominator", result.denominator, "text", as_of, "config"
        )
        facts.add(
            "shariah.purification_per_share",
            "Purification per share",
            result.purification_per_share,
            "SAR/share",
            as_of,
            src,
        )
        return s.ShariahOutput(
            ticker=ticker,
            as_of=as_of,
            screen=result,
            facts=facts.facts,
            notes=[*result.proxies, result.disclaimer],
        )

    def forecast(
        self, ticker: str, as_of: date, horizon_days: int = 20, samples: int = 64
    ) -> s.ForecastOutput:
        self._check_date(as_of)
        if not 1 <= horizon_days <= 60:
            raise ValueError("horizon_days must be between 1 and 60")
        if not 8 <= samples <= 512:
            raise ValueError("samples must be between 8 and 512")
        prices = self.md.prices(ticker, as_of, 900)
        paths = self.forecaster.sample_paths(prices, horizon_days, samples)
        fc = summarize(
            paths, prices, self.forecaster.name, self.config.valuation.trading_days_per_year
        )
        facts = FactSet()
        src = f"mizan:forecast.{fc.model}"
        h = horizon_days
        facts.add(
            "fc.horizon_days", "Forecast horizon (trading days)", float(h), "count", as_of, src
        )
        facts.add("fc.model", "Forecast model", fc.model, "text", as_of, src)
        facts.add(
            "fc.p50_price",
            f"Median forecast price in {h} days",
            fc.p50[-1],
            "SAR/share",
            as_of,
            src,
        )
        facts.add(
            "fc.p10_price",
            f"10th percentile price in {h} days",
            fc.p10[-1],
            "SAR/share",
            as_of,
            src,
        )
        facts.add(
            "fc.p90_price",
            f"90th percentile price in {h} days",
            fc.p90[-1],
            "SAR/share",
            as_of,
            src,
        )
        facts.add(
            "fc.expected_return",
            f"Mean simulated return over {h} days",
            fc.expected_return,
            "ratio",
            as_of,
            src,
        )
        facts.add(
            "fc.prob_up",
            f"Share of simulations ending higher after {h} days",
            fc.prob_up,
            "ratio",
            as_of,
            src,
        )
        facts.add(
            "fc.forecast_volatility",
            "Forecast volatility, annualized",
            fc.forecast_volatility,
            "ratio",
            as_of,
            src,
        )
        facts.add(
            "fc.historical_volatility",
            "Historical 60-day volatility, annualized",
            fc.historical_volatility,
            "ratio",
            as_of,
            src,
        )
        notes = [msg] if (msg := getattr(self.forecaster, "last_error", None)) else []
        return s.ForecastOutput(
            ticker=ticker, as_of=as_of, forecast=fc, facts=facts.facts, notes=notes
        )

    def _overrides(self, ticker: str) -> dict[str, float]:
        path = self.config.data.shariah_overrides_path
        if path is None or not Path(path).exists():
            return {}
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        return {k: float(v) for k, v in (data.get(ticker) or {}).items()}


def _bars(df: pd.DataFrame) -> list[s.Bar]:
    return [
        s.Bar(date=idx.date(), open=r.open, high=r.high, low=r.low, close=r.close, volume=r.volume)
        for idx, r in df.iterrows()
    ]
