import json
import re

import pytest

from mizan.report import (
    SCHEMA_VERSION,
    PublishedReport,
    build_published,
    render_html,
    render_markdown,
    write_outputs,
)
from mizan.report.contract import json_schema
from tests.graph.test_graph import AS_OF, ScriptedLLM, make_graph, toolkit  # noqa: F401


@pytest.fixture
def result(toolkit):  # noqa: F811
    return make_graph(toolkit, ScriptedLLM(bad_drafts=0)).run("2222.SR", AS_OF)


def test_contract_roundtrip_and_schema(result):
    pub = build_published(result)
    assert pub.schema_version == SCHEMA_VERSION
    assert set(pub.languages) == {"en", "ar"}
    assert pub.rating_ar == "إيجابي"
    again = PublishedReport.model_validate_json(pub.model_dump_json())
    assert again == pub
    assert pub.chart is not None
    assert len(pub.chart.close) == len(pub.chart.dates) <= 250
    assert pub.forecast is not None
    assert len(pub.forecast.dates) == len(pub.forecast.p50)
    schema = json.loads(json_schema())
    assert schema["title"] == "PublishedReport"


def test_gist_mode_strips_publisher_headlines(result):
    from mizan.facts import Source

    result.facts.sources.append(
        Source(
            id="news.x",
            kind="news",
            title="Publisher headline",
            url="https://e.com/a",
            publisher="Wire",
        )
    )
    pub = build_published(result, "gist")
    assert all(s.title is None for s in pub.sources if s.kind == "news")
    headline = build_published(result, "headline")
    assert any(s.title for s in headline.sources if s.kind == "news")


def test_html_english_and_arabic(result):
    pub = build_published(result)
    en = render_html(pub, "en")
    ar = render_html(pub, "ar")
    assert '<html lang="en" dir="ltr">' in en
    assert '<html lang="ar" dir="rtl">' in ar
    assert "prefers-color-scheme: dark" in en
    assert "<svg" in en
    assert "[F:" not in en
    assert "[F:" not in ar
    assert 'href="#ref-1"' in en
    assert 'id="ref-1"' in en
    assert "not investment advice" in en
    assert "ليست نصيحة استثمارية" in ar
    assert "التصنيف البحثي" in ar


def test_markdown_footnotes_resolve(result):
    md = render_markdown(build_published(result), "en")
    used = set(re.findall(r"\[\^(\d+)\](?!:)", md))
    defined = set(re.findall(r"^\[\^(\d+)\]:", md, re.M))
    assert used
    assert used == defined
    assert "[F:" not in md


def test_html_escapes_model_text(result):
    result.report.executive_summary = "<script>alert(1)</script> ROE [F:fund.roe]."
    html = render_html(build_published(result), "en")
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html


def test_write_outputs(result, tmp_path):
    files = write_outputs(build_published(result), tmp_path)
    names = sorted(p.name for p in files)
    assert names == [
        "report.ar.html",
        "report.ar.md",
        "report.en.html",
        "report.en.md",
        "report.json",
    ]
    assert (tmp_path / "2222.SR" / AS_OF.isoformat() / "report.json").exists()


def test_missing_language_raises(result):
    pub = build_published(result)
    pub.languages.pop("ar")
    with pytest.raises(ValueError, match="no ar edition"):
        render_html(pub, "ar")
