"""Data Collector: calls every Mizan tool over MCP and merges their facts."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastmcp.exceptions import ToolError

from mizan.agents.bundle import ResearchBundle
from mizan.facts import FactSet
from mizan.mcp_server.client import MizanToolClient

TOOL_FIELDS: dict[str, str] = {
    "get_price_history": "prices",
    "get_fundamentals": "fundamentals",
    "get_news": "news",
    "compute_indicators": "indicators",
    "compute_valuation": "valuation",
    "shariah_screen": "shariah",
    "forecast_kronos": "forecast",
}


async def collect(
    client: MizanToolClient,
    ticker: str,
    as_of: date,
    tool_args: dict[str, dict[str, Any]] | None = None,
) -> ResearchBundle:
    """Run all tools. A failing tool is recorded in `errors`; the rest still run."""
    tool_args = tool_args or {}
    bundle = ResearchBundle(ticker=ticker, as_of=as_of)
    facts = FactSet()
    for tool, field in TOOL_FIELDS.items():
        try:
            output = await client.call(tool, ticker, as_of, **tool_args.get(tool, {}))
        except (ToolError, ValueError) as exc:
            bundle.errors[tool] = str(exc)
            continue
        setattr(bundle, field, output)
        facts = facts.merge(FactSet(facts=output.facts, sources=output.sources))
    bundle.facts = facts
    return bundle
