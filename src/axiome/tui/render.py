"""Pure rendering: ``rendre(state, width, height) -> lines``. No terminal, no color.

Meaning never rests on color: every status is a word. Color is a later, separate layer
driven by a theme file. Width is counted in characters (wide glyphs are not handled).
"""

from __future__ import annotations

import textwrap

from axiome.tui.state import Confirmation, Task, TuiState, Turn

MIN_WIDTH = 24
_MARK = {"todo": "○", "doing": "◐", "done": "●"}
_ROLE = {"axiome": "●", "tool": "●", "error": "✗"}


def rendre(state: TuiState, width: int, height: int) -> tuple[str, ...]:
    """Draw the whole screen: header, stream (sliding window), input zone, help line."""
    width = max(width, MIN_WIDTH)
    header = (_fit(_header(state), width), "")
    footer = (*_input_box(state, width), _fit(_help(state), width))
    body = _stream(state, width)
    room = max(height - len(header) - len(footer), 0)
    shown = body[-room:] if room else ()
    pad = ("",) * (room - len(shown))
    return (*header, *pad, *shown, *footer)[-height:] if height > 0 else ()


def _fit(text: str, width: int) -> str:
    return text if len(text) <= width else text[: width - 1] + "…"


def _wrap(text: str, width: int, first: str, rest: str) -> list[str]:
    lines = text.splitlines() or [""]
    out: list[str] = []
    for index, line in enumerate(lines):
        out.extend(
            textwrap.wrap(
                line,
                max(width, 1),
                initial_indent=first if index == 0 else rest,
                subsequent_indent=rest,
                replace_whitespace=False,
                drop_whitespace=False,
                break_long_words=True,
            )
            or [first if index == 0 else rest]
        )
    return out


def _header(state: TuiState) -> str:
    parts = ["axiome", f"projet {state.project}"]
    if state.branch:
        parts.append(state.branch)
    parts.append(f"mode : {state.mode}")
    return " · ".join(parts)


def _help(state: TuiState) -> str:
    network = "hors ligne" if state.offline else "en ligne"
    keys = "? raccourcis · / commandes · @ fichier · ! shell"
    return f"{keys} · {state.mode} · {network} · {state.interpreter}"


def _stream(state: TuiState, width: int) -> list[str]:
    lines: list[str] = []
    for turn in state.turns:
        lines.extend(_turn(turn, width))
        lines.append("")
    if state.tasks:
        lines.extend(_tasks(state.tasks, width))
        lines.append("")
    if state.confirmation is not None:
        lines.extend(_confirmation(state.confirmation, width))
    while lines and lines[-1] == "":
        lines.pop()
    return lines


def _turn(turn: Turn, width: int) -> list[str]:
    if turn.role == "user":
        return _wrap(turn.text, width, "> ", "  ")
    mark = _ROLE.get(turn.role, "●")
    body = _wrap(turn.text, width, f"{mark} ", "  ")
    if turn.status:
        label = turn.status
        if len(body[0]) + 1 + len(label) <= width:
            body[0] = body[0].ljust(width - len(label)) + label
        else:
            body.insert(1, f"  [{label}]")
    for line in turn.detail:
        body.extend(_wrap(line, width, "  ⎿ ", "    "))
    return body


def _tasks(tasks: tuple[Task, ...], width: int) -> list[str]:
    return [_fit(f"  {_MARK.get(task.state, '○')} {task.label}", width) for task in tasks]


def _confirmation(ask: Confirmation, width: int) -> list[str]:
    lines = _wrap(ask.question, width, "● ", "  ")
    inner = max(width - 6, 8)
    title = _fit(f" {ask.title} ", inner)
    lines.append("  ┌" + title + "─" * (inner - len(title)) + "┐")
    for row in ask.diff:
        lines.append("  │" + _fit(row, inner).ljust(inner) + "│")
    lines.append("  └" + "─" * inner + "┘")
    if ask.status:
        lines.append(f"  [{ask.status}]")
    lines.extend(
        _wrap("    ".join(f"{i}. {c}" for i, c in enumerate(ask.choices, 1)), width, "  ", "  ")
    )
    return lines


def _input_box(state: TuiState, width: int) -> tuple[str, ...]:
    inner = width - 2
    rows = _wrap(state.entry + "▏", inner - 2, "> ", "  ")[-3:]
    box = ["╭" + "─" * inner + "╮"]
    box += ["│" + _fit(row, inner).ljust(inner) + "│" for row in rows]
    box.append("╰" + "─" * inner + "╯")
    box += [_fit("  " + item, width) for item in state.menu]
    return tuple(box)
