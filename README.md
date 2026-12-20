<div align="center">

# Mizan

### Multi-agent AI equity research for the Saudi Exchange

**Open-source. Local-first. 100% free to run.**

[![CI](https://github.com/RydynaAi/mizan/actions/workflows/ci.yml/badge.svg)](https://github.com/RydynaAi/mizan/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)
[![LangGraph](https://img.shields.io/badge/orchestration-LangGraph-1C3C3C.svg)](https://github.com/langchain-ai/langgraph)
[![MCP](https://img.shields.io/badge/tools-MCP-8A2BE2.svg)](https://modelcontextprotocol.io)
[![Status](https://img.shields.io/badge/status-v0.1%20complete-brightgreen.svg)](#roadmap)

</div>

---

Give Mizan a Tadawul ticker and a date. A team of specialized AI agents collects the data, analyzes fundamentals, technicals, news and a foundation-model price forecast, screens the stock for Shariah compliance, argues the bull and bear cases against each other, stress-tests the downside, and delivers a cited, bilingual research report. Every number comes from deterministic Python, never from the language model. Every claim traces back to a data point or a source. Nothing ever sees the future.

<p align="center">
  <a href="https://huggingface.co/spaces/rudynaAI/mizan"><b>Open the live website</b></a> ·
  <a href="#run-it-on-your-computer">Run it on your computer</a> ·
  <a href="#how-it-works">How it works</a>
</p>

> Mizan is a research and educational tool. It is **not investment advice** and is **not licensed by the Capital Market Authority**. [Read the full disclaimer.](#disclaimer)

## Why Mizan

| | |
|---|---|
| **Numbers you can trust** | Ratios, DCF, WACC, indicators and Shariah ratios are computed in tested Python. The LLM interprets results; it never invents them. |
| **Zero look-ahead bias** | Every data access is filtered to what was public on the analysis date, using the CMA's own disclosure deadlines (30 days for interim, 90 days for annual statements). Enforced in code and verified by property-based tests. |
| **Every claim is cited** | Facts carry an id, value, period and source. A Verifier agent rejects any sentence whose number or citation does not match. |
| **Built for Tadawul** | `.SR` tickers, Sunday-to-Thursday trading weeks, TASI as benchmark, bank-specific valuation, Arabic and English reports. |
| **Shariah screening built in** | AAOIFI-style debt, cash and income screens with a dividend purification estimate. Indicative, transparent about every proxy, never presented as a fatwa. |
| **Free from end to end** | Open-weight models through Ollama on a normal laptop. No paid API is required for any feature. Any OpenAI-compatible endpoint can be plugged in, but nothing depends on it. |

## How it works

```mermaid
flowchart TD
    IN([Ticker + analysis date]) --> DC[Data Collector]
    DC -->|MCP tools| F[(Fact registry<br/>point-in-time, cached)]
    DC --> FA[Fundamental<br/>Analyst]
    DC --> TA[Technical<br/>Analyst]
    DC --> FC[Forecast Analyst<br/>Kronos]
    DC --> NS[News & Sentiment<br/>Analyst]
    DC --> SH[Shariah<br/>Screener]
    FA & TA & FC & NS & SH --> BULL[Bull Researcher]
    BULL <-->|N debate rounds| BEAR[Bear Researcher]
    BEAR --> RISK[Risk Manager]
    RISK --> DIR[Research Director]
    DIR --> RW[Report Writer]
    RW --> VER{Verifier}
    VER -->|unsupported claim| RW
    VER -->|every claim verified| OUT([Cited report<br/>Markdown + HTML])
```

1. **Collect.** The Data Collector pulls prices, statements and news through Mizan's own MCP server. Raw data is cached locally in DuckDB and filtered to the analysis date on every read.
2. **Compute.** Deterministic modules produce ratios, valuation, indicators and Shariah screens. Each result becomes a citable fact.
3. **Analyze.** Five analysts run in parallel, each with a single responsibility and a typed output schema.
4. **Debate.** Bull and Bear researchers argue opposing cases, citing analyst evidence. The Risk Manager challenges both.
5. **Decide.** The Research Director issues a rating on a five-level research scale with a confidence score and key reasons.
6. **Verify.** The Verifier checks every number and citation against the fact registry and sends the draft back until it is clean.

## The agents

| Agent | Responsibility | Built on |
|---|---|---|
| Data Collector | Fetches prices, fundamentals and news through MCP tools | FastMCP, yfinance, DuckDB |
| Fundamental Analyst | Interprets ratios, growth, margins, leverage and valuation | Deterministic finance module |
| Technical Analyst | Interprets trend, momentum, volatility and volume | In-house indicator library |
| Forecast Analyst | Probabilistic price and volatility forecast with uncertainty bands | [Kronos-small](https://huggingface.co/NeoQuasar/Kronos-small) |
| News & Sentiment Analyst | Scores Arabic and English headlines, writes a short gist of each in its own words, flags material events | CAMeLBERT (Arabic), FinBERT (English) |
| Shariah Screener | AAOIFI-style ratio screens and purification estimate | Deterministic finance module |
| Bull Researcher | Builds the strongest evidence-based positive case | Local LLM |
| Bear Researcher | Builds the strongest evidence-based negative case | Local LLM |
| Risk Manager | Downside scenarios, liquidity, concentration, volatility | Local LLM + computed risk metrics |
| Research Director | Final rating, confidence and key reasons | Local LLM |
| Verifier | Rejects any unsupported number or claim | Rule-based checks + LLM |
| Report Writer | Bilingual Markdown and HTML report with citations | Jinja2 templates |

**Rating scale:** Strong Positive · Positive · Neutral · Negative · Strong Negative, each with a 0 to 100 confidence score.

## Run it on your computer

The public website shows the pre-generated reports. For **unlimited live analysis of any Tadawul ticker**, run Mizan on your own machine. It opens the same website in your browser, with the agents running on your own CPU through Ollama. No account, no API key, no cost.

**Windows 10/11:** download the repository ([ZIP](https://github.com/RydynaAi/mizan/archive/refs/heads/main.zip) or `git clone`), then double-click **`Start-Mizan.bat`**. The first run installs [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com) with their official installers if they are missing, downloads the `qwen3:4b` model (about 2.5 GB) and Mizan's packages, then opens `http://127.0.0.1:7860`. Later runs start in seconds. The full setup needs about **12 GB** of free disk; on a small disk double-click **`Start-Mizan-Lite.bat`** instead (about **7 GB**: the `qwen3:1.7b` model, a statistical price forecast instead of Kronos, and no news-sentiment model). The launcher checks free space before downloading anything.

**macOS / Linux:**

```bash
git clone https://github.com/RydynaAi/mizan && cd mizan
ollama pull qwen3:4b
uv sync --extra ui --extra ml
uv run mizan serve            # opens http://127.0.0.1:7860
```

<!-- Placeholder: replace with a GIF of a real local run (docs/media/live-local.gif). -->
![Live analysis](docs/design/Live.png)

Type a ticker, press **Analyse now**, and watch each agent finish; the bull and bear debate is written in front of you. A full report takes several minutes on a laptop CPU (8 GB RAM is enough for `qwen3:4b`; use `Start-Mizan.bat -Model qwen3:1.7b` for a faster, lighter run). Every live report is saved to your local archive and appears in the website straight away. The server listens on `127.0.0.1` only.

## Quickstart

Requires [uv](https://docs.astral.sh/uv/) and, for the agent pipeline, [Ollama](https://ollama.com).

```bash
git clone https://github.com/RydynaAi/mizan && cd mizan
uv sync
uv run mizan check 2222.SR --date 2024-12-01
```

`mizan check` runs every deterministic calculation for a ticker on a date and prints the result as JSON: point-in-time prices and statements, ratios, DCF with a sensitivity grid, indicators, and the Shariah screen.

Run the full agent pipeline:

```bash
ollama pull qwen3:4b
uv run mizan analyze 2222.SR --date 2024-12-01 --rounds 1 --lang both
```

Progress streams to the terminal as each agent finishes, and the report lands in `outputs/2222.SR/2024-12-01/`:

| File | What it is |
|---|---|
| `report.json` | The published contract, validated by [`docs/report-schema.json`](docs/report-schema.json) |
| `report.en.html`, `report.ar.html` | Self-contained pages with price chart, forecast band, debate and numbered sources. Arabic is right-to-left; both follow the system light or dark theme |
| `report.en.md`, `report.ar.md` | The same report as Markdown with footnote citations |

### More commands

```bash
uv run mizan basket --date 2024-12-01          # pre-generate the whole basket + archive index
uv run mizan backtest --mode rules             # 3-year point-in-time backtest, seconds
uv run mizan backtest --mode llm --every 3 --tickers 2222.SR 1120.SR   # agents, cached replies
uv sync --extra ui --extra ml && uv run mizan serve   # the website + live analysis, locally
uv sync --extra ui && uv run mizan-ui          # minimal Gradio app (debugging)
```

The public website is described under [Platform](#platform).

## Python API

```python
from mizan.config import load_config
from mizan.graph import MizanGraph

graph = MizanGraph(load_config())
result = graph.run("2222.SR", "2024-12-01")
print(result.rating, result.confidence)
print(result.report.executive_summary)

for event in graph.stream("1120.SR", "2024-12-01"):  # live progress for UIs
    print(event)
```

Runs are checkpointed, so a crashed run continues from its last completed step with `graph.resume(thread_id)` when `MIZAN_DEBATE__CHECKPOINT_PATH` is set.

## Configuration

All settings have sensible defaults. Override them in `.env` (see [`.env.example`](.env.example)), in a YAML file passed with `--config`, or in code.

| Setting | Default | Purpose |
|---|---|---|
| `MIZAN_PROFILE` | `default` | `default` uses `qwen3:4b`; `dev` uses `qwen3:1.7b` for fast iteration |
| `MIZAN_LLM__PROVIDER` | `ollama` | `ollama`, `openai_compatible`, `transformers` or `fake` |
| `MIZAN_LLM__OPENAI_BASE_URL` | unset | Any OpenAI-compatible endpoint, optional |
| `MIZAN_DEBATE__ROUNDS` | `1` | Bull vs. bear debate rounds |
| `MIZAN_DEBATE__PARALLEL_ANALYSTS` | `false` | Run the five analysts in parallel (needs more memory) |
| `MIZAN_DEBATE__CHECKPOINT_PATH` | unset | SQLite file for resumable runs |
| `MIZAN_SHARIAH__DENOMINATOR` | `market_cap` | `market_cap` (AAOIFI) or `total_assets` |
| `MIZAN_DATA__INTERIM_REPORT_LAG_DAYS` | `30` | Days after quarter end before a statement counts as public |
| `MIZAN_DATA__ANNUAL_REPORT_LAG_DAYS` | `90` | Days after year end before annual results count as public |
| `MIZAN_VALUATION__RISK_FREE_RATE` | `0.05` | CAPM risk-free rate |
| `MIZAN_VALUATION__EQUITY_RISK_PREMIUM` | `0.065` | CAPM equity risk premium |
| `MIZAN_DATA__NEWS_DISPLAY` | `gist` | `gist` (Mizan's own words + link), `headline` or `link_only` |
| `MIZAN_OBSERVABILITY__LANGFUSE_ENABLED` | `false` | Trace every model call to a self-hosted [Langfuse](https://langfuse.com) (`uv sync --extra tracing`) |

Mizan is tuned for an 8 GB laptop: one model in memory at a time, thinking mode off, and short keep-alive so memory is released between agents.

## Platform

Mizan ships a free public website that runs entirely on free Hugging Face hosting:

- **Instant reports.** The basket's reports are pre-generated and load as static JSON, with no server to run.
- **Live analysis.** Search any Tadawul ticker and watch each agent finish in real time, served by a ZeroGPU Space through `@gradio/client`. Hugging Face's free GPU time is short (about 2 minutes a day per visitor, 5 when signed in), so on the public site this is a preview; for unlimited live analysis, [run Mizan on your computer](#run-it-on-your-computer).
- **Arabic and English.** One switch flips the language and the whole layout to right-to-left. Light and dark themes, and the same design from phone to desktop.
- **Every page.** Home with search, live progress with the debate as it is written, the report with price and forecast chart, key numbers, both sides and numbered sources, the archive, the backtest, and the disclaimer.

![Report page](docs/design/Report.png)

The site is plain HTML, CSS and JavaScript with no build toolchain. Build and publish it with:

```bash
uv run mizan site --live-space YOUR_USER/mizan-live
uv run mizan publish --site dist/site --space YOUR_USER/mizan
```

See [`docs/deploy.md`](docs/deploy.md) for the full setup.

### Automatic refresh

The [`Refresh reports`](.github/workflows/refresh.yml) workflow regenerates the basket on GitHub's free runners and publishes the archive and the website to Hugging Face. Each stock runs as its own parallel job with `qwen3:1.7b` on CPU, so a full refresh fits well inside GitHub's limits. It needs one secret (`HF_TOKEN`) and up to three variables; see the comments at the top of the file.

### Docker

```bash
docker compose up -d
docker compose exec ollama ollama pull qwen3:4b
# open http://localhost:7860
```

The compose stack runs Ollama and the local app, binds only to `127.0.0.1`, and reads optional settings from `.env`.

## Security

Mizan runs without any API key. Optional keys live only in your `.env`, GitHub Actions secrets or Hugging Face Space secrets, and never reach the repository, the website or the reports. Every push is scanned for leaked keys, workflows run read-only with pinned actions, and the website ships a strict Content-Security-Policy. See [`SECURITY.md`](SECURITY.md).

## Backtesting

`mizan backtest` issues a rating for every basket stock at each month-end over three years, then scores it on what happened next:

- **Strict point in time.** Signals see only prices up to that close, statements after their disclosure deadline, and news before the cutoff. Trades enter at the *next* day's close.
- **Two horizons.** 21 and 63 trading days, dividends reinvested.
- **Metrics.** Hit rate of positive and negative ratings against TASI, mean excess return by side, rank IC, and the compounded return of holding the positive-rated names versus an equal-weight buy-and-hold basket and TASI.
- **Two modes.** `rules` is a transparent price-only baseline (trend, 12-1 momentum, RSI) that the agents must beat. `llm` runs the full graph on each date. Every model reply is stored in a replay cache, so reruns are free and reproducible.

Results are written to [`backtest/results/`](backtest/results) as JSON and Markdown.

| Sector | Basket |
|---|---|
| Energy | Saudi Aramco (2222) |
| Banks | Al Rajhi Bank (1120), Saudi National Bank (1180) |
| Petrochemicals | SABIC (2010), Sipchem (2310) |
| Telecom | stc (7010) |
| Food | Almarai (2280) |
| Retail | Jarir (4190) |
| Mining | Ma'aden (1211) |
| Utilities | Saudi Electricity (5110), ACWA Power (2082) |
| Health Care | Dr. Sulaiman Al Habib (4013) |

A full `llm` run is 12 stocks × 36 months = 432 pipeline runs, which takes days on a CPU laptop. Use `--every 3` and a subset of tickers for a first pass; the replay cache lets you extend it later without repeating work.

## Roadmap

- [x] **Phase 1:** Foundations: config, pluggable LLM layer, cached point-in-time data layer, deterministic finance module, CI
- [x] **Phase 2:** `mizan-mcp` server exposing all tools to agents and to any MCP client
- [x] **Phase 3:** Analyst agents, Shariah screener, Kronos forecasting
- [x] **Phase 4:** Debate, risk manager, director, verifier, LangGraph wiring with checkpoints
- [x] **Phase 5:** Bilingual report, `mizan analyze`, basket archive, local UI, backtest engine
- [x] **Phase 6:** Public website, ZeroGPU live analysis, Hugging Face publishing
- [x] **Phase 7:** Automatic refresh workflow, Docker, Langfuse tracing, security hardening, full documentation

## Extending Mizan

- **New data source:** implement the `PriceProvider`, `FundamentalsProvider` or `NewsProvider` protocol in `src/mizan/data/providers/` and pass it to `MarketData`. Caching and point-in-time filtering apply automatically.
- **New LLM backend:** subclass `LLMProvider` in `src/mizan/llm/` and implement `_chat`. Structured output, JSON repair and retries are inherited.
- **New calculation:** add a pure function under `src/mizan/finance/` with tests that pin hand-computed values.
- **New MCP tool:** add a method to `MizanToolkit` that returns a `ToolOutput` subclass with facts, register it in `build_server`, and map it in `OUTPUT_TYPES`. See [`docs/mcp-server.md`](docs/mcp-server.md).
- **New agent:** add a prompt in `src/mizan/agents/prompts/` (include `{{rules}}`), subclass `Agent`, and run `check_claims` on its output so every cited id is validated.

## Development

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run pytest
```

Tests run fully offline against synthetic fixtures and a fake LLM. Tests that touch live services are marked `live` and skipped by default (`uv run pytest -m live` to run them).

## Data sources

Mizan uses each data source only within its published terms. For news it shows a short gist in its own words with a link to the publisher, never the headline or article text. See [`docs/data-sources.md`](docs/data-sources.md) for the full review.

## Credits

Mizan stands on the shoulders of these open-source projects:

| Project | Role in Mizan | License |
|---|---|---|
| [TradingAgents](https://github.com/TauricResearch/TradingAgents) | Inspiration for the multi-agent debate design | Apache-2.0 |
| [FinRobot](https://github.com/AI4Finance-Foundation/FinRobot) | Inspiration for financial agent roles | Apache-2.0 |
| [Kronos](https://github.com/shiyu-coder/Kronos) | Foundation model for price forecasting | MIT |
| [OpenBB](https://github.com/OpenBB-finance/OpenBB) | Optional data source via MCP | Apache-2.0 |
| [LangGraph](https://github.com/langchain-ai/langgraph) | Agent orchestration and checkpoints | MIT |
| [FastMCP](https://github.com/PrefectHQ/fastmcp) | MCP server framework | Apache-2.0 |
| [yfinance](https://github.com/ranaroussi/yfinance) | Market data access | Apache-2.0 |
| [DuckDB](https://github.com/duckdb/duckdb) | Local data cache | MIT |
| [Ollama](https://github.com/ollama/ollama) | Local model runtime | MIT |
| [Qwen3](https://github.com/QwenLM/Qwen3) | Default open-weight LLM | Apache-2.0 |
| [CAMeLBERT](https://huggingface.co/CAMeL-Lab) | Arabic sentiment model | Apache-2.0 |
| [FinBERT](https://huggingface.co/ProsusAI/finbert) | English financial sentiment model, downloaded at runtime | CC BY-NC-SA 4.0 (non-commercial) |
| [AraFinNews](https://github.com/ArabicNLP-UK/AraFinNews) | Arabic financial news evaluation data | CC BY-NC 4.0 |
| [Gradio](https://github.com/gradio-app/gradio) | Live analysis interface | Apache-2.0 |
| [Langfuse](https://github.com/langfuse/langfuse) | Optional tracing | MIT |
| [gitleaks](https://github.com/gitleaks/gitleaks) | Secret scanning in CI | MIT |
| [@gradio/client](https://www.npmjs.com/package/@gradio/client) | Website connection to the live Space (vendored) | Apache-2.0 |

## Disclaimer

Mizan is an open-source research and educational tool. Its output is not investment advice, is not a recommendation to buy, sell or hold any security, and is not licensed by or affiliated with the Capital Market Authority (CMA) of Saudi Arabia. Ratings describe the output of an automated research process, not a personal recommendation. Shariah screening results are indicative only and are not a fatwa. Market data may be delayed, incomplete or wrong. Always do your own research and consult a licensed advisor before making investment decisions.

## License

[MIT](LICENSE)
