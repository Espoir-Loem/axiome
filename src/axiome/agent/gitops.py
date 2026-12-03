"""Git access for the agent.

``sandbox.py`` stays the only place that runs untrusted code. Git, in
contrast, must see the real ``.git`` directory (the sandbox copy excludes it),
so the agent runs the git binary itself with a fixed argument vector, no
shell, no pager, no prompt and a timeout. Which subcommands may run is decided
by :mod:`axiome.agent.permissions`, never here.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class GitResult:
    returncode: int
    out: str


def run_git(root: Path, args: Sequence[str], *, timeout: int = 30) -> GitResult:
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", str(root)),
        "GIT_PAGER": "cat",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        # The repository is the directory itself, never one found above it.
        "GIT_CEILING_DIRECTORIES": str(root.resolve().parent),
        "LC_ALL": "C.UTF-8",
    }
    try:
        done = subprocess.run(
            ["git", "-C", str(root), "--no-pager", *args],
            capture_output=True,
            timeout=timeout,
            env=environment,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return GitResult(124, "timeout")
    except OSError as exc:
        return GitResult(127, str(exc))
    text = done.stdout.decode("utf-8", errors="replace")
    if done.returncode != 0:
        text += done.stderr.decode("utf-8", errors="replace")
    return GitResult(done.returncode, text)
