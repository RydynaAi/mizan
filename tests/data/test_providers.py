import time
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pandas as pd
import pytest

from mizan.data.providers.rss import RSSProvider
from mizan.data.providers.yahoo import (
    YahooProvider,
    guess_lang,
    melt_statement,
    normalize_prices,
    parse_yahoo_news,
)


def yahoo_history():
    idx = pd.DatetimeIndex(["2024-05-12 00:00:00+03:00", "2024-05-13 00:00:00+03:00"], name="Date")
    return pd.DataFrame(
        {
            "Open": [1.0, 2.0],
            "High": [1.5, 2.5],
            "Low": [0.5, 1.5],
            "Close": [1.2, 2.2],
            "Adj Close": [1.1, 2.1],
            "Volume": [100, 200],
            "Dividends": [0.0, 0.5],
            "Stock Splits": [0.0, 0.0],
        },
        index=idx,
    )


def test_normalize_prices_strips_timezone_and_renames():
    out = normalize_prices(yahoo_history())
    assert list(out.columns) == ["open", "high", "low", "close", "volume", "dividends", "splits"]
    assert out.index.tz is None
    assert out.index[0] == pd.Timestamp("2024-05-12")
    assert out["dividends"].iloc[1] == 0.5


def test_melt_statement():
    wide = pd.DataFrame(
        {pd.Timestamp("2023-12-31"): [100.0, None], pd.Timestamp("2022-12-31"): [90.0, 5.0]},
        index=["Total Revenue", "Interest Income"],
    )
    long = melt_statement(wide, "income", "annual")
    assert len(long) == 3
    assert set(long.columns) == {"statement", "freq", "period_end", "item", "value"}
    assert long["period_end"].iloc[0] in {date(2023, 12, 31), date(2022, 12, 31)}


def test_parse_news_current_shape():
    entry = {
        "id": "x",
        "content": {
            "title": "Aramco reports results",
            "pubDate": "2024-05-07T05:00:00Z",
            "provider": {"displayName": "Reuters"},
            "canonicalUrl": {"url": "https://example.com/a"},
        },
    }
    item = parse_yahoo_news("2222.SR", entry)
    assert item.publisher == "Reuters"
    assert item.published_at == datetime(2024, 5, 7, 5, tzinfo=UTC)
    assert item.lang == "en"


def test_parse_news_legacy_shape_and_missing_fields():
    entry = {
        "title": "أرامكو تعلن النتائج",
        "link": "https://example.com/b",
        "publisher": "X",
        "providerPublishTime": 1715058000,
    }
    item = parse_yahoo_news("2222.SR", entry)
    assert item.lang == "ar"
    assert parse_yahoo_news("2222.SR", {"title": "no link"}) is None


def test_guess_lang():
    assert guess_lang("مرحبا بالعالم") == "ar"
    assert guess_lang("hello") == "en"
    assert guess_lang("123") == "unknown"


class FakeTicker:
    def __init__(self, symbol):
        self.symbol = symbol
        self.info = {"longName": "Saudi Arabian Oil Co", "sector": "Energy", "currency": "SAR"}
        self.news = []
        wide = pd.DataFrame({pd.Timestamp("2023-12-31"): [100.0]}, index=["Total Revenue"])
        self.income_stmt = wide
        self.quarterly_income_stmt = pd.DataFrame()
        self.balance_sheet = pd.DataFrame()
        self.quarterly_balance_sheet = pd.DataFrame()
        self.cashflow = pd.DataFrame()
        self.quarterly_cashflow = pd.DataFrame()

    def history(self, **kwargs):
        assert kwargs["auto_adjust"] is False
        return yahoo_history()


def test_yahoo_provider_with_fake_ticker():
    p = YahooProvider(ticker_factory=FakeTicker)
    assert len(p.fetch_prices("2222.SR", date(2024, 5, 1), date(2024, 5, 31))) == 2
    assert len(p.fetch_statements("2222.SR")) == 1
    assert p.fetch_profile("2222.SR").sector == "Energy"
    assert p.fetch_news("2222.SR", None) == []


def test_rss_keeps_only_matching_headlines():
    stamp = time.strptime("2024-05-07 08:00", "%Y-%m-%d %H:%M")
    feed = SimpleNamespace(
        feed={"title": "Example Wire"},
        entries=[
            {
                "title": "Aramco raises dividend",
                "link": "https://e.com/1",
                "published_parsed": stamp,
            },
            {"title": "Weather update", "link": "https://e.com/2", "published_parsed": stamp},
            {"title": "2222 shares rise", "link": "https://e.com/3", "published_parsed": stamp},
            {"title": "Aramco no date", "link": "https://e.com/4"},
        ],
    )
    provider = RSSProvider(
        ["https://e.com/rss"], parser=lambda url: feed, aliases={"2222.SR": ["aramco", "أرامكو"]}
    )
    items = provider.fetch_news("2222.SR", None)
    assert [i.url for i in items] == ["https://e.com/1", "https://e.com/3"]
    assert items[0].publisher == "Example Wire"


def test_rss_empty_feed():
    provider = RSSProvider(["u"], parser=lambda url: SimpleNamespace(feed={}, entries=[]))
    assert provider.fetch_news("1120.SR", None) == []


@pytest.mark.live
def test_live_yahoo_smoke():
    p = YahooProvider()
    df = p.fetch_prices("2222.SR", date(2024, 1, 1), date(2024, 3, 1))
    assert not df.empty
