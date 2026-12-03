"""Slash commands and @ mentions: pure parsing and deterministic completion."""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass

# name -> English alias; the French name is canonical.
COMMANDS: dict[str, str] = {
    "agents": "agents",
    "aide": "help",
    "annuler": "undo",
    "compacter": "compact",
    "connect": "connect",
    "contexte": "context",
    "déconnecter": "disconnect",
    "diff": "diff",
    "effacer": "clear",
    "interprète": "interpreter",
    "journal": "journal",
    "mode": "mode",
    "model": "model",
    "plan": "plan",
    "quitter": "quit",
    "thème": "theme",
}
_ALIASES = {alias: name for name, alias in COMMANDS.items()} | {"modèle": "model"}
_MENTION = re.compile(r"(?<!\S)@([^\s@]+)")


@dataclass(frozen=True, slots=True)
class Command:
    """A parsed line. ``kind``: command, shell, note, text or empty."""

    kind: str
    name: str = ""
    argument: str = ""
    mentions: tuple[str, ...] = ()


def parse_command(line: str) -> Command:
    """Classify one input line: /command, !shell, #note or plain text with @mentions."""
    stripped = line.strip()
    if not stripped:
        return Command("empty")
    if stripped.startswith("/"):
        word, _, rest = stripped[1:].partition(" ")
        name = word.casefold()
        if name in COMMANDS:
            return Command("command", name, rest.strip(), _mentions(rest))
        if name in _ALIASES:
            return Command("command", _ALIASES[name], rest.strip(), _mentions(rest))
        return Command("text", argument=stripped)  # unknown: shown as is, never guessed
    if stripped.startswith("!"):
        return Command("shell", argument=stripped[1:].strip())
    if stripped.startswith("#"):
        return Command("note", argument=stripped[1:].strip())
    return Command("text", argument=stripped, mentions=_mentions(stripped))


def _mentions(text: str) -> tuple[str, ...]:
    return tuple(_MENTION.findall(text))


def complete_commands(prefix: str) -> tuple[str, ...]:
    """Commands (with canonical names) that start with ``prefix``, sorted."""
    start = prefix.removeprefix("/").casefold()
    found = {name for name in COMMANDS if name.startswith(start)}
    found |= {_ALIASES[alias] for alias in _ALIASES if alias.startswith(start)}
    return tuple(f"/{name}" for name in sorted(found))


def complete_paths(prefix: str, paths: Collection[str], limit: int = 8) -> tuple[str, ...]:
    """Paths starting with ``prefix`` (POSIX form), sorted; absolute or ``..`` refused."""
    start = prefix.removeprefix("@")
    if start.startswith(("/", "\\")) or ".." in start.replace("\\", "/").split("/"):
        return ()
    return tuple(sorted(p for p in paths if p.startswith(start)))[:limit]
