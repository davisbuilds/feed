"""Tests for provider-specific response normalization."""

import importlib
import sys
from types import ModuleType, SimpleNamespace

import pytest
from pydantic import BaseModel


class Answer(BaseModel):
    answer: str


def _fresh_import(module_name: str):
    sys.modules.pop(module_name, None)
    return importlib.import_module(module_name)


def test_openai_client_generates_json_and_usage(monkeypatch) -> None:
    """OpenAI Responses output should preserve parsed content and usage."""
    openai_module = ModuleType("openai")

    class FakeResponses:
        def __init__(self) -> None:
            self.kwargs = {}

        def parse(self, **kwargs):
            self.kwargs = kwargs
            return SimpleNamespace(
                output_parsed=Answer(answer="ok"),
                output_text='{"answer": "ok"}',
                usage=SimpleNamespace(
                    input_tokens=11,
                    output_tokens=7,
                    output_tokens_details=SimpleNamespace(reasoning_tokens=3),
                ),
            )

    class FakeOpenAI:
        def __init__(self, api_key: str, timeout: float) -> None:
            self.api_key = api_key
            self.timeout = timeout
            self.responses = FakeResponses()

    openai_module.OpenAI = FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", openai_module)
    module = _fresh_import("feed.llm.openai")

    client = module.OpenAIClient(
        api_key="key-123",
        model="gpt-5.6-luna",
        reasoning_effort="xhigh",
        timeout=45,
    )
    response = client.generate("prompt", "system", Answer)

    assert response.parsed == {"answer": "ok"}
    assert response.raw_text == '{"answer": "ok"}'
    assert response.input_tokens == 11
    assert response.output_tokens == 7
    assert response.reasoning_tokens == 3
    assert client.client.api_key == "key-123"
    assert client.client.timeout == 45
    assert client.client.responses.kwargs["model"] == "gpt-5.6-luna"
    assert client.client.responses.kwargs["instructions"] == "system"
    assert client.client.responses.kwargs["input"] == "prompt"
    assert client.client.responses.kwargs["text_format"] is Answer
    assert client.client.responses.kwargs["reasoning"] == {"effort": "xhigh"}


def test_openai_client_wraps_invalid_json(monkeypatch) -> None:
    """Responses without parsed structured output raise the shared LLMError."""
    openai_module = ModuleType("openai")

    class FakeOpenAI:
        def __init__(self, api_key: str, timeout: float = 120) -> None:
            self.responses = SimpleNamespace(
                parse=lambda **_kwargs: SimpleNamespace(
                    output_parsed=None,
                    output_text="",
                    usage=None,
                )
            )

    openai_module.OpenAI = FakeOpenAI
    monkeypatch.setitem(sys.modules, "openai", openai_module)
    module = _fresh_import("feed.llm.openai")

    with pytest.raises(module.LLMError, match="OpenAI response did not contain structured output"):
        module.OpenAIClient(api_key="key", model="model").generate("prompt", "system", Answer)


def _anthropic_client(monkeypatch, **reply):
    """Build the adapter over a fake SDK that returns one prepared message."""
    anthropic_module = ModuleType("anthropic")

    class FakeMessages:
        def parse(self, **kwargs):
            self.kwargs = kwargs
            return SimpleNamespace(
                **{
                    "content": [],
                    "parsed_output": None,
                    "stop_reason": "end_turn",
                    "usage": SimpleNamespace(input_tokens=13, output_tokens=5),
                    **reply,
                }
            )

    class FakeAnthropic:
        def __init__(self, api_key: str) -> None:
            self.api_key = api_key
            self.messages = FakeMessages()

    anthropic_module.Anthropic = FakeAnthropic
    monkeypatch.setitem(sys.modules, "anthropic", anthropic_module)
    module = _fresh_import("feed.llm.anthropic")
    return module, module.AnthropicClient(api_key="key-abc", model="claude-test")


def test_anthropic_client_requests_the_schema_and_returns_usage(monkeypatch) -> None:
    """The schema goes in the request, with room for thinking before the answer."""
    _, client = _anthropic_client(
        monkeypatch,
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text='{"answer": "anthropic"}'),
        ],
        parsed_output=Answer(answer="anthropic"),
    )

    response = client.generate("prompt", "system", Answer)

    assert response.parsed == {"answer": "anthropic"}
    assert response.raw_text == '{"answer": "anthropic"}'
    assert (response.input_tokens, response.output_tokens) == (13, 5)
    assert client.client.messages.kwargs == {
        "model": "claude-test",
        "system": "system",
        "max_tokens": 16000,
        "messages": [{"role": "user", "content": "prompt"}],
        "output_format": Answer,
    }


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal", "schema_enforcement_failed"])
def test_anthropic_client_reports_why_there_is_no_answer(monkeypatch, stop_reason) -> None:
    """A cut-off or declined reply is an error, never an empty summary."""
    module, client = _anthropic_client(
        monkeypatch, stop_reason=stop_reason, parsed_output=Answer(answer="partial")
    )

    with pytest.raises(module.LLMError, match=stop_reason):
        client.generate("prompt", "system", Answer)
