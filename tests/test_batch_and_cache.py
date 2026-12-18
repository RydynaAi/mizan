from datetime import date

from mizan.batch import generate_basket, load_index
from mizan.config import MizanConfig
from mizan.llm.base import ChatMessage, LLMProvider
from mizan.llm.cache import CachingProvider
from tests.graph.test_graph import AS_OF, ScriptedLLM, make_graph, toolkit  # noqa: F401


class Counting(LLMProvider):
    name = "counting"

    def __init__(self):
        super().__init__("m")
        self.calls = 0

    def _chat(self, messages, json_schema):
        self.calls += 1
        return '{"x": 1}'


def test_caching_provider_replays(tmp_path):
    inner = Counting()
    cached = CachingProvider(inner, tmp_path / "r.sqlite")
    msgs = [ChatMessage(role="user", content="hello")]
    assert cached.complete(msgs) == '{"x": 1}'
    assert cached.complete(msgs) == '{"x": 1}'
    assert inner.calls == 1
    again = CachingProvider(Counting(), tmp_path / "r.sqlite")
    again.complete(msgs)
    assert again.inner.calls == 0
    cached.complete([ChatMessage(role="user", content="other")])
    assert inner.calls == 2


def test_generate_basket_writes_archive_and_survives_failures(toolkit, tmp_path):  # noqa: F811
    graph = make_graph(toolkit, ScriptedLLM(bad_drafts=0))

    def runner(ticker, day):
        if ticker == "9999.SR":
            raise RuntimeError("no data")
        return graph.run(ticker, day)

    summary = generate_basket(
        MizanConfig(),
        AS_OF,
        tmp_path,
        tickers=["2222.SR", "9999.SR"],
        runner=runner,
        log=lambda _: None,
    )
    assert [d["ticker"] for d in summary["done"]] == ["2222.SR"]
    assert "9999.SR" in summary["failed"]
    index = load_index(tmp_path)
    entry = index.latest()["2222.SR"]
    assert entry.as_of == AS_OF
    assert (tmp_path / entry.path / "report.json").exists()
    assert (tmp_path / entry.path / "report.ar.html").exists()
    generate_basket(
        MizanConfig(), AS_OF, tmp_path, tickers=["2222.SR"], runner=runner, log=lambda _: None
    )
    assert len(load_index(tmp_path).entries) == 1
    assert isinstance(entry.as_of, date)


def test_rebuild_index_scans_reports(toolkit, tmp_path):  # noqa: F811
    from mizan.batch import archive_result, rebuild_index

    graph = make_graph(toolkit, ScriptedLLM(bad_drafts=0))
    archive_result(graph.run("2222.SR", AS_OF), tmp_path, "gist")
    (tmp_path / "index.json").unlink()
    index = rebuild_index(tmp_path)
    assert [(e.ticker, e.as_of) for e in index.entries] == [("2222.SR", AS_OF)]
    assert load_index(tmp_path).entries[0].path == "2222.SR/2024-12-15"
