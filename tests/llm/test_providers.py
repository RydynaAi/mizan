import json

import httpx
import pytest
import respx
from pydantic import BaseModel

from mizan.config import MizanConfig
from mizan.llm import ChatMessage, StructuredOutputError, create_provider
from mizan.llm.base import extract_json
from mizan.llm.fake import FakeProvider
from mizan.llm.ollama import OllamaProvider
from mizan.llm.openai_compat import OpenAICompatibleProvider


class Verdict(BaseModel):
    stance: str
    confidence: int


MSG = [ChatMessage(role="user", content="hi")]


@pytest.mark.parametrize(
    "text",
    [
        '{"a": 1}',
        '```json\n{"a": 1}\n```',
        '<think>reasoning</think>{"a": 1}',
        'Sure, here it is: {"a": 1} hope that helps',
    ],
)
def test_extract_json_variants(text):
    assert extract_json(text) == {"a": 1}


def test_extract_json_rejects_prose():
    with pytest.raises(ValueError, match="No JSON"):
        extract_json("no json here")


def test_structured_retries_then_succeeds():
    fake = FakeProvider(replies={"Verdict": ["not json", '{"stance": "bull", "confidence": 70}']})
    out = fake.structured(MSG, Verdict)
    assert out == Verdict(stance="bull", confidence=70)
    assert len(fake.calls) == 2
    assert "did not match" in fake.calls[1][0][-1].content


def test_structured_gives_up():
    fake = FakeProvider(replies={"Verdict": ["bad"]}, structured_retries=1)
    with pytest.raises(StructuredOutputError):
        fake.structured(MSG, Verdict)


def test_complete_strips_thinking():
    fake = FakeProvider(default="<think>x</think> Hello")
    assert fake.complete(MSG) == "Hello"


@respx.mock
def test_ollama_payload_and_parse():
    route = respx.post("http://ollama:11434/api/chat").mock(
        return_value=httpx.Response(
            200, json={"message": {"content": '{"stance":"bear","confidence":40}'}}
        )
    )
    p = OllamaProvider("qwen3:4b", host="http://ollama:11434", keep_alive="1m")
    out = p.structured(MSG, Verdict)
    assert out.stance == "bear"
    body = json.loads(route.calls[0].request.content)
    assert body["think"] is False
    assert body["keep_alive"] == "1m"
    assert body["format"]["title"] == "Verdict"
    assert body["stream"] is False


@respx.mock
def test_openai_compat_falls_back_to_json_mode():
    route = respx.post("https://api.example.com/v1/chat/completions").mock(
        side_effect=[
            httpx.Response(400, json={"error": "json_schema unsupported"}),
            httpx.Response(
                200,
                json={"choices": [{"message": {"content": '{"stance":"bull","confidence":1}'}}]},
            ),
        ]
    )
    p = OpenAICompatibleProvider("m", base_url="https://api.example.com/v1", api_key="k")
    assert p.structured(MSG, Verdict).stance == "bull"
    second = json.loads(route.calls[1].request.content)
    assert second["response_format"] == {"type": "json_object"}
    assert route.calls[0].request.headers["Authorization"] == "Bearer k"


def test_factory_selects_provider_and_profile_model(monkeypatch):
    monkeypatch.delenv("MIZAN_LLM__MODEL", raising=False)
    assert create_provider(MizanConfig()).model == "qwen3:4b"
    assert create_provider(MizanConfig(profile="dev")).model == "qwen3:1.7b"
    assert isinstance(create_provider(MizanConfig(llm={"provider": "fake"})), FakeProvider)
    with pytest.raises(Exception, match="OPENAI_BASE_URL"):
        create_provider(MizanConfig(llm={"provider": "openai_compatible"}))


def test_budget_raises_limit_through_wrappers(tmp_path):
    from mizan.llm.cache import CachingProvider

    inner = FakeProvider(max_tokens=1200)
    outer = CachingProvider(inner, tmp_path / "c.sqlite")
    with outer.budget(4096):
        assert outer.max_tokens == inner.max_tokens == 4096
    assert outer.max_tokens == inner.max_tokens == 1200
    with outer.budget(500):  # never lowers the configured limit
        assert inner.max_tokens == 1200
