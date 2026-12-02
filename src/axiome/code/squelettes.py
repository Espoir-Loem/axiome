"""Immutable skeleton catalogue (RFC-0003, M7.9.1).

A skeleton is a declared piece of data: a trigger over the test diagnostics, a
reason, and an insertion function that works on a *copy* of a module's text,
line by line (no ``ast.unparse``). The engine only sees diagnostics, never the
expected patch, and never derives a value from a test assertion. A skeleton
that does not match produces no candidate; a match yields at most ``MAX_K``.
Candidates are only proposals: the sandbox tests decide (RFC-0002).
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable
from dataclasses import dataclass

MAX_K = 2
_IMPORT_TRIGGER = r"cannot import name '(?P<name>[A-Za-z_][A-Za-z0-9_]*)'"


@dataclass(frozen=True, slots=True)
class Squelette:
    """A declared skeleton: stable id, diagnostic trigger, reason, insertion."""

    id: str
    declencheur: str  # regex over diagnostics, with a named group ``name``
    raison: str
    insere: Callable[[tuple[str, ...], str], tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class Candidat:
    """One proposed module text, produced by one skeleton for one name."""

    squelette: str
    name: str
    text: str


def _append(lines: tuple[str, ...], body: tuple[str, ...]) -> tuple[str, ...]:
    """Append a block at the end of the module, after a two-line gap."""
    kept = list(lines)
    while kept and not kept[-1].strip():
        kept.pop()
    gap = ["", ""] if kept else []
    return (*kept, *gap, *body)


def _definition(returns: str) -> Callable[[tuple[str, ...], str], tuple[str, ...]]:
    def insere(lines: tuple[str, ...], name: str) -> tuple[str, ...]:
        return _append(lines, (f"def {name}(value=None):", f"    return {returns}"))

    return insere


_CATALOGUE: tuple[Squelette, ...] = (
    Squelette(
        id="definition_locale_identite",
        declencheur=_IMPORT_TRIGGER,
        raison="A missing name can be a pass-through helper returning its argument.",
        insere=_definition("value"),
    ),
    Squelette(
        id="definition_locale_longueur",
        declencheur=_IMPORT_TRIGGER,
        raison="A missing name can be a size helper returning the argument length.",
        insere=_definition("len(value)"),
    ),
    Squelette(
        id="definition_locale_nulle",
        declencheur=_IMPORT_TRIGGER,
        raison="A missing name can be a neutral default helper returning None.",
        insere=_definition("None"),
    ),
)

CATALOGUE: tuple[Squelette, ...] = tuple(sorted(_CATALOGUE, key=lambda s: s.id))


def _defined_names(tree: ast.Module) -> frozenset[str]:
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return frozenset(names)


def propose(source: str, diagnostics: str, *, k: int = MAX_K) -> tuple[Candidat, ...]:
    """Return at most ``min(k, MAX_K)`` candidates for ``source``.

    ``source`` is never modified (strings are immutable and the work is done on
    a line tuple). An unparsable source, an already defined name or a trigger
    that does not match give no candidate. Order: skeleton id, then name.
    """
    limit = max(0, min(k, MAX_K))
    if limit == 0:
        return ()
    try:
        defined = _defined_names(ast.parse(source))
    except SyntaxError:
        return ()
    lines = tuple(source.splitlines())
    out: list[Candidat] = []
    for sq in CATALOGUE:
        names = sorted({m.group("name") for m in re.finditer(sq.declencheur, diagnostics)})
        for name in names:
            if name in defined:
                continue
            text = "\n".join(sq.insere(lines, name)) + "\n"
            try:
                ast.parse(text)
            except SyntaxError:
                continue
            out.append(Candidat(sq.id, name, text))
            if len(out) == limit:
                return tuple(out)
    return tuple(out)
