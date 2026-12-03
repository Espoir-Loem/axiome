"""The agent: policy, execution and journal around the tools."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Mapping
from pathlib import Path

from axiome.agent.journal import Entry, Journal
from axiome.agent.permissions import Confirm, Policy
from axiome.agent.tools import Tool, ToolCall, ToolResult, default_tools


class Agent:
    """Runs tool calls under a policy and journals each of them."""

    def __init__(
        self,
        root: str | Path,
        *,
        confirm: Confirm | None = None,
        journal: Journal | None = None,
        tools: Mapping[str, Tool] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.root = Path(root)
        self.policy = Policy(confirm)
        self.journal = journal if journal is not None else Journal()
        self.tools = dict(tools) if tools is not None else default_tools()
        self._clock = clock

    def call(self, call: ToolCall) -> ToolResult:
        tool = self.tools.get(call.name)
        if tool is None:
            self._log(call, "unknown_tool", ToolResult(False, "unknown_tool"))
            return ToolResult(False, "unknown_tool")
        invalid = tool.check(call.args)
        if invalid is not None:
            result = ToolResult(False, "bad_args", invalid)
            self._log(call, "bad_args", result)
            return result
        decision = self.policy.decide(tool, call)
        if not decision.allowed:
            result = ToolResult(False, "denied", decision.code)
            self._log(call, decision.code, result)
            return result
        started = self._clock()
        result = tool.handler(self.root, call.args)
        result = ToolResult(
            result.ok, result.code, result.output, result.truncated, self._clock() - started
        )
        self._log(call, decision.code, result)
        return result

    def replay_call(self, tool: str, args: Mapping[str, object]) -> Entry:
        """Run a journaled read-only call again, outside the journal."""
        result = self.tools[tool].handler(self.root, args)
        return {"ok": result.ok, "code": result.code, "digest": _digest(result.output)}

    def _log(self, call: ToolCall, decision: str, result: ToolResult) -> None:
        self.journal.record(
            {
                "event": "call",
                "tool": call.name,
                "args": dict(sorted(call.args.items())),
                "decision": decision,
                "ok": result.ok,
                "code": result.code,
                "digest": _digest(result.output),
                "truncated": result.truncated,
            }
        )


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
