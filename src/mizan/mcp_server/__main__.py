"""Run mizan-mcp standalone: `mizan-mcp` (stdio) or `mizan-mcp --transport http --port 8765`."""

from __future__ import annotations

import argparse
from pathlib import Path

from mizan.cli import build_market_data
from mizan.config import load_config
from mizan.forecasting.kronos import create_forecaster
from mizan.mcp_server.server import build_server
from mizan.mcp_server.toolkit import MizanToolkit


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="mizan-mcp", description="Mizan MCP server")
    parser.add_argument("--transport", choices=["stdio", "http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--config", type=Path, default=None)
    args = parser.parse_args(argv)
    config = load_config(args.config)
    forecaster = create_forecaster(config.forecast)
    server = build_server(MizanToolkit(build_market_data(config), config, forecaster))
    if args.transport == "http":
        server.run(transport="http", host=args.host, port=args.port)
    else:
        server.run()


if __name__ == "__main__":
    main()
