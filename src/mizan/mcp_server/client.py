"""In-process MCP client used by agents."""

from __future__ import annotations

from datetime import date
from typing import Any, TypeVar

from fastmcp import Client, FastMCP
from pydantic import BaseModel

from mizan.mcp_server import schemas as s

T = TypeVar("T", bound=BaseModel)

OUTPUT_TYPES: dict[str, type[BaseModel]] = {
    "get_price_history": s.PriceHistoryOutput,
    "get_fundamentals": s.FundamentalsOutput,
    "get_news": s.NewsOutput,
    "compute_indicators": s.IndicatorsOutput,
    "compute_valuation": s.ValuationOutput,
    "shariah_screen": s.ShariahOutput,
    "forecast_kronos": s.ForecastOutput,
}


class MizanToolClient:
    """Calls Mizan tools over MCP and returns typed outputs."""

    def __init__(self, server: FastMCP | str) -> None:
        self._client = Client(server)

    async def __aenter__(self) -> MizanToolClient:
        await self._client.__aenter__()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._client.__aexit__(*exc)

    async def list_tools(self) -> list[str]:
        return [t.name for t in await self._client.list_tools()]

    async def call(self, tool: str, ticker: str, as_of: date, **kwargs: Any) -> BaseModel:
        """Call a tool and validate its structured result."""
        result = await self._client.call_tool(
            tool, {"ticker": ticker, "as_of": as_of.isoformat(), **kwargs}
        )
        return OUTPUT_TYPES[tool].model_validate(result.structured_content)
