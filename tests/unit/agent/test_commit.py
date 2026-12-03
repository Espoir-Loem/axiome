"""prepare_commit: proposal from the diff, never a commit on its own."""

from __future__ import annotations

from pathlib import Path

from axiome.agent.commit import classify, prepare
from axiome.agent.runner import Agent
from axiome.agent.tools import ToolCall

from .toyrepo import git, make_repo, write


def _snapshot(root: Path) -> tuple[str, str]:
    return git(root, "rev-parse", "HEAD"), git(root, "status", "--porcelain=v1")


def test_clean_repository_has_nothing_to_commit(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "r")
    proposal = prepare(root)
    assert proposal.empty and proposal.message == ""
    result = Agent(root).call(ToolCall("prepare_commit", {}))
    assert result.ok and result.code == "empty"


def test_types_are_deduced_from_paths() -> None:
    assert classify("tests/unit/test_x.py", new=False)[0] == "test"
    assert classify("docs/rfc/x.md", new=False)[0] == "docs"
    assert classify("CHANGELOG.md", new=False)[0] == "docs"
    assert classify("README.md", new=False)[0] == "docs"
    assert classify("src/axiome/agent/x.py", new=True) == ("feat", "agent")
    assert classify("src/axiome/agent/x.py", new=False) == ("feat", "agent")
    assert classify("src/axiome/agent/x.py", new=False, deleted=2) == ("fix", "agent")
    assert classify(".github/workflows/ci.yml", new=False)[0] == "ci"
    assert classify("pyproject.toml", new=False)[0] == "build"
    assert classify("misc.txt", new=False)[0] == "chore"


def test_proposal_for_a_source_fix_with_its_test(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "r")
    write(root, "src/calc.py", "def add(a, b):\n    return b + a\n")
    write(
        root,
        "tests/test_calc.py",
        "from calc import add\n\n\ndef test_a():\n    assert add(2, 2) == 4\n",
    )
    proposal = prepare(root)
    assert proposal.message.split(":")[0] == "fix(calc)"
    assert proposal.files == ("src/calc.py", "tests/test_calc.py")
    assert proposal.groups == {"fix": ("src/calc.py",), "test": ("tests/test_calc.py",)}


def test_staged_then_unstaged_and_untracked(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "r")
    write(root, "docs/guide.md", "# g\n")
    git(root, "add", "docs/guide.md")
    write(root, "src/pkg/new.py", "x = 1\n")
    proposal = prepare(root)
    assert proposal.files == ("docs/guide.md", "src/pkg/new.py")
    assert proposal.message.startswith("feat(pkg):")


def test_message_never_has_attribution(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "r")
    write(root, "src/pkg/new.py", "x = 1\n")
    message = prepare(root).message
    lowered = message.lower()
    assert "co-authored-by" not in lowered and "generated" not in lowered
    assert "\n" not in message and len(message) <= 72 and message.isascii()


def test_large_diff_alert(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "r")
    write(root, "src/pkg/big.py", "x = 1\n" * 450)
    proposal = prepare(root)
    assert any(a.code == "diff_large" for a in proposal.alerts)
    assert proposal.lines == 450


def test_secret_alert(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "r")
    for name in (".env", "keys/server.pem", "credentials.json"):
        write(root, name, "TOKEN=1\n")
    secrets = [a.detail for a in prepare(root).alerts if a.code == "secret"]
    assert secrets == [".env", "credentials.json", "keys/server.pem"]


def test_proposal_does_not_modify_the_repository(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "r")
    write(root, "src/pkg/new.py", "x = 1\n")
    git(root, "add", "src/pkg/new.py")
    write(root, "docs/a.md", "a\n")
    before = _snapshot(root)
    Agent(root).call(ToolCall("prepare_commit", {}))
    assert _snapshot(root) == before


def test_commit_needs_confirmation(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "r")
    write(root, "src/pkg/new.py", "x = 1\n")
    before = _snapshot(root)
    refused = Agent(root).call(ToolCall("prepare_commit", {"commit": True}))
    assert not refused.ok and refused.code == "denied"
    assert _snapshot(root) == before
    assert (
        not Agent(root, confirm=lambda _q: False)
        .call(ToolCall("prepare_commit", {"commit": True}))
        .ok
    )
    assert _snapshot(root) == before


def test_commit_after_confirmation(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "r")
    write(root, "src/pkg/new.py", "x = 1\n")
    result = Agent(root, confirm=lambda _q: True).call(ToolCall("prepare_commit", {"commit": True}))
    assert result.ok
    assert git(root, "log", "-1", "--format=%s").strip() == "feat(pkg): add new"
    assert "co-authored-by" not in git(root, "log", "-1", "--format=%B").lower()
    assert git(root, "status", "--porcelain=v1") == ""


def test_commit_refused_when_a_secret_is_present(tmp_path: Path) -> None:
    root = make_repo(tmp_path / "r")
    write(root, ".env", "TOKEN=1\n")
    before = _snapshot(root)
    result = Agent(root, confirm=lambda _q: True).call(ToolCall("prepare_commit", {"commit": True}))
    assert not result.ok and result.code == "secret"
    assert _snapshot(root) == before


def test_not_a_repository(tmp_path: Path) -> None:
    result = Agent(tmp_path).call(ToolCall("prepare_commit", {}))
    assert not result.ok and result.code == "not_a_repository"
