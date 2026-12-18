# Mizan (ميزان) — Architecture Proposal (pre-Phase 1)

Status: v2, updated with answers of 2026-12-18 · Deployment and phases: see `platform-and-phase-plan.md`

## 1. Summary

Mizan is a LangGraph state machine whose agents never touch raw data or compute numbers. Every number is produced by deterministic Python (`finance/`, `forecasting/`) behind a FastMCP server, stored in a **fact registry** with an id, value, unit, source and as-of date. LLM agents read facts and must cite fact ids (`[F:val.pe_ttm]`) or source ids (`[S:news.3]`). A Verifier node parses the draft report, checks every number and citation against the registry, and loops back to the writer until the report is clean or a retry limit is hit.

## 2. Graph

```mermaid
flowchart TD
    START([ticker, as_of, config]) --> DC[Data Collector]
    DC -->|MCP: price, fundamentals, news| FACTS[(Fact registry + DuckDB cache)]
    DC --> FA[Fundamental Analyst]
    DC --> TA[Technical Analyst]
    DC --> FC[Forecast Analyst · Kronos]
    DC --> NS[News & Sentiment Analyst]
    DC --> SH[Shariah Screener]
    FA & TA & FC & NS & SH --> JOIN{{fan-in}}
    JOIN --> BULL[Bull Researcher]
    BULL --> BEAR[Bear Researcher]
    BEAR -->|round < N| BULL
    BEAR -->|round = N| RISK[Risk Manager]
    RISK --> DIR[Research Director]
    DIR --> RW[Report Writer: draft]
    RW --> VER[Verifier]
    VER -->|unsupported claims, retries < K| RW
    VER -->|clean or retries = K| OUT([Markdown + HTML, AR + EN])
```

Design notes:
- The five analysts run in parallel (LangGraph fan-out/fan-in). Each returns a typed Pydantic model and appends nothing to the fact registry except through MCP tools.
- I placed the Verifier **after** a draft from the Report Writer (the brief lists it before the writer). The verifier needs the actual text to check, and the loop target is the writer. Final HTML/Markdown rendering happens only after a clean pass. If retries run out, the report ships with unsupported sentences removed and a visible "verification warnings" section.
- Checkpointing: `langgraph-checkpoint-sqlite` (MIT). Thread id = `{ticker}:{as_of}:{run_id}` so a crashed run resumes from the last completed node.

## 3. Package layout (matches the brief)

| Package | Responsibility |
|---|---|
| `mizan.config` | `pydantic-settings` config from `.env` + YAML (rounds, model, thresholds, lags) |
| `mizan.llm` | `LLMProvider` protocol: `complete()` and `structured(schema)`. Implementations: `OllamaProvider` (default, uses Ollama JSON-schema structured outputs), `OpenAICompatibleProvider` (optional, via `.env`), `FakeProvider` (tests) |
| `mizan.data` | Provider interfaces (`PriceProvider`, `FundamentalsProvider`, `NewsProvider`), yfinance + RSS + AraFinNews implementations, DuckDB cache, point-in-time guard |
| `mizan.finance` | Pure functions: ratios, growth, margins, leverage, multiples, WACC/CAPM, FCFF DCF with sensitivity grid, indicators, Shariah screens, purification |
| `mizan.forecasting` | Kronos wrapper (vendored model code), Monte Carlo sampling into quantile bands |
| `mizan.mcp_server` | FastMCP server with the 7 tools; runs in-process (in-memory transport) for the graph, and stdio / streamable-HTTP standalone |
| `mizan.agents` | One module per agent, prompts in `agents/prompts/*.md` (EN; report writer has AR + EN templates) |
| `mizan.graph` | State, nodes, routing, builder, `MizanGraph` API |
| `mizan.report` | Jinja2 templates (MD + HTML, RTL for Arabic), citation rendering, charts (Plotly static) |
| `app/` | Gradio UI |
| `backtest/` | Walk-forward runner, metrics, report |

## 4. Key design decisions

