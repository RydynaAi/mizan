"""Headlines from RSS feeds whose terms allow it. Only title, link, publisher and date are kept."""

from __future__ import annotations

from calendar import timegm
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

import feedparser

from mizan.data.models import CompanyProfile, NewsItem
from mizan.data.providers.yahoo import guess_lang


class RSSProvider:
    """Filters feed entries to those that mention the company by name or ticker code."""

    name = "rss"

    def __init__(
        self, feeds: Iterable[str], parser: Any = None, aliases: dict[str, list[str]] | None = None
    ) -> None:
        self.feeds = list(feeds)
        self._parse = parser or feedparser.parse
        self.aliases = aliases or {}

    def fetch_news(self, ticker: str, profile: CompanyProfile | None) -> list[NewsItem]:
        keywords = self._keywords(ticker, profile)
        items: list[NewsItem] = []
        for feed_url in self.feeds:
            parsed = self._parse(feed_url)
            publisher = (getattr(parsed, "feed", {}) or {}).get("title")
            for entry in getattr(parsed, "entries", []) or []:
                item = _to_item(ticker, entry, feed_url, publisher)
                if item and _mentions(item.title, keywords):
                    items.append(item)
        return items

    def _keywords(self, ticker: str, profile: CompanyProfile | None) -> list[str]:
        code = ticker.split(".", maxsplit=1)[0]
        words = [code, *self.aliases.get(ticker, [])]
        if profile is not None:
            words += [w for w in (profile.name, profile.name_ar) if w]
        return [w.lower() for w in words if w]


def _to_item(ticker: str, entry: Any, feed_url: str, publisher: str | None) -> NewsItem | None:
    title = entry.get("title")
    link = entry.get("link")
    stamp = entry.get("published_parsed") or entry.get("updated_parsed")
    if not title or not link or not stamp:
        return None
    published = datetime.fromtimestamp(timegm(stamp), tz=UTC)
    return NewsItem(
        ticker=ticker,
        title=title.strip(),
        url=link,
        publisher=publisher,
        published_at=published,
        lang=guess_lang(title),
        feed=feed_url,
    )


def _mentions(title: str, keywords: list[str]) -> bool:
    lowered = title.lower()
    return any(k in lowered for k in keywords)
