"""Terminal interface (RFC-0009): immutable state, pure rendering, command parsing.

Nothing here touches a terminal: the ``curses`` layer comes later and only draws the
lines produced by :func:`axiome.tui.render.rendre`.
"""

from __future__ import annotations

from axiome.tui.commands import Command, complete_commands, complete_paths, parse_command
from axiome.tui.render import rendre
from axiome.tui.state import Confirmation, Task, TuiState, Turn

__all__ = [
    "Command",
    "Confirmation",
    "Task",
    "TuiState",
    "Turn",
    "complete_commands",
    "complete_paths",
    "parse_command",
    "rendre",
]