### 4.1 Fact registry and traceability
- `Fact(id, value, unit, period, as_of, source, source_url|null, method)`; `Source(id, title, url, published_at, lang)`.
- Agent prompts receive facts as a compact table and are instructed to cite ids only; free-typed numbers are forbidden.
- Verifier is **mostly deterministic**: regex-extract numbers and citation tags from each sentence, match numbers to cited facts within tolerance (rounding-aware, % vs ratio aware), reject unknown ids, reject numbers without a citation. An optional LLM pass flags qualitative claims that lack a citation.

### 4.2 No look-ahead
- Every provider call goes through `PointInTime(as_of)`:
  - Prices: rows with date ≤ as_of (and the as_of bar only after market close; config flag).
  - Fundamentals: yfinance gives period-end dates, not publication dates. A statement becomes visible at `period_end + lag`. Default lags are configurable (assumption: 30 days for interim, 90 days for annual, based on CMA disclosure deadlines; I will verify the exact current rules before Phase 1 code).
  - News: `published_at ≤ as_of`; items without a timestamp are dropped.
  - Kronos context window ends at as_of.
- The cache stores raw downloads with a `fetched_at` stamp; filtering happens on read, so one cache serves all backtest dates.
- Property tests assert that no function in `finance/` or the graph can see a row dated after as_of.

### 4.3 Valuation
- Multiples: P/E, P/B, EV/EBITDA, dividend yield, vs. a configurable sector peer list (Tadawul tickers).
- DCF: FCFF, 5-year explicit + Gordon terminal; WACC via CAPM. Risk-free rate and equity risk premium are **config inputs** (no free reliable API for Saudi sukuk yields); beta computed from 2-year weekly returns vs. TASI. Output includes a WACC × terminal-growth sensitivity grid so the LLM explains a range, not a point.

### 4.4 Technical indicators
- Implemented in-house with numpy/pandas (SMA/EMA, RSI, MACD, Bollinger, ATR, ADX, OBV, realized volatility, drawdown) and tested against hand-computed fixtures. This avoids `pandas-ta` (beta release, Python ≥3.12 only, unclear license metadata).

### 4.5 Shariah screen (indicative, not a fatwa)
- AAOIFI Standard 21 style ratios, thresholds configurable: interest-bearing debt / market cap < 30%; cash + interest-bearing securities / market cap < 30%; non-permissible income / total revenue < 5%. Default denominator: market cap (AAOIFI), switchable to total assets in config (confirmed).
- Data gap: yfinance does not separate interest-bearing from non-interest-bearing debt or report non-permissible income. Defaults use conservative proxies (total debt; cash + short-term investments; interest income as non-permissible income) and every proxy is labeled in the report. A `shariah_overrides.yaml` lets users enter audited figures per ticker.
- Purification per share = dividend per share × non-permissible income ratio.

### 4.6 Kronos forecasting
- `NeoQuasar/Kronos-small` (24.7M params, MIT) + `NeoQuasar/Kronos-Tokenizer-base`, max context 512 daily bars, runs on CPU.
- Kronos is **not on PyPI**; its code lives in the GitHub repo's `model/` folder. Plan: vendor that folder into `mizan/forecasting/_kronos/` with its MIT license and a pinned commit hash.
- `predict(..., sample_count=n)` averages samples, so for a probabilistic forecast I will draw many single-sample paths and compute quantiles (P10/P50/P90) for price and realized volatility. I will confirm this behavior against the source in Phase 3.

### 4.7 News and sentiment
- Live news: yfinance `Ticker.news` and a user-configurable list of RSS feeds (`feedparser`). I found no official RSS feed for Saudi Exchange announcements, and I will not scrape sites whose terms forbid it (open question 4).
- Historical news (backtests and evaluation): **AraFinNews** (212K Argaam articles 2015–2025, CC BY-NC 4.0, GitHub `ArabicNLP-UK/AraFinNews`). Non-commercial license, so it is downloaded on demand, never redistributed in the repo.
- Sentiment: Arabic `CAMeL-Lab/bert-base-arabic-camelbert-msa-sentiment` family (Apache-2.0; general-domain, not finance-specific, which the report states). English: a FinBERT-style model, to be chosen in Phase 3 after checking licenses.
- AraFinNews is also used to evaluate the agent's Arabic summaries (ROUGE vs. headlines).

