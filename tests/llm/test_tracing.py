from contextlib import contextmanager

import pytest

from mizan.config import MizanConfig
from mizan.llm.base import ChatMessage, LLMProvider
from mizan.llm.tracing import TracingProvider


class Echo(LLMProvider):
    name = "echo"

    def __init__(self, fail=False):
        super().__init__("m-1")
        self.fail = fail

    def _chat(self, messages, json_schema):
        if self.fail:
            raise RuntimeError("down")
        return '{"ok": true}'


class FakeLangfuse:
    def __init__(self):
        self.observations = []

    @contextmanager
    def start_as_current_observation(self, **kwargs):
        record = {"start": kwargs, "updates": []}
        self.observations.append(record)

        class Gen:
            def update(self, **kw):
                record["updates"].append(kw)

        yield Gen()

    def flush(self):
        pass


def test_tracing_records_generation():
    client = FakeLangfuse()
    traced = TracingProvider(Echo(), client)
    out = traced._chat([ChatMessage(role="user", content="hi")], {"title": "Decision"})
    assert out == '{"ok": true}'
    obs = client.observations[0]
    assert obs["start"]["as_type"] == "generation"
    assert obs["start"]["name"] == "llm:Decision"
    assert obs["start"]["model"] == "m-1"
    assert obs["updates"] == [{"output": '{"ok": true}'}]


def test_tracing_records_errors():
    client = FakeLangfuse()
    traced = TracingProvider(Echo(fail=True), client)
    with pytest.raises(RuntimeError):
        traced.complete([ChatMessage(role="user", content="hi")])
    assert client.observations[0]["updates"][0]["level"] == "ERROR"


def test_factory_wraps_when_enabled(monkeypatch):
    from mizan.llm import create_provider, tracing

    monkeypatch.setattr(
        tracing.TracingProvider,
        "__init__",
        lambda self, inner, client=None: setattr(self, "wrapped", inner),
    )
    config = MizanConfig(llm={"provider": "fake"}, observability={"langfuse_enabled": True})
    provider = create_provider(config)
    assert isinstance(provider, tracing.TracingProvider)
    assert create_provider(MizanConfig(llm={"provider": "fake"})).name != "traced"
