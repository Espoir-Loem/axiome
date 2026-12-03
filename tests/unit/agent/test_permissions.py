"""Permission policy: read-only by default, confirmation, push always refused."""

from __future__ import annotations

import pytest

from axiome.agent.permissions import Policy, classify_command
from axiome.agent.tools import Effect, ToolCall, default_tools


def _decide(command: str, confirm: bool | None) -> tuple[bool, str]:
    asked: list[str] = []

    def callback(question: str) -> bool:
        asked.append(question)
        return bool(confirm)

    policy = Policy(callback if confirm is not None else None)
    tools = default_tools()
    decision = policy.decide(tools["run_command"], ToolCall("run_command", {"command": command}))
    assert decision.asked == bool(asked)
    return decision.allowed, decision.code


@pytest.mark.parametrize("command", ["python -V", "pytest -q", "ruff check .", "mypy src"])
def test_whitelisted_commands_need_no_confirmation(command: str) -> None:
    assert _decide(command, None) == (True, "allowed_whitelist")


@pytest.mark.parametrize("command", ["git status", "git diff --stat", "git log -3"])
def test_read_only_git_is_whitelisted(command: str) -> None:
    assert _decide(command, None) == (True, "allowed_whitelist")


@pytest.mark.parametrize(
    "command",
    ["curl http://x", "git commit -m x", "git add .", "git reset --hard", "git checkout main"],
)
def test_other_commands_are_refused_by_default(command: str) -> None:
    assert _decide(command, None) == (False, "denied_unconfirmed")


@pytest.mark.parametrize("command", ["curl http://x", "git commit -m x", "git add ."])
def test_confirmation_allows_them(command: str) -> None:
    assert _decide(command, True) == (True, "confirmed")
    assert _decide(command, False) == (False, "denied_unconfirmed")


@pytest.mark.parametrize("command", ["git push", "git push origin main", "git -c a=b push -f"])
def test_push_is_refused_even_when_confirmed(command: str) -> None:
    assert _decide(command, True) == (False, "denied_push")
    assert _decide(command, None) == (False, "denied_push")


def test_git_option_smuggling_is_not_whitelisted() -> None:
    assert classify_command(["git", "diff", "--output=x"]) == "confirm"
    assert classify_command(["git", "-c", "core.pager=x", "log"]) == "confirm"
    assert classify_command(["/bin/python", "-V"]) == "confirm"
    assert classify_command([]) == "confirm"


def test_read_tools_are_allowed_and_default_is_read_only() -> None:
    tools = default_tools()
    policy = Policy(None)
    assert tools["read_file"].effect is Effect.READ
    assert policy.decide(tools["read_file"], ToolCall("read_file", {"path": "a"})).allowed