### 4.8 MCP layer
- `fastmcp` (v4.x, Apache-2.0). Tools: `get_price_history`, `get_fundamentals`, `get_news`, `compute_indicators`, `compute_valuation`, `shariah_screen`, `forecast_kronos`. All take `as_of` as a required argument.
- Optional: OpenBB MCP server (`openbb-mcp-server`, now Apache-2.0 as of ODP v5) as an additional data source, run as a separate process.

### 4.9 Rating scale
Strong Positive / Positive / Neutral / Negative / Strong Negative + confidence 0–100. Mapped to +2…−2 for backtesting. Wording avoids "buy/sell".

### 4.10 Observability
Langfuse callback handler enabled when `LANGFUSE_ENABLED=true` with self-hosted host/keys in `.env`.

## 5. Stack (current versions checked on PyPI, 2026-12-18)

| Component | Version | License |
|---|---|---|
| Python | 3.11+ (target 3.12) | PSF |
| langgraph / langgraph-checkpoint-sqlite | 1.3.x / 3.2.x | MIT |
| fastmcp | 4.2.x | Apache-2.0 |
| yfinance | 1.9.x | Apache-2.0 (data: Yahoo terms, personal use) |
| duckdb | 2.0.x | MIT |
| ollama (client) | 0.6.x | MIT |
| transformers / torch | 5.x / 2.x | Apache-2.0 / BSD-style |
| gradio | 6.x | Apache-2.0 |
| langfuse | 5.x | MIT |
| feedparser | 6.x | BSD-2 |
| Default LLM | Qwen3 via Ollama | Apache-2.0 |

## 6. Assumptions
1. Yahoo Finance data via yfinance is used for personal research only (yfinance's own README says the Yahoo API is intended for personal use). The README will say this, and the provider layer makes it replaceable.
2. yfinance fundamentals cover roughly 4 annual and 4–5 quarterly periods. This limits how far back fundamental backtests can go; earlier dates run with technicals, forecast and news only, and the backtest report says so.
3. TASI benchmark is available on Yahoo (`^TASI.SR`). To verify on a machine with Yahoo access.
4. Default model `qwen3:4b`; `qwen3:1.7b` profile for fast development and tests. Thinking mode off by default for speed. One model in memory at a time (`OLLAMA_MAX_LOADED_MODELS=1`, short `keep_alive`, Kronos and the sentiment model loaded lazily and released). Ollama runs natively on Windows during development (no Docker needed). Default debate rounds: 1.
5. Report language flag `--lang ar|en|both` controls the report only; code, prompts and logs stay English.

## 7. Open questions
1. **Repository:** Where should the code live? No GitHub account is linked to this workspace yet. Until then I build in the project folder (`/mnt/project-files/mizan/`).
2. **Hardware:** What machine will run Ollama (RAM, GPU)? This sets the default model size.
3. **Shariah denominator:** AAOIFI market cap (default) or total assets?
4. **News sources:** Is yfinance news + user-supplied RSS feeds + AraFinNews for history acceptable? Any Saudi source you have permission to use?
5. **Hugging Face Spaces:** The free CPU tier cannot run Qwen3-8B usefully. Proposal: the Space runs a "demo mode" with a small model (`qwen3:1.7b`) or replays cached sample reports, with a note to run locally for full quality. OK?
6. **UI:** Gradio (recommended: native on Spaces, streaming events) or Streamlit?
7. **Backtest:** Proposed basket of 10 liquid names (e.g. 2222, 1120, 1180, 2010, 7010, 2280, 1211, 2082, 4190, 1150), monthly dates over the last 3 years, horizons 21 and 63 trading days. Different basket or horizon?

## 8. Limits of my build environment
- My cloud workspace cannot reach Yahoo Finance (the network proxy blocks it) and has no Ollama or GPU. I will develop against recorded fixtures and a fake LLM, so all tests run offline. Live smoke tests (real Yahoo data, real Ollama) need to run on your machine, either by you or through a remote session I can start there.
