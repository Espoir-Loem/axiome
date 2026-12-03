"""Tools: bounded output, sandboxed commands, path confinement."""

from __future__ import annotations

from pathlib import Path

from axiome.agent.runner import Agent
from axiome.agent.tools import MAX_OUTPUT, ToolCall, ToolResult, truncate


def test_truncate_marks_the_cut() -> None:
    text, cut = truncate("x" * 50, 10)
    assert cut and len(text) <= 10 + 40
    assert truncate("short", 10) == ("short", False)


def test_duration_is_not_compared() -> None:
    assert ToolResult(True, "ok", "x", duration=1.0) == ToolResult(True, "ok", "x", duration=9.0)


def test_read_file_bounded_and_confined(tmp_path: Path) -> None:
    (tmp_path / "big.txt").write_text("a" * (MAX_OUTPUT * 2), encoding="utf-8")
    agent = Agent(tmp_path)
    big = agent.call(ToolCall("read_file", {"path": "big.txt"}))
    assert big.ok and big.truncated
    outside = agent.call(ToolCall("read_file", {"path": "../etc/passwd"}))
    assert not outside.ok and outside.code == "outside_root"
    assert agent.call(ToolCall("read_file", {"path": "missing"})).code == "not_found"
    assert agent.call(ToolCall("read_file", {})).code == "bad_args"
    assert agent.call(ToolCall("nope", {})).code == "unknown_tool"


def test_search_files_is_bounded_and_sorted(tmp_path: Path) -> None:
    for name in ("b.py", "a.py"):
        (tmp_path / name).write_text("needle\nother\n", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "c.py").write_text("needle", encoding="utf-8")
    result = Agent(tmp_path).call(ToolCall("search_files", {"pattern": "needle"}))
    assert result.output.splitlines() == ["a.py:1: needle", "b.py:1: needle"]
    limited = Agent(tmp_path).call(ToolCall("search_files", {"pattern": "needle", "limit": 1}))
    assert limited.truncated and len(limited.output.splitlines()) == 1


def test_run_command_truncates_output(tmp_path: Path) -> None:
    result = Agent(tmp_path).call(
        ToolCall("run_command", {"command": "python -c \"print('y' * 100000)\""})
    )
    assert result.truncated and len(result.output) <= MAX_OUTPUT + 80


def test_run_command_times_out(tmp_path: Path) -> None:
    command = "python -c 'import time; time.sleep(30)'"
    result = Agent(tmp_path).call(ToolCall("run_command", {"command": command, "timeout": 1}))
    assert not result.ok and result.code == "timeout"


def test_run_command_runs_in_a_copy(tmp_path: Path) -> None:
    command = 'python -c \'open("new.txt", "w").write("x")\''
    result = Agent(tmp_path).call(ToolCall("run_command", {"command": command}))
    assert result.ok and not (tmp_path / "new.txt").exists()


def test_run_command_failure_and_bad_syntax(tmp_path: Path) -> None:
    agent = Agent(tmp_path, confirm=lambda _q: True)
    failing = ToolCall("run_command", {"command": "python -c 'raise SystemExit(3)'"})
    assert agent.call(failing).code == "failed"
    assert agent.call(ToolCall("run_command", {"command": "python -c 'x"})).code == "bad_args"
    assert agent.call(ToolCall("run_command", {"command": "no-such-program-xyz"})).code == "failed"
    assert (
        Agent(tmp_path).call(ToolCall("run_command", {"command": "python -c 'x"})).code == "denied"
    )
