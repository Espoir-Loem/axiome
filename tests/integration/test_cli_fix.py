"""``axiome --fix``: repair a failing toy project with a verified patch."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

from axiome.cli.main import main
from axiome.code.fix import FixOutcome, propose

BROKEN = "def can_ride(age: int) -> bool:\n    return age < 12\n"
TEST = (
    "from toy.rules import can_ride\n\n\ndef test_boundary() -> None:\n"
    "    assert can_ride(12)\n    assert not can_ride(13)\n"
)


def _project(tmp_path: Path, source: str = BROKEN, test: str = TEST) -> Path:
    (tmp_path / "toy").mkdir()
    (tmp_path / "toy" / "__init__.py").write_text("")
    (tmp_path / "toy" / "rules.py").write_text(source)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_rules.py").write_text(test)
    return tmp_path


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_passing_tests(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _project(tmp_path, "def can_ride(age: int) -> bool:\n    return age <= 12\n")
    assert main(["--fix", str(root)]) == 0
    assert "Nothing to repair" in capsys.readouterr().out


def test_proposes_without_writing_then_applies(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _project(tmp_path)
    source = root / "toy" / "rules.py"
    before = _sha(source)
    assert main(["--fix", str(root), "--budget", "8"]) == 0
    out = capsys.readouterr().out
    assert "-    return age < 12" in out
    assert "+    return age" in out  # the tests decide which equivalent fix is kept
    assert "attempts" in out
    assert _sha(source) == before
    assert main(["--fix", str(root), "--apply"]) == 0
    fixed = source.read_text()
    assert fixed != BROKEN
    assert fixed.endswith("\n")
    assert fixed.startswith("def can_ride")
    assert "applied" in capsys.readouterr().out
    assert main(["--fix", str(root)]) == 0
    assert "Nothing to repair" in capsys.readouterr().out


def test_french_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _project(tmp_path)
    assert main(["--lang", "fr", "--fix", str(root)]) == 0
    out = capsys.readouterr().out
    assert "Correctif trouvé" in out
    assert "Aucun fichier modifié" in out


def test_explicit_file_and_tests(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _project(tmp_path)
    args = ["--fix", str(root), "--fix-file", "toy/rules.py", "--fix-tests", "tests"]
    assert main(args) == 0
    assert "+    return age" in capsys.readouterr().out


def test_no_fix_is_honest(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _project(tmp_path, "def can_ride(age: int) -> bool:\n    return 'x'\n")
    assert main(["--fix", str(root), "--budget", "3"]) == 1
    out = capsys.readouterr().out
    assert "No fix found" in out
    assert "Axiome" not in out
    assert (root / "toy" / "rules.py").read_text().endswith("return 'x'\n")


def test_no_fix_in_french(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _project(tmp_path, "def can_ride(age: int) -> bool:\n    return 'x'\n")
    assert main(["--lang", "fr", "--fix", str(root), "--budget", "2"]) == 1
    assert "Aucun correctif trouvé" in capsys.readouterr().out


def test_apply_refused_when_file_changed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _project(tmp_path)
    source = root / "toy" / "rules.py"

    def racing(root: str, tests: tuple[str, ...], **kwargs: Any) -> FixOutcome:
        outcome = propose(root, tests, **kwargs)
        source.write_text(BROKEN + "# edited meanwhile\n")
        return outcome

    monkeypatch.setattr("axiome.cli.main.propose", racing)
    assert main(["--fix", str(root), "--apply"]) == 1
    assert "changed since the search" in capsys.readouterr().out
    assert source.read_text().endswith("# edited meanwhile\n")
    assert source.read_text() == BROKEN + "# edited meanwhile\n"


def test_no_target_in_traceback(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _project(tmp_path, test="def test_x() -> None:\n    assert 1 == 2\n")
    assert main(["--fix", str(root)]) == 1
    assert "--fix-file" in capsys.readouterr().out
