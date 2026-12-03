"""REPL slash commands: a /word is never a web search; /connect proves the link."""

from __future__ import annotations

import json
from typing import Any

import pytest

from axiome.cli.main import main
from axiome.cli.slash import Slash
from axiome.i18n import set_locale

KEY = "sk-ant-secret"


@pytest.fixture(autouse=True)
def french() -> None:
    set_locale("fr")


class Spy:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail = fail

    def __call__(self, url: str, headers: dict[str, str], payload: dict[str, Any], t: float) -> Any:
        self.calls.append(payload)
        if self.fail:
            raise OSError("down")
        intent = payload["system"].split("one of: ")[1].split(".")[0].split(", ")[0]
        text = json.dumps({"intent": intent, "params": {}, "language": "en", "confidence": 0.9})
        return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}


def test_connect_without_key_sends_nothing() -> None:
    spy = Spy()
    slash = Slash(environment={}, transport=spy)
    assert "ANTHROPIC_API_KEY" in slash.run("/connect")
    assert spy.calls == [] and slash.interpreter is None


def test_connect_sends_only_the_probe_and_reports_the_model() -> None:
    spy = Spy()
    slash = Slash(environment={"ANTHROPIC_API_KEY": KEY}, transport=spy)
    out = slash.run("/connect")
    assert "claude-haiku-5-5" in out and KEY not in out
    assert [c["messages"][0]["content"] for c in spy.calls] == ["hello"]
    assert slash.interpreter is not None


def test_connect_failure_keeps_local_rules() -> None:
    slash = Slash(environment={"ANTHROPIC_API_KEY": KEY}, transport=Spy(fail=True))
    out = slash.run("/connect")
    assert "impossible" in out and KEY not in out
    assert slash.interpreter is None


def test_model_switch_disconnect_and_status() -> None:
    slash = Slash(environment={"ANTHROPIC_API_KEY": KEY}, transport=Spy())
    assert "d'abord /connect" in slash.run("/model claude-sonnet-5-5")
    slash.run("/connect")
    assert "claude-sonnet-5-5" in slash.run("/model claude-sonnet-5-5")
    assert "claude-sonnet-5-5" in slash.run("/interprète")
    assert "déconnecté" in slash.run("/disconnect")
    assert "règles locales" in slash.run("/interprète")


def test_unknown_and_unimplemented_commands() -> None:
    slash = Slash(environment={}, transport=Spy())
    assert "inconnue" in slash.run("/zzz")
    assert "pas encore disponible" in slash.run("/plan")
    assert "/connect" in slash.run("/aide")


def test_repl_never_searches_the_web_for_a_slash_command(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # never a real call in tests
    assert main(["--memory", "--offline", "--lang", "fr", "-c", "/connect", "-c", "/zzz"]) == 0
    out = capsys.readouterr().out
    assert "SNCF" not in out and "Wikipedia" not in out
    assert "inconnue" in out
