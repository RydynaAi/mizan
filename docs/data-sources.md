# Data sources and terms review

Reviewed 2026-12-18. Mizan only uses a source within its published terms. This file records what each source allows and how Mizan uses it. Re-check before enabling a new source.

## Rules Mizan applies to all news

- Store only the **headline, publisher, publication time and link**. Article bodies are never fetched or stored.
- Sentiment runs on the headline. Reports show a short gist written by Mizan in its own words, never the publisher's headline verbatim, and link out to the original article (`MIZAN_DATA__NEWS_DISPLAY=gist`, the default).
- Default configuration ships with **no third-party RSS feeds enabled**. Users add feeds in `MIZAN_DATA__RSS_FEEDS` for their own personal use, under each feed's terms.

## Sources

| Source | Used for | Terms summary | Status in Mizan |
|---|---|---|---|
| Yahoo Finance via [yfinance](https://github.com/ranaroussi/yfinance) (Apache-2.0) | Prices, dividends, statements, company profile, recent headlines | yfinance's README: the Yahoo Finance API "is intended for personal use only"; refer to Yahoo's terms for data rights | Enabled. README states personal research use. Provider layer is swappable. |
| [AraFinNews](https://github.com/ArabicNLP-UK/AraFinNews) | Evaluating Arabic summarisation; historical headlines for research backtests | CC BY-NC 4.0; articles originate from Argaam | Optional download on demand, never committed to the repo, non-commercial only |
| [OpenBB MCP server](https://pypi.org/project/openbb-mcp-server/) | Optional extra data source | Apache-2.0 since ODP v5; each upstream data provider keeps its own terms | Optional, separate process |
| Argaam | Not used | [Terms](https://www.argaam.com/en/static-contents/termsandconditions): personal non-commercial use allowed; organizations may not redistribute or republish; copying or republishing needs prior written consent | Not used |
| Google News RSS | Not used by default | [Terms](https://www.google.com/intl/en_us/terms_google_news.html): personal non-commercial display only; no automated copying; no reformatting and redisplaying results | Not enabled. Not allowed on the public website |
| Asharq Al-Awsat | Not used | [Terms](https://english.aawsat.com/node/987341): prior approval required before linking to or presenting site contents; reproduction needs written approval | Not used |
| Arab News (Saudi Research and Publishing Company) | Not used | [Terms](https://www.arabnews.pk/node/51204): written approval required before reproducing content; reproduction or republication without permission prohibited | Not used |
| Capital Market Authority website | Not used | [Terms](https://cma.gov.sa/en/Pages/terms.aspx): copying or downloading allowed only for personal or internal organizational use; refers to a separate Open Data Policy | Not used; Open Data Policy to be reviewed |
| Saudi Exchange announcements | Not used | No official RSS feed found | Not used |

## Finding

No Saudi or regional news publisher reviewed so far clearly permits showing its headlines on a public third-party website without prior permission. For the public Mizan website the options are:

1. Show only Mizan's own outputs about news (sentiment score, count of positive/negative items, event categories) with links to the sources, and no reproduced headline text.
2. Ask a publisher for written permission (for example Argaam or Saudi Research and Publishing Company).
3. Use a source that publishes under an open license, when one is found.

Local runs on a user's own computer can use any feed the user is entitled to read for personal use.
