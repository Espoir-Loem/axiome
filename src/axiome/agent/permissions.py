"""Permission policy (RFC-0008): read-only by default, explicit confirmation.

* read tools run freely;
* writes, network, commands outside the whitelist, and every git command that
  changes anything (``add``, ``commit``, ``reset``, ``checkout``, ...) need an
  explicit confirmation, obtained through a callback;
* ``git push`` is refused outright, confirmation or not.

No callback means no confirmation. Every decision is returned with a code that
the agent journals.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from axiome.agent.tools import Effect, Tool, ToolCall, split_command

Confirm = Callable[[str], bool]

WHITELIST = ("python", "python3", "pytest", "ruff", "mypy")
READ_ONLY_GIT = ("status", "diff", "log")
#: Options that make a read-only git command run or write something else.
UNSAFE_GIT_OPTIONS = ("--output", "--ext-diff", "--open-files-in-pager", "--textconv", "-O")


@dataclass(frozen=True, slots=True)
class Decision:
    allowed: bool
    code: str
    asked: bool = False


def classify_command(argv: list[str]) -> str:
    """``whitelist``, ``confirm`` or ``forbidden`` for a parsed command line."""
    if not argv:
        return "confirm"
    if argv[0] == "git":
        if "push" in argv:
            return "forbidden"
        safe = (
            len(argv) > 1
            and argv[1] in READ_ONLY_GIT
            and not any(a.startswith(UNSAFE_GIT_OPTIONS) for a in argv[2:])
        )
        return "whitelist" if safe else "confirm"
    return "whitelist" if argv[0] in WHITELIST else "confirm"


class Policy:
    def __init__(self, confirm: Confirm | None = None) -> None:
        self._confirm = confirm

    def decide(self, tool: Tool, call: ToolCall) -> Decision:
        needs_confirmation = self._needs_confirmation(tool, call.args)
        if needs_confirmation == "forbidden":
            return Decision(False, "denied_push")
        if needs_confirmation == "no":
            return Decision(
                True, "allowed_read" if tool.effect is Effect.READ else "allowed_whitelist"
            )
        if self._confirm is None:
            return Decision(False, "denied_unconfirmed")
        question = f"{tool.name} {dict(sorted(call.args.items()))}"
        if self._confirm(question):
            return Decision(True, "confirmed", asked=True)
        return Decision(False, "denied_unconfirmed", asked=True)

    @staticmethod
    def _needs_confirmation(tool: Tool, args: Mapping[str, object]) -> str:
        if tool.name == "run_command":
            argv = split_command(str(args.get("command", "")))
            kind = classify_command(argv or [])
            return {"whitelist": "no", "confirm": "yes", "forbidden": "forbidden"}[kind]
        if tool.name == "prepare_commit":
            return "yes" if args.get("commit") else "no"
        return "no" if tool.effect is Effect.READ else "yes"
