"""Line editing and persistent history of the REPL, through the standard ``readline``.

Only an interactive terminal gets it: a pipe or a script keeps the plain ``input``.
The history file lives in the XDG data directory of Axiome (never in a repository),
holds at most :data:`HISTORY_LENGTH` lines, and ``AXIOME_NO_HISTORY=1`` turns it off.
"""

from __future__ import annotations

import atexit
import contextlib
import importlib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

HISTORY_LENGTH = 1000
TRUE = frozenset({"1", "true", "yes", "on"})


def history_path(env: Mapping[str, str], home: Path) -> Path:
    data = env.get("XDG_DATA_HOME") or str(home / ".local" / "share")
    return Path(data) / "axiome" / "history"


def _backend() -> Any | None:
    try:
        return importlib.import_module("readline")
    except ImportError:  # Windows without pyreadline: the plain prompt is kept
        return None


def enable(
    env: Mapping[str, str],
    *,
    interactive: bool,
    home: Path | None = None,
    backend: Callable[[], Any | None] = _backend,
    register: Callable[[Callable[[], None]], object] = atexit.register,
) -> Path | None:
    """Turn on arrow keys, Ctrl-A/E and the history; the history file, or None if off."""
    if not interactive or env.get("AXIOME_NO_HISTORY", "").lower() in TRUE:
        return None
    readline = backend()
    if readline is None:
        return None
    path = history_path(env, home or Path.home())
    readline.set_history_length(HISTORY_LENGTH)
    with contextlib.suppress(OSError):  # first run: no file yet
        readline.read_history_file(str(path))

    def save() -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            readline.write_history_file(str(path))
        except OSError:  # read-only home: the session goes on without a history
            pass

    register(save)
    return path
