# Mizan — Web Platform Design and Revised Phase Plan

Status: proposal for approval · Date: 2026-12-18 · Companion to `architecture-proposal.md`

## 1. What changed on Hugging Face (important)

The brief assumed a free Gradio app on Hugging Face Spaces. That is no longer possible:

- Hugging Face's own Spaces docs now say: static Spaces are free for everyone, but **Gradio and Docker Spaces on CPU need a paid plan** (PRO). ([Spaces overview](https://huggingface.co/docs/hub/en/spaces-overview))
- The one free exception: accounts in good standing (verified email, account older than 30 days) can host **up to 2 Gradio Spaces on ZeroGPU**. Visitors get a daily GPU allowance: **2 minutes** if not signed in, **5 minutes** with a free Hugging Face account, 40 minutes with PRO. ZeroGPU is Gradio-only. ([ZeroGPU docs](https://huggingface.co/docs/hub/spaces-zerogpu))
- Free Spaces sleep when unused and their disk is not persistent, so reports cannot be stored inside the Space.

## 2. Proposed free platform design

```mermaid
flowchart LR
    subgraph GH[GitHub, public repo RydynaAi/mizan]
        CODE[Code + tests + CI]
        CRON[Scheduled Action: Ollama on CPU runner<br/>regenerates basket reports]
    end
    subgraph HF[Hugging Face, free]
        DS[(Dataset repo: mizan-reports<br/>report JSON + HTML + charts + backtests)]
        WEB[Static Space: the website<br/>your design, AR/EN, RTL, light/dark]
        LIVE[ZeroGPU Gradio Space: live analysis API<br/>small model, per-visitor GPU quota]
    end
    API[(Optional free OpenAI-compatible endpoint<br/>e.g. Groq / Cerebras / OpenRouter)]
    CRON -->|push| DS
    WEB -->|reads instantly| DS
    WEB -->|new ticker via @gradio/client| LIVE
    LIVE -.->|if key configured| API
    LIVE -->|save new report| DS
```

- **Website (static Space):** your design, implemented as a static site (HTML/CSS/JS). Pages: home, stock search, live agent progress, bull vs. bear debate, charts, final report, archive, backtest results, disclaimer. Language toggle AR/EN with RTL for Arabic, light/dark toggle. Always online, instant, free.
- **Pre-generated reports:** the basket's reports are produced on a schedule and stored in a free Hugging Face dataset repo. The site loads them directly, so they open instantly and cost nothing per visit.
- **Live analysis of a new ticker:** a ZeroGPU Gradio Space runs the same pipeline with a small model through `transformers` (Ollama is not available there). The site streams agent progress from it. Limits: each visitor's daily GPU quota (2 or 5 minutes), queueing at busy times, and the Space must belong to an account older than 30 days.
- **Optional LLM endpoint:** if an OpenAI-compatible key is stored as a Space secret, the live Space uses it for the LLM calls, which saves GPU quota and improves quality. Everything works without it. Free tiers as of 2026 (they change often): Groq ~1,000 requests/day, Cerebras ~1M tokens/day, OpenRouter free models 50 requests/day. ([OpenRouter comparison](https://openrouter.ai/blog/tutorials/free-llm-apis-compared/))
- **Fallback if ZeroGPU is unavailable or quota is exhausted:** the site says so and offers the archived report or a "request this ticker" link that opens a GitHub issue; the next scheduled run picks it up.
- **Local use:** `mizan analyze ...` and a local Gradio app with Ollama, unchanged from the brief.

## 3. Automatic refresh with GitHub Actions (for approval before building)

How it works: a scheduled workflow (e.g. weekly, Friday after Tadawul's week closes) installs Ollama on a GitHub-hosted Linux runner, pulls `qwen3:4b`, runs one job per ticker in parallel, and pushes the reports and updated backtest to the Hugging Face dataset. It needs one secret in GitHub: a Hugging Face write token.

Limits you should know:
- **Cost:** free for standard runners in public repositories. ([GitHub billing](https://docs.github.com/en/actions/reference/usage-limits-billing-and-administration))
- **Time:** 6 hours max per job; 20 concurrent jobs on the Free plan. ([Actions limits](https://docs.github.com/en/actions/reference/limits)) My estimate is 15–25 minutes per stock on CPU, about 30–45 minutes for the whole basket in parallel. Well inside the limit.
- **Inactivity:** GitHub disables scheduled workflows in a public repo after 60 days with no repository activity. You get an email and re-enable with one click.
- **Timing is not exact:** scheduled runs can start late at busy times. Fine for weekly reports, not for intraday.
- **Data access risk:** Yahoo Finance sometimes rate-limits or blocks cloud IPs. The job retries, uses the cache, and keeps the previous report if a download fails, marking it as stale on the site.
- **Quality:** CPU runners mean small models only (4B). Better quality needs the optional API key, also stored as a GitHub secret.
- **Terms:** Yahoo data is for personal use per yfinance's README; the site shows only our analysis plus attributed figures, and the README states this.

## 4. News sources (public RSS)

Findings so far: Argaam's terms allow personal non-commercial use but forbid organizations from republishing and forbid republishing without written consent, so Mizan will not scrape or republish Argaam. I found no official RSS feed for Saudi Exchange announcements.

Rule for every feed: store and display only the **headline, publisher, date and link** (no article text), run sentiment on the headline, and link out to the source. Each candidate feed's terms are checked and recorded in `docs/data-sources.md` before it is enabled. Candidates to check in Phase 1: Saudi Press Agency economy feed, Google News RSS search per company (Arabic and English), Arab News business, Asharq Al-Awsat economy, and yfinance's news field. Only those whose terms allow this use go into the default config; you can add your own.

## 5. Backtest basket (one or more names per sector you listed)

| Sector | Tickers |
|---|---|
| Energy | 2222 Saudi Aramco |
| Banks | 1120 Al Rajhi Bank, 1180 Saudi National Bank |
| Petrochemicals | 2010 SABIC, 2310 Sipchem |
| Telecom | 7010 stc |
| Food | 2280 Almarai |
| Retail | 4190 Jarir |
| Mining | 1211 Ma'aden |
| Utilities | 5110 Saudi Electricity, 2082 ACWA Power |
| Health care | 4013 Dr. Sulaiman Al Habib |

Monthly rebalance dates over the last 3 years, forward horizons of 21 and 63 trading days, benchmark TASI and per-stock buy-and-hold. Tickers will be checked against Yahoo data in Phase 1.

## 6. Revised phases

Each phase ends with tests, a short summary, and your confirmation.

1. **Foundations:** repo `RydynaAi/mizan` (public, MIT), uv + ruff + pytest, CI for lint and tests from day one. Config with model profiles (`qwen3:4b` default, `qwen3:1.7b` dev), low-memory settings. LLM provider layer: Ollama, OpenAI-compatible, Transformers (for ZeroGPU), Fake (tests). Data layer with DuckDB cache and point-in-time guard. Deterministic finance module (ratios, DCF/WACC, multiples, indicators, Shariah, purification) with tests. RSS terms review in `docs/data-sources.md`.
2. **MCP server:** FastMCP `mizan-mcp` with the 7 tools, in-process and standalone, with tests.
3. **Analysts:** fundamental, technical, news & sentiment, Shariah screener, Kronos forecast (CPU, lazy-loaded).
4. **Reasoning and graph:** bull/bear debate (1 round default), risk manager, director, report-writer draft, verifier loop, LangGraph wiring with SQLite checkpoints, `MizanGraph` API, routing tests with a fake LLM.
5. **Outputs and backtest:** bilingual Markdown/HTML report, a versioned **report JSON contract** that the website reads, CLI, local Gradio app, basket pre-generation script, backtesting module and its results.
6. **Web platform (starts when you send your design):** static website from your design (AR/EN, RTL, light/dark, all pages listed above), ZeroGPU live-analysis Space with streamed progress, Hugging Face dataset for reports, deployment and public link.
7. **Automation and release:** scheduled GitHub Action for refresh (only after you approve section 3), Dockerfile + docker-compose for local runs, README, Mermaid docs, credits and disclaimer.

## 7. What I need from you along the way
- Phase 1: GitHub connected so I can create `RydynaAi/mizan`.
- Phase 5/6: a free Hugging Face account (older than 30 days for ZeroGPU) and a write token stored as secrets, which I will guide you through when we get there.
- Phase 6: your UI design.
