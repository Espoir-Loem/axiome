"""Rendering snapshots and command parsing: no terminal needed."""

from __future__ import annotations

import pytest

from axiome.tui import (
    Confirmation,
    Task,
    TuiState,
    Turn,
    complete_commands,
    complete_paths,
    parse_command,
    rendre,
)

DIFF = ("+ def sum_list(items):", "+     return sum(items)")
BUSY = TuiState(
    branch="develop",
    turns=(
        Turn("user", "la somme d'une liste de nombres"),
        Turn("axiome", "Je propose `sum_list`.", "VÉRIFIÉ", ("pytest : 3 tests passés",)),
    ),
    tasks=(Task("lire le dépôt", "done"), Task("écrire total.py", "doing"), Task("tests", "todo")),
    confirmation=Confirmation("Écrire total.py ?", "total.py", DIFF, ("Oui", "Non"), "VÉRIFIÉ"),
    entry="ok",
)


def test_verified_diff_snapshot() -> None:
    assert rendre(BUSY, 64, 24) == (
        "axiome · projet axiome · develop · mode : lecture seule",
        "",
        "",
        "",
        "> la somme d'une liste de nombres",
        "",
        "● Je propose `sum_list`.                                 VÉRIFIÉ",
        "  ⎿ pytest : 3 tests passés",
        "",
        "  ● lire le dépôt",
        "  ◐ écrire total.py",
        "  ○ tests",
        "",
        "● Écrire total.py ?",
        "  ┌ total.py ────────────────────────────────────────────────┐",
        "  │+ def sum_list(items):                                    │",
        "  │+     return sum(items)                                   │",
        "  └──────────────────────────────────────────────────────────┘",
        "  [VÉRIFIÉ]",
        "  1. Oui    2. Non",
        "╭──────────────────────────────────────────────────────────────╮",
        "│> ok▏                                                         │",
        "╰──────────────────────────────────────────────────────────────╯",
        "? raccourcis · / commandes · @ fichier · ! shell · lecture seul…",
    )


def test_empty_session_snapshot() -> None:
    lines = rendre(TuiState(), 40, 8)
    assert lines[0] == "axiome · projet axiome · mode : lecture seule"[:39] + "…"
    assert lines[-2].startswith("╰")
    assert len(lines) == 8


@pytest.mark.parametrize("width", [1, 10, 24, 40, 80, 200])
@pytest.mark.parametrize("height", [0, 1, 5, 24])
def test_shape_is_respected_and_deterministic(width: int, height: int) -> None:
    first = rendre(BUSY, width, height)
    assert first == rendre(BUSY, width, height)
    assert len(first) <= height
    assert all(len(line) <= max(width, 24) for line in first)
    assert not any("\x1b" in line for line in first)  # no color in the pure layer


def test_long_history_keeps_the_latest_and_the_input() -> None:
    turns = tuple(Turn("user", f"question {n}") for n in range(1000))
    lines = rendre(TuiState(turns=turns, entry="x"), 60, 12)
    assert len(lines) == 12
    assert "> question 999" in lines
    assert "> question 0" not in lines
    assert any(line.startswith("│> x") for line in lines)


def test_long_text_wraps_and_status_falls_to_its_own_line_when_narrow() -> None:
    state = TuiState(turns=(Turn("axiome", "x" * 60, "NON VÉRIFIÉ"),))
    lines = rendre(state, 30, 30)
    assert "  [NON VÉRIFIÉ]" in lines
    assert all(len(line) <= 30 for line in lines)


def test_error_and_menu_are_shown() -> None:
    state = TuiState(
        turns=(Turn("error", "je ne comprends pas cette phrase"),),
        entry="/m",
        menu=("/mode", "/model"),
    )
    lines = rendre(state, 60, 20)
    assert "✗ je ne comprends pas cette phrase" in lines
    assert "  /mode" in lines and "  /model" in lines


def test_online_and_interpreter_in_help_line() -> None:
    state = TuiState(offline=False, interpreter="claude:claude-haiku-5-5")
    assert "en ligne" in rendre(state, 200, 6)[-1]
    assert "claude:claude-haiku-5-5" in rendre(state, 200, 6)[-1]


def test_commands() -> None:
    assert parse_command("/connect").name == "connect"
    assert parse_command("/MODÈLE gpt").name == "model"
    assert parse_command("/help").name == "aide"
    assert parse_command("/inconnu").kind == "text"
    assert parse_command("   ").kind == "empty"
    shell = parse_command("! ls -la")
    assert (shell.kind, shell.argument) == ("shell", "ls -la")
    assert parse_command("# toujours pytest").kind == "note"
    text = parse_command("explique @src/a.py et @b.py")
    assert text.mentions == ("src/a.py", "b.py")
    assert parse_command("mail@example.com").mentions == ()


def test_completion_is_sorted_and_bounded() -> None:
    assert complete_commands("/mo") == ("/mode", "/model")
    assert complete_commands("/") == tuple(sorted(complete_commands("/")))
    paths = [f"src/f{n}.py" for n in range(20)] + ["README.md"]
    assert complete_paths("@src/", paths) == tuple(sorted(paths[:20]))[:8]
    assert complete_paths("@R", paths) == ("README.md",)


@pytest.mark.parametrize("bad", ["@/etc/passwd", "@../secret", "@src/../../x", "@\\x"])
def test_paths_outside_the_repository_are_never_offered(bad: str) -> None:
    assert complete_paths(bad, ["/etc/passwd", "../secret", "src/../../x", "\\x"]) == ()
