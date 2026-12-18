# mizan-mcp

Mizan's agents read data and computed results only through this MCP server. It also works on its own with any MCP client.

## Tools

Every tool takes `ticker` (Tadawul symbol with `.SR`) and `as_of` (YYYY-MM-DD) and returns only information that was public on that date. Each output carries `facts`: citable values with stable ids such as `val.wacc` or `ind.rsi_14`, which the report must cite.

| Tool | Returns | Fact ids |
|---|---|---|
| `get_price_history` | Daily OHLCV bars for the stock and TASI | `price.*` |
| `get_fundamentals` | Profile, ratios, 4-year annual summary (statements published by `as_of` only) | `fund.*`, `stmt.<item>.<year>` |
| `get_news` | Headlines with links up to `as_of`, plus the display policy | `news.count`; sources `news.<id>` |
| `compute_indicators` | RSI, MACD, Bollinger, ATR, ADX, OBV, volatility, drawdown, liquidity, trend | `ind.*` |
| `compute_valuation` | Multiples, beta, CAPM, WACC, FCFF DCF with sensitivity range; justified P/B for banks | `val.*` |
| `shariah_screen` | AAOIFI-style screens and purification estimate | `shariah.*` |
| `forecast_kronos` | P10/P50/P90 price paths, probability of gain, forecast volatility | `fc.*` |

`forecast_kronos` uses the Kronos model once it is installed (Phase 3) and falls back to a historical bootstrap baseline otherwise; the `fc.model` fact says which one ran.

## Run it

```bash
uv run mizan-mcp                                 # stdio
uv run mizan-mcp --transport http --port 8765    # streamable HTTP at http://127.0.0.1:8765/mcp
```

## Claude Desktop

Add to `claude_desktop_config.json` (replace the path with your clone):

```json
{
  "mcpServers": {
    "mizan": {
      "command": "uv",
      "args": ["run", "--project", "C:\\path\\to\\mizan", "mizan-mcp"]
    }
  }
}
```

## Claude Code

```bash
claude mcp add mizan -- uv run --project /path/to/mizan mizan-mcp
```

## Shariah overrides

Proxies are used when statements do not separate interest-bearing items. To use audited figures, point `MIZAN_DATA__SHARIAH_OVERRIDES_PATH` to a YAML file:

```yaml
"2222.SR":
  interest_bearing_debt: 250000000000
  non_permissible_income: 1200000000
```

## Forecasting engine

`MIZAN_FORECAST__ENGINE` selects the engine: `auto` (default: Kronos when the `ml` extra is installed, otherwise the bootstrap baseline, falling back automatically if Kronos cannot load), `kronos`, or `bootstrap`.

```bash
uv sync --extra ml     # installs torch, transformers and Kronos dependencies (CPU is fine)
```

Kronos-small has 24.7M parameters and runs on CPU. Each forecast draws `MIZAN_FORECAST__SAMPLES` independent paths (default 32) in batches of `MIZAN_FORECAST__BATCH_SIZE`, then releases the model from memory. Kronos code is vendored under `src/mizan/forecasting/_kronos/` with its MIT license because it is not published on PyPI.
