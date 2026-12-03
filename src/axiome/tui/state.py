"""Immutable session state drawn by the renderer."""

from __future__ import annotations

from dataclasses import dataclass

STATUSES = ("PROUVÉ", "VÉRIFIÉ", "PLAUSIBLE", "NON VÉRIFIÉ")
MODES = ("lecture seule", "confirmation", "plan seul")


@dataclass(frozen=True, slots=True)
class Turn:
    """One block of the stream. ``role``: user, axiome, tool or error."""

    role: str
    text: str
    status: str | None = None  # one of STATUSES, written as a label, never color alone
    detail: tuple[str, ...] = ()  # result lines shown indented under the block


@dataclass(frozen=True, slots=True)
class Task:
    label: str
    state: str  # todo, doing or done


@dataclass(frozen=True, slots=True)
class Confirmation:
    """An action with effect waiting for a numbered answer, with its diff."""

    question: str
    title: str
    diff: tuple[str, ...]
    choices: tuple[str, ...]
    status: str | None = None


@dataclass(frozen=True, slots=True)
class TuiState:
    project: str = "axiome"
    branch: str = ""
    mode: str = MODES[0]
    interpreter: str = "règles locales"
    offline: bool = True
    turns: tuple[Turn, ...] = ()
    tasks: tuple[Task, ...] = ()
    confirmation: Confirmation | None = None
    entry: str = ""
    menu: tuple[str, ...] = ()  # completions offered under the input zone
