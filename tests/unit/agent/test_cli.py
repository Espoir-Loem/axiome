"""CLI hooks: --tools and --prepare-commit."""

from __future__ import annotations

from pathlib import Path

import pytest

from axiome.cli.main import main

from .toyrepo import git, make_repo, write


def test_tools_lists_every_tool_with_permissions(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--lang", "en", "--tools"]) == 0
    out = capsys.readouterr().out
    for name in ("read_file", "search_files", "run_command", "git_diff", "prepare_commit"):
        assert name in out
    assert "[command]" in out and "git push is always refused" in out
    assert main(["--lang", "fr", "--tools"]) == 0
    assert "[lecture]" in capsys.readouterr().out


def test_prepare_commit_prints_and_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_repo(tmp_path / "r")
    write(root, "src/pkg/new.py", "x = 1\n")
    before = git(root, "status", "--porcelain=v1")
    assert main(["--lang", "en", "--prepare-commit", "--repo", str(root)]) == 0
    out = capsys.readouterr().out
    assert "feat(pkg): add new" in out and "src/pkg/new.py" in out
    assert git(root, "status", "--porcelain=v1") == before


def test_prepare_commit_clean_and_french(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = make_repo(tmp_path / "r")
    assert main(["--lang", "fr", "--prepare-commit", "--repo", str(root)]) == 0
    assert "Rien à commiter" in capsys.readouterr().out


def test_prepare_commit_not_a_repository(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--lang", "en", "--prepare-commit", "--repo", str(tmp_path)]) == 1
    assert "Not a git repository" in capsys.readouterr().out


def test_commit_flag_commits_only_after_confirmation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    root = make_repo(tmp_path / "r")
    write(root, "src/pkg/new.py", "x = 1\n")
    head = git(root, "rev-parse", "HEAD")
    monkeypatch.setattr("builtins.input", lambda _prompt="": "n")
    assert main(["--lang", "en", "--prepare-commit", "--commit", "--repo", str(root)]) == 1
    assert git(root, "rev-parse", "HEAD") == head
    monkeypatch.setattr("builtins.input", lambda _prompt="": "y")
    assert main(["--lang", "en", "--prepare-commit", "--commit", "--repo", str(root)]) == 0
    assert git(root, "log", "-1", "--format=%s").strip() == "feat(pkg): add new"
    capsys.readouterr()
