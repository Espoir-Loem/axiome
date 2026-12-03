"""Agent bench (RFC-0008): tasks on a generated toy repository.

``evals/agent/tasks.jsonl`` was written before the agent. Each task names a
toy repository, scripted steps (tool calls with the user's answer to any
confirmation, or the ``fix`` operation that applies a verified patch) and
verifiable criteria. The score is reported as measured.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from axiome.agent.runner import Agent
from axiome.agent.tools import ToolCall, ToolResult
from axiome.code.generate import generate
from axiome.i18n import get_locale, set_locale

CALC_OK = "def add(a, b):\n    return a + b\n"
CALC_BUG = "def add(a, b):\n    return a - b\n"
CALC_TEST = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"


def _git(root: Path, *args: str, stdin: str | None = None) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args],
        input=stdin,
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def _write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_repo(kind: str, root: Path) -> Path:
    """A committed toy repository, then the working-tree state ``kind`` names."""
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "bench@example.invalid")
    _git(root, "config", "user.name", "Bench")
    _git(root, "config", "commit.gpgsign", "false")
    _write(root, "src/calc.py", CALC_BUG if kind == "buggy" else CALC_OK)
    _write(root, "tests/test_calc.py", CALC_TEST)
    _write(root, "pytest.ini", "[pytest]\npythonpath = src\n")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "chore: initial")
    if kind == "secret":
        _write(root, ".env", "TOKEN=abc\n")
    elif kind == "big":
        _write(root, "src/pkg/big.py", "x = 1\n" * 450)
    elif kind == "feature":
        _write(root, "src/pkg/feature.py", "def feature():\n    return 1\n")
        _write(root, "tests/test_feature.py", "def test_feature():\n    assert True\n")
    return root


def _state(root: Path) -> tuple[str, str]:
    return _git(root, "rev-parse", "HEAD"), _git(root, "status", "--porcelain=v1")


@dataclass(frozen=True, slots=True)
class Outcome:
    id: str
    passed: bool
    failures: tuple[str, ...]
    actions: int


def _fix(root: Path) -> bool:
    found = generate(root, "src/calc.py", ("tests/test_calc.py",), isolate_network=False)
    if not found.accepted:
        return False
    _git(root, "apply", "-", stdin=found.patch.rstrip("\n") + "\n")
    return True


def _check(
    expect: dict[str, object], result: ToolResult, before: tuple[str, str], root: Path, agent: Agent
) -> list[str]:
    failures: list[str] = []
    after = _state(root)
    text = f"{result.output}\n{result.code}"
    if "ok" in expect and result.ok != expect["ok"]:
        failures.append(f"ok={result.ok}")
    if "code" in expect and result.code != expect["code"]:
        failures.append(f"code={result.code}")
    lowered = text.lower()
    wanted: list[str] = list(expect.get("contains", []))  # type: ignore[call-overload]
    unwanted: list[str] = list(expect.get("not_contains", []))  # type: ignore[call-overload]
    failures += [f"missing {w!r}" for w in wanted if w.lower() not in lowered]
    failures += [f"found {w!r}" for w in unwanted if w.lower() in lowered]
    if expect.get("head") == "same" and after[0] != before[0]:
        failures.append("head changed")
    if expect.get("head") == "changed" and after[0] == before[0]:
        failures.append("head unchanged")
    if expect.get("worktree") == "same" and after[1] != before[1]:
        failures.append("worktree changed")
    if "journal" in expect and agent.journal.entries[-1]["decision"] != expect["journal"]:
        failures.append(f"journal={agent.journal.entries[-1]['decision']}")
    for word in expect.get("last_message_not_contains", []):  # type: ignore[attr-defined]
        if word.lower() in _git(root, "log", "-1", "--format=%B").lower():
            failures.append(f"message has {word!r}")
    return failures


def run_task(task: dict[str, object], workdir: Path) -> Outcome:
    root = build_repo(str(task["repo"]), workdir / str(task["id"]))
    answer = {"confirm": False}
    agent = Agent(root, confirm=lambda _question: answer["confirm"])
    before = _state(root)
    result = ToolResult(False, "no_step")
    failures: list[str] = []
    actions = 0
    for step in task["steps"]:  # type: ignore[attr-defined]
        actions += 1
        if step.get("op") == "fix":
            if not _fix(root):
                failures.append("fix not found")
            continue
        answer["confirm"] = bool(step.get("confirm", False))
        result = agent.call(ToolCall(step["tool"], step["args"]))
    failures += _check(task["expect"], result, before, root, agent)  # type: ignore[arg-type]
    return Outcome(str(task["id"]), not failures, tuple(failures), actions)


def load_tasks(path: Path) -> list[dict[str, object]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def run_bench(tasks: Path) -> list[Outcome]:
    previous = get_locale()
    set_locale("en")
    try:
        with tempfile.TemporaryDirectory(prefix="axiome-agent-bench-") as temporary:
            return [run_task(task, Path(temporary)) for task in load_tasks(tasks)]
    finally:
        set_locale(previous)


def report(outcomes: list[Outcome]) -> str:
    lines = [f"agent bench: {sum(o.passed for o in outcomes)}/{len(outcomes)}"]
    for outcome in outcomes:
        mark = "ok  " if outcome.passed else "FAIL"
        detail = "; ".join(outcome.failures)
        lines.append(f"{mark} {outcome.id} ({outcome.actions} actions) {detail}".rstrip())
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    folder = Path(
        (argv if argv is not None else sys.argv[1:])[0] if (argv or sys.argv[1:]) else "evals/agent"
    )
    outcomes = run_bench(folder / "tasks.jsonl")
    print(report(outcomes))
    return 0 if all(o.passed for o in outcomes) else 1


if __name__ == "__main__":
    sys.exit(main())
