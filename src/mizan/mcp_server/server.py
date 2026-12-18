"""FastMCP server exposing Mizan's tools to agents and to any MCP client."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastmcp import FastMCP
from pydantic import Field

from mizan import DISCLAIMER_EN
from mizan.mcp_server import schemas as s
from mizan.mcp_server.toolkit import MizanToolkit

Ticker = Annotated[
    str,
    Field(
        description="Tadawul ticker with .SR suffix, e.g. 2222.SR",
        pattern=r"^\^?[0-9A-Z]{2,6}\.SR$",
    ),
]
AsOf = Annotated[
    date,
    Field(
        description="Analysis date (YYYY-MM-DD). Only data public on or before this date is used."
    ),
]

INSTRUCTIONS = (
    "Mizan tools for Saudi Exchange research. Every tool takes a ticker and an analysis date "
    "and returns only information available on that date, plus citable facts with ids. "
    "Numbers come from deterministic code. " + DISCLAIMER_EN
)


def build_server(toolkit: MizanToolkit, name: str = "mizan-mcp") -> FastMCP:
    """Create the MCP server bound to a toolkit."""
    mcp = FastMCP(name, instructions=INSTRUCTIONS)
    read_only = {"readOnlyHint": True, "openWorldHint": True}

    @mcp.tool(annotations=read_only)
    def get_price_history(
        ticker: Ticker,
        as_of: AsOf,
        lookback_days: Annotated[int, Field(ge=30, le=3650)] = 365,
    ) -> s.PriceHistoryOutput:
        """Daily OHLCV bars for the ticker and the TASI benchmark up to the analysis date."""
        return toolkit.get_price_history(ticker, as_of, lookback_days)

    @mcp.tool(annotations=read_only)
    def get_fundamentals(ticker: Ticker, as_of: AsOf) -> s.FundamentalsOutput:
        """Company profile, financial ratios and annual statement summary, using only
        statements published by the analysis date (CMA deadlines: 30 days interim, 90 annual)."""
        return toolkit.get_fundamentals(ticker, as_of)

    @mcp.tool(annotations=read_only)
    def get_news(
        ticker: Ticker, as_of: AsOf, limit: Annotated[int, Field(ge=1, le=100)] = 20
    ) -> s.NewsOutput:
        """Headlines with links published on or before the analysis date. No article text."""
        return toolkit.get_news(ticker, as_of, limit)

    @mcp.tool(annotations=read_only)
    def compute_indicators(ticker: Ticker, as_of: AsOf) -> s.IndicatorsOutput:
        """Trend, momentum, volatility, volume and liquidity indicators on the analysis date."""
        return toolkit.compute_indicators(ticker, as_of)

    @mcp.tool(annotations=read_only)
    def compute_valuation(ticker: Ticker, as_of: AsOf) -> s.ValuationOutput:
        """Multiples, beta, CAPM, WACC and an FCFF DCF with sensitivity grid
        (justified P/B for banks)."""
        return toolkit.compute_valuation(ticker, as_of)

    @mcp.tool(annotations=read_only)
    def shariah_screen(ticker: Ticker, as_of: AsOf) -> s.ShariahOutput:
        """AAOIFI-style debt, cash and income screens with a purification estimate.
        Indicative only; not a fatwa."""
        return toolkit.shariah_screen(ticker, as_of)

    @mcp.tool(annotations=read_only)
    def forecast_kronos(
        ticker: Ticker,
        as_of: AsOf,
        horizon_days: Annotated[int, Field(ge=1, le=60)] = 20,
        samples: Annotated[int, Field(ge=8, le=512)] = 64,
    ) -> s.ForecastOutput:
        """Probabilistic price forecast (P10/P50/P90 paths, probability of gain, volatility).
        Uses Kronos when installed, otherwise a historical bootstrap baseline."""
        return toolkit.forecast(ticker, as_of, horizon_days, samples)

    return mcp
