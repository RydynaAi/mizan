from datetime import date, timedelta

import pytest

from mizan.config import MizanConfig
from mizan.ui.live import (
    archive_choices,
    debate_markdown,
    load_archived,
    normalize_ticker,
    report_frame,
    run_live,
)
from tests.graph.test_graph import AS_OF, ScriptedLLM, make_graph, toolkit  # noqa: F401


@pytest.fixture
def stream(toolkit):  # noqa: F811
    graph = make_graph(toolkit, ScriptedLLM(bad_drafts=0))

    def run(ticker, as_of, rounds, language):
        return graph.stream(ticker, as_of, rounds=rounds, language=language)

    return run


def test_normalize_ticker():
    assert normalize_ticker(" 2222 ") == "2222.SR"
    assert normalize_ticker("1120.sr") == "1120.SR"
    with pytest.raises(ValueError, match="Tadawul"):
        normalize_ticker("AAPL")


def test_run_live_streams_progress_then_report(stream, tmp_path):
    states = list(run_live(stream, "2222", AS_OF, "both", 1, tmp_path))
    steps = [len(s.steps) for s in states[:-1]]
    assert steps == sorted(steps)
    assert steps[-1] > 5
    final = states[-1]
    assert final.done
    assert final.error is None
    assert final.report is not None
    assert final.entry is not None
    assert "✓" in final.progress_markdown()
    assert "Bull" in debate_markdown(final.report.debate)
    assert "[F:" not in debate_markdown(final.report.debate)
    frame = report_frame(final.report, "ar")
    assert frame.startswith("<iframe")
    assert "&lt;html" in frame
    label, path = archive_choices(tmp_path)[0]
    assert "2222.SR" in label
    assert load_archived(tmp_path, path).ticker == "2222.SR"
    with pytest.raises(ValueError, match="Invalid"):
        load_archived(tmp_path, "../../etc")


def test_run_live_reports_errors(stream, tmp_path):
    bad = list(run_live(stream, "nope", AS_OF, "en", 1, tmp_path))
    assert bad[-1].error
    assert "Tadawul" in bad[-1].error
    future = list(run_live(stream, "2222", date.today() + timedelta(days=2), "en", 1, tmp_path))
    assert "future" in future[-1].error


def test_gradio_app_builds(stream, tmp_path):
    pytest.importorskip("gradio")
    from mizan.ui.app import build_app

    app = build_app(MizanConfig(), stream=stream, archive_root=tmp_path)
    assert app.title == "Mizan"
