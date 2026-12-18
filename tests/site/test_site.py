import json
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from mizan.batch import archive_result
from mizan.report import build_published
from mizan.site import SiteConfig, build_site
from mizan.ui.space import analyze_events, latest_session_date
from tests.graph.test_graph import AS_OF, ScriptedLLM, make_graph, toolkit  # noqa: F401


@pytest.fixture
def graph(toolkit):  # noqa: F811
    return make_graph(toolkit, ScriptedLLM(bad_drafts=0))


def test_build_site_bundles_archive_and_config(graph, tmp_path):
    outputs = tmp_path / "outputs"
    archive_result(graph.run("2222.SR", AS_OF), outputs, "gist")
    bt = tmp_path / "bt"
    bt.mkdir()
    (bt / "rules.json").write_text('{"metrics": []}')
    site = build_site(
        tmp_path / "site",
        outputs,
        bt,
        SiteConfig(data=["data/", "https://example.org/ds/"], live_space="user/space"),
    )
    assert (site / "index.html").exists()
    assert (site / "assets" / "app.js").exists()
    assert (site / "assets" / "vendor" / "gradio-client.js").exists()
    index = json.loads((site / "data" / "index.json").read_text())
    entry = index["entries"][0]
    assert (site / "data" / entry["path"] / "report.json").exists()
    assert (site / "data" / entry["path"] / "report.ar.md").exists()
    assert not (site / "data" / entry["path"] / "report.en.html").exists()
    tickers = json.loads((site / "data" / "tickers.json").read_text())
    assert any(t["name_ar"] == "أرامكو السعودية" for t in tickers)
    assert (site / "data" / "backtest.json").exists()
    config = (site / "config.js").read_text()
    assert config.startswith("window.MIZAN_CONFIG = ")
    cfg = json.loads(config.split("=", 1)[1].rstrip(";\n"))
    assert cfg["live_space"] == "user/space"
    assert cfg["rating_style"] == "outlook"
    html = (site / "index.html").read_text()
    assert "__CONNECT__" not in html
    assert (
        "connect-src 'self' https://example.org https://huggingface.co https://*.hf.space" in html
    )
    assert "<script>" not in html  # no inline scripts, so the CSP can forbid them
    assert "token" not in config.lower()


def test_build_site_without_archive(tmp_path):
    site = build_site(tmp_path / "site", tmp_path / "missing", None)
    assert json.loads((site / "data" / "index.json").read_text())["entries"] == []


def _stream(graph):
    def run(ticker, as_of, rounds, language):
        return graph.stream(ticker, as_of, rounds=rounds, language=language)

    return run


def test_analyze_events_stream_progress_then_report(graph):
    saved = []
    events = [
        json.loads(e)
        for e in analyze_events(_stream(graph), "2222", as_of=AS_OF, save=saved.append)
    ]
    kinds = [e["type"] for e in events]
    assert kinds[-1] == "report"
    assert set(kinds[:-1]) == {"progress"}
    bull = next(e for e in events if e.get("node") == "bull")
    assert bull["text"]
    report = events[-1]["report"]
    assert set(report["languages"]) == {"en", "ar"}
    assert saved[0].ticker == "2222.SR"


def test_analyze_events_reports_errors_and_survives_save_failure(graph):
    bad = [json.loads(e) for e in analyze_events(_stream(graph), "AAPL", as_of=AS_OF)]
    assert bad == [{"type": "error", "message": bad[0]["message"]}]
    assert "Tadawul" in bad[0]["message"]

    def boom(_):
        raise RuntimeError("hub down")

    events = list(analyze_events(_stream(graph), "2222.SR", as_of=AS_OF, save=boom))
    assert json.loads(events[-1])["type"] == "report"


def test_latest_session_date():
    from zoneinfo import ZoneInfo

    riyadh = ZoneInfo("Asia/Riyadh")
    assert latest_session_date(datetime(2026, 12, 17, 16, 0, tzinfo=riyadh)) == date(2026, 12, 17)
    assert latest_session_date(datetime(2026, 12, 17, 10, 0, tzinfo=riyadh)) == date(2026, 12, 16)
    assert latest_session_date(datetime(2026, 12, 17, 13, 0, tzinfo=UTC)) == date(2026, 12, 17)
    # Saturday 19 Dec and Sunday morning both fall back to Thursday 17 Dec
    assert latest_session_date(datetime(2026, 12, 19, 18, 0, tzinfo=riyadh)) == date(2026, 12, 17)
    assert latest_session_date(datetime(2026, 12, 20, 9, 0, tzinfo=riyadh)) == date(2026, 12, 17)


def test_space_app_builds(graph):
    pytest.importorskip("gradio")
    from mizan.ui.space import build_space_app

    app = build_space_app(_stream(graph))
    assert app.title == "Mizan live analysis"


def test_dataset_archive_commits_report_and_index(graph, monkeypatch):
    pytest.importorskip("huggingface_hub")
    from mizan.batch import ArchiveIndex
    from mizan.publish import DatasetArchive, dataset_base_url

    commits = []
    archive = DatasetArchive.__new__(DatasetArchive)
    archive.dataset_id = "user/mizan-reports"
    archive.api = SimpleNamespace(token=None, create_commit=lambda **kw: commits.append(kw))
    monkeypatch.setattr(archive, "_index", lambda: ArchiveIndex(updated_at=datetime.now(UTC)))
    report = build_published(graph.run("2222.SR", AS_OF))
    entry = archive(report)
    paths = sorted(op.path_in_repo for op in commits[0]["operations"])
    assert paths == [
        "2222.SR/2024-12-15/report.ar.md",
        "2222.SR/2024-12-15/report.en.md",
        "2222.SR/2024-12-15/report.json",
        "index.json",
    ]
    assert commits[0]["repo_type"] == "dataset"
    assert entry.path == "2222.SR/2024-12-15"
    assert dataset_base_url("u/d") == "https://huggingface.co/datasets/u/d/resolve/main/"
