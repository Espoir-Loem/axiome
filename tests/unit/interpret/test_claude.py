"""The Claude adapter: request shape, key handling, refusals, no network in tests."""

from __future__ import annotations

import json
import urllib.error
from typing import Any

import pytest

from axiome.core.errors import InterpreterError
from axiome.interpret.claude import API_URL, ClaudeInterpreter, from_environment

INTENTS = ("write_function", "explain", "greet")
GOOD = '{"intent": "greet", "params": {}, "language": "fr", "confidence": 0.9}'


class Spy:
    """A transport that records the request and returns a canned response."""

    def __init__(self, body: Any = None, error: Exception | None = None) -> None:
        self.body = body
        self.error = error
        self.calls: list[tuple[str, dict[str, str], dict[str, Any], float]] = []

    def __call__(
        self, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        self.calls.append((url, headers, payload, timeout))
        if self.error is not None:
            raise self.error
        return self.body  # type: ignore[no-any-return]


def reply(text: str, stop: str = "end_turn") -> dict[str, Any]:
    return {"stop_reason": stop, "content": [{"type": "text", "text": text}]}


def make(spy: Spy, key: str = "sk-ant-secret") -> ClaudeInterpreter:
    return ClaudeInterpreter(INTENTS, api_key=key, transport=spy)


def test_valid_reply_becomes_a_directive() -> None:
    directive = make(Spy(reply(GOOD))).interpret("bonjour")
    assert (directive.intent, directive.language) == ("greet", "fr")


def test_request_shape_and_key_in_header_only() -> None:
    spy = Spy(reply(GOOD))
    make(spy).interpret("bonjour")
    url, headers, payload, timeout = spy.calls[0]
    assert url == API_URL
    assert headers["x-api-key"] == "sk-ant-secret"
    assert headers["anthropic-version"] == "2023-06-01"
    assert "sk-ant-secret" not in json.dumps(payload)
    assert payload["messages"] == [{"role": "user", "content": "bonjour"}]
    assert all(name in payload["system"] for name in INTENTS)
    assert "temperature" not in payload and "budget_tokens" not in json.dumps(payload)
    assert 0 < timeout <= 60


def test_name_carries_the_model_so_cache_is_per_model() -> None:
    a = ClaudeInterpreter(INTENTS, api_key="k", model="claude-haiku-5-5", transport=Spy())
    b = ClaudeInterpreter(INTENTS, api_key="k", model="claude-opus-5-5", transport=Spy())
    assert a.name != b.name and "claude-haiku-5-5" in a.name


def test_reply_with_thinking_block_uses_the_text_block() -> None:
    body = {
        "stop_reason": "end_turn",
        "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": GOOD}],
    }
    assert make(Spy(body)).interpret("salut").intent == "greet"


@pytest.mark.parametrize(
    "body",
    [
        reply(GOOD, stop="refusal"),
        reply(GOOD, stop="max_tokens"),
        reply("pas du json"),
        reply('{"intent": "rm_rf", "params": {}, "language": "fr", "confidence": 1}'),
        {"stop_reason": "end_turn", "content": []},
        {"stop_reason": "end_turn"},
        {"stop_reason": "end_turn", "content": "x"},
        {"stop_reason": "end_turn", "content": [{"type": "text", "text": 3}]},
        ["not", "a", "dict"],
    ],
)
def test_bad_replies_are_refused(body: Any) -> None:
    with pytest.raises(InterpreterError):
        make(Spy(body)).interpret("x")


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.URLError("down"),
        TimeoutError(),
        ConnectionResetError(),
        urllib.error.HTTPError(API_URL, 401, "unauthorized", {}, None),  # type: ignore[arg-type]
    ],
)
def test_network_errors_become_interpreter_errors_without_the_key(error: Exception) -> None:
    with pytest.raises(InterpreterError) as raised:
        make(Spy(error=error)).interpret("x")
    assert "sk-ant-secret" not in str(raised.value)


def test_oversized_sentence_is_refused_before_any_send() -> None:
    spy = Spy(reply(GOOD))
    with pytest.raises(InterpreterError):
        make(spy).interpret("a" * 5000)
    assert spy.calls == []


def test_empty_key_is_refused_at_construction() -> None:
    with pytest.raises(InterpreterError):
        ClaudeInterpreter(INTENTS, api_key="  ", transport=Spy())


def test_environment_activation_is_explicit() -> None:
    assert from_environment(INTENTS, {}) is None
    assert from_environment(INTENTS, {"ANTHROPIC_API_KEY": "k"}) is None  # key alone: off
    on = {"ANTHROPIC_API_KEY": "k", "AXIOME_INTERPRETER": "claude"}
    assert from_environment(INTENTS, on) is not None
    assert from_environment(INTENTS, {"AXIOME_INTERPRETER": "claude"}) is None
    custom = {**on, "AXIOME_INTERPRETER_MODEL": "claude-sonnet-5-5"}
    interpreter = from_environment(INTENTS, custom)
    assert interpreter is not None and "claude-sonnet-5-5" in interpreter.name


def test_repr_never_shows_the_key() -> None:
    assert "sk-ant-secret" not in repr(make(Spy()))
