"""``axiome --interpret``: no key means a clean refusal, a reply prints the directive."""

from __future__ import annotations

import json
from typing import Any

import pytest

from axiome.cli.main import main
from axiome.interpret import claude


def test_without_key_it_refuses_and_sends_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    def forbidden(*_: Any) -> dict[str, Any]:
        raise AssertionError("must not send")

    monkeypatch.setattr(claude, "_post", forbidden)
    assert main(["--lang", "fr", "--interpret", "salut"]) == 1
    assert "indisponible" in capsys.readouterr().out


def test_reply_is_printed_as_a_directive(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret")
    seen: list[dict[str, Any]] = []

    def fake(url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float) -> Any:
        seen.append(payload)
        intent = payload["system"].split("one of: ")[1].split(".")[0].split(", ")[0]
        text = json.dumps({"intent": intent, "params": {}, "language": "fr", "confidence": 0.8})
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}

    monkeypatch.setattr(claude, "_post", fake)
    assert main(["--interpret", "bonjour"]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)["language"] == "fr"
    assert "sk-ant-secret" not in out and seen
