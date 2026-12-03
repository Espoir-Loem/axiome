"""A toy git repository, created in a temporary directory."""

from __future__ import annotations

import subprocess
from pathlib import Path

CALC_OK = "def add(a, b):\n    return a + b\n"
CALC_BUG = "def add(a, b):\n    return a - b\n"
TEST = "from calc import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    )
    return done.stdout


def write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_repo(root: Path, *, bug: bool = False) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "toy@example.invalid")
    git(root, "config", "user.name", "Toy")
    git(root, "config", "commit.gpgsign", "false")
    write(root, "src/calc.py", CALC_BUG if bug else CALC_OK)
    write(root, "tests/test_calc.py", TEST)
    write(root, "pytest.ini", "[pytest]\npythonpath = src\n")
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "chore: initial")
    return root
