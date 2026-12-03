"""The journal is append-only, deterministic and replayable."""

from __future__ import annotations

from pathlib import Path

from axiome.agent.journal import Journal, replay, replay_mismatches
from axiome.agent.runner import Agent
from axiome.agent.tools import ToolCall


def _session(root: Path, path: Path) -> Agent:
    (root / "a.txt").write_text("hello\nworld\n", encoding="utf-8")
    return Agent(root, journal=Journal(path))


def test_two_runs_give_identical_journals(tmp_path: Path) -> None:
    lines = []
    for name in ("one", "two"):
        root = tmp_path / name
        root.mkdir()
        agent = _session(root, tmp_path / f"{name}.jsonl")
        agent.call(ToolCall("read_file", {"path": "a.txt"}))
        agent.call(ToolCall("run_command", {"command": "curl http://x"}))
        lines.append((tmp_path / f"{name}.jsonl").read_text(encoding="utf-8"))
    assert lines[0] == lines[1]
    assert '"seq": 1' in lines[0] and "time" not in lines[0]


def test_journal_is_append_only(tmp_path: Path) -> None:
    path = tmp_path / "j.jsonl"
    Journal(path).record({"event": "x"})
    second = Journal(path)
    assert second.record({"event": "y"}) == 2
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2


def test_replay_reproduces_outputs(tmp_path: Path) -> None:
    path = tmp_path / "j.jsonl"
    root = tmp_path / "repo"
    root.mkdir()
    agent = _session(root, path)
    agent.call(ToolCall("read_file", {"path": "a.txt"}))
    agent.call(ToolCall("search_files", {"pattern": "world"}))
    entries = Journal.load(path)
    assert [e["tool"] for e in entries if e["event"] == "call"] == ["read_file", "search_files"]
    assert replay_mismatches(entries, replay(entries, agent)) == []
    (root / "a.txt").write_text("changed", encoding="utf-8")
    assert replay_mismatches(entries, replay(entries, agent)) == [1, 2]


def test_in_memory_journal_without_file() -> None:
    journal = Journal()
    journal.record({"event": "x"})
    assert journal.entries[0]["seq"] == 1
