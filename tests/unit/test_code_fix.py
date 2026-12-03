from __future__ import annotations

from pathlib import Path

import pytest

from axiome.code.fix import apply, failing_file, propose
from axiome.core.errors import CodeError


def test_failing_file_prefers_deepest_project_file(tmp_path: Path) -> None:
    for name in ("src/a.py", "src/b.py", "tests/test_a.py", "/usr/lib/x.py"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        if not name.startswith("/"):
            (tmp_path / name).write_text("")
    output = (
        "tests/test_a.py:3: in t\nsrc/a.py:2: in f\nsrc/b.py:9: in g\n"
        "/usr/lib/x.py:1: E\nE assert src/zzz.py:1: x"
    )
    assert failing_file(tmp_path, output) == "src/b.py"


def test_failing_file_falls_back_to_test_imports(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("")
    (tmp_path / "pkg" / "m.py").write_text("x = 1\n")
    (tmp_path / "t_test.py").write_text("import os\nimport pkg.m\nfrom pkg import m\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_q.py").write_text("from pkg.m import x\nimport pkg.nope\n")
    assert failing_file(tmp_path, "tests/test_q.py:1: AssertionError") == "pkg/m.py"
    (tmp_path / "tests" / "test_bad.py").write_text("def (:\n")
    with pytest.raises(CodeError):
        failing_file(tmp_path, "tests/test_bad.py:1: E")


def test_apply_requires_an_accepted_patch(tmp_path: Path) -> None:
    (tmp_path / "test_t.py").write_text("def test_x():\n    assert True\n")
    outcome = propose(tmp_path)
    assert outcome.passing
    with pytest.raises(CodeError):
        apply(tmp_path, outcome)


def test_failing_file_reads_windows_separators(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("")
    assert failing_file(tmp_path, "src\\a.py:2: in f\n") == "src/a.py"
