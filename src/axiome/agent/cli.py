"""``--tools`` and ``--prepare-commit`` (kept out of ``cli/main.py``)."""

from __future__ import annotations

from axiome.agent.runner import Agent
from axiome.agent.tools import Effect, ToolCall, default_tools
from axiome.i18n import t

_PERMISSION = {
    "run_command": "agent.perm.mixed",
    "prepare_commit": "agent.perm.prepare",
}


def list_tools() -> int:
    for name, tool in sorted(default_tools().items()):
        key = _PERMISSION.get(
            name, "agent.perm.read" if tool.effect is Effect.READ else "agent.perm.confirm"
        )
        print(
            t(
                "agent.tools.line",
                name=name,
                effect=t(f"agent.effect.{tool.effect.value}"),
                permission=t(key),
                description=t(tool.description_key),
            )
        )
    return 0


def _ask(_question: str) -> bool:
    try:
        answer = input(f"{t('agent.pc.confirm')} [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes", "o", "oui")


def prepare_commit(repo: str, *, commit: bool) -> int:
    """Print the proposal; commit only if ``commit`` and the user confirms."""
    agent = Agent(repo, confirm=_ask if commit else None)
    result = agent.call(ToolCall("prepare_commit", {"commit": True} if commit else {}))
    print(result.output)
    return 0 if result.ok else 1
