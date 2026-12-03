"""Tool protocol and the phase-1 tools (RFC-0008).

A tool has a name, a small input schema, an effect and an i18n description.
Handlers never raise on bad input: they return a :class:`ToolResult` whose
``code`` says what happened. Output is always truncated to a ceiling.
"""

from __future__ import annotations

import shlex
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from axiome.agent import gitops
from axiome.code import sandbox
from axiome.code.source import IGNORED_DIRECTORIES

MAX_OUTPUT = 16_000
MAX_FILE_BYTES = 1_000_000
MAX_TIMEOUT = 60
DEFAULT_TIMEOUT = 30
TRUNCATION_MARK = "\n[... truncated]"


class Effect(str, Enum):
    """What a tool may do to the world."""

    READ = "read"
    WRITE = "write"
    NETWORK = "network"
    COMMAND = "command"


@dataclass(frozen=True, slots=True)
class ToolCall:
    name: str
    args: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ToolResult:
    """Outcome of a call. ``duration`` is informative and never compared."""

    ok: bool
    code: str
    output: str = ""
    truncated: bool = False
    duration: float = field(default=0.0, compare=False)


Handler = Callable[[Path, Mapping[str, object]], ToolResult]


@dataclass(frozen=True, slots=True)
class Tool:
    """``schema`` maps argument names to ``str``/``int``/``bool``; ``?`` marks optional."""

    name: str
    effect: Effect
    schema: Mapping[str, str]
    handler: Handler

    @property
    def description_key(self) -> str:
        return f"agent.tool.{self.name}"

    def check(self, args: Mapping[str, object]) -> str | None:
        """Return the name of the first invalid argument, or ``None``."""
        types = {"str": str, "int": int, "bool": bool}
        for key in sorted(args):
            if key not in self.schema:
                return key
        for key, spec in self.schema.items():
            optional = spec.endswith("?")
            kind = types[spec.rstrip("?")]
            if key not in args:
                if optional:
                    continue
                return key
            value = args[key]
            if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
                return key
        return None


def truncate(text: str, limit: int = MAX_OUTPUT) -> tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit] + TRUNCATION_MARK, True


def _result(ok: bool, code: str, text: str, limit: int = MAX_OUTPUT) -> ToolResult:
    output, cut = truncate(text, limit)
    return ToolResult(ok, code, output, cut)


def resolve(root: Path, relative: str) -> Path | None:
    """The path inside ``root``, or ``None`` when it escapes the repository."""
    base = root.resolve()
    target = (base / relative).resolve()
    return target if target.is_relative_to(base) else None


def _read_file(root: Path, args: Mapping[str, object]) -> ToolResult:
    target = resolve(root, str(args["path"]))
    if target is None:
        return ToolResult(False, "outside_root")
    if not target.is_file():
        return ToolResult(False, "not_found")
    with target.open("rb") as handle:
        data = handle.read(MAX_FILE_BYTES)
    return _result(True, "ok", data.decode("utf-8", errors="replace"))


def _search_files(root: Path, args: Mapping[str, object]) -> ToolResult:
    pattern = str(args["pattern"])
    limit = int(args.get("limit", 50))  # type: ignore[call-overload]
    base = root.resolve()
    hits: list[str] = []
    cut = False
    for path in sorted(base.rglob("*")):
        relative = path.relative_to(base)
        if any(part in IGNORED_DIRECTORIES for part in relative.parts[:-1]):
            continue
        if not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            continue
        for number, line in enumerate(
            path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1
        ):
            if pattern in line:
                if len(hits) >= limit:
                    cut = True
                    break
                hits.append(f"{relative.as_posix()}:{number}: {line.strip()}")
        if cut:
            break
    output, text_cut = truncate("\n".join(hits))
    return ToolResult(True, "ok", output, cut or text_cut)


def _git_diff(root: Path, args: Mapping[str, object]) -> ToolResult:
    command = ["diff"]
    if args.get("staged"):
        command.append("--cached")
    result = gitops.run_git(root, command)
    return _result(result.returncode == 0, "ok" if result.returncode == 0 else "failed", result.out)


#: Programs run in the sandbox. ``python`` and the tools are launched through
#: the current interpreter so the whitelist never depends on ``PATH``.
SANDBOXED = {
    "python": [sys.executable],
    "python3": [sys.executable],
    "pytest": [sys.executable, "-m", "pytest"],
    "ruff": [sys.executable, "-m", "ruff"],
    "mypy": [sys.executable, "-m", "mypy"],
}


def split_command(text: str) -> list[str] | None:
    try:
        return shlex.split(text)
    except ValueError:
        return None


def _run_command(root: Path, args: Mapping[str, object]) -> ToolResult:
    argv = split_command(str(args["command"]))
    if not argv:
        return ToolResult(False, "bad_args")
    timeout = min(int(args.get("timeout", DEFAULT_TIMEOUT)), MAX_TIMEOUT)  # type: ignore[call-overload]
    if argv[0] == "git":
        git = gitops.run_git(root, argv[1:], timeout=timeout)
        ok = git.returncode == 0
        return _result(ok, "ok" if ok else "failed", git.out)
    command = [*SANDBOXED.get(argv[0], [argv[0]]), *argv[1:]]
    limits = sandbox.SandboxLimits(timeout_seconds=float(timeout), output_bytes=MAX_OUTPUT * 2)
    try:
        run = sandbox.run(root, command, limits)
    except OSError:
        return ToolResult(False, "failed", argv[0])
    text = run.stdout + (("\n" + run.stderr) if run.stderr else "")
    code = "timeout" if run.timed_out else ("ok" if run.passed else "failed")
    result = _result(run.passed, code, text)
    return ToolResult(result.ok, code, result.output, result.truncated or run.truncated)


def default_tools() -> dict[str, Tool]:
    """The phase-1 tools, by name."""
    from axiome.agent.commit import PREPARE_COMMIT  # noqa: PLC0415 - commit imports this module

    tools = [
        Tool("read_file", Effect.READ, {"path": "str"}, _read_file),
        Tool("search_files", Effect.READ, {"pattern": "str", "limit": "int?"}, _search_files),
        Tool("git_diff", Effect.READ, {"staged": "bool?"}, _git_diff),
        Tool("run_command", Effect.COMMAND, {"command": "str", "timeout": "int?"}, _run_command),
        PREPARE_COMMIT,
    ]
    return {tool.name: tool for tool in tools}
