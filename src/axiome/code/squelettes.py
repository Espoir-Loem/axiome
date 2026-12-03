"""Immutable skeleton catalogue (RFC-0003, M7.9.1).

A skeleton is a declared piece of data: a trigger over the test diagnostics, a
reason, and an insertion function that works on a *copy* of a module's text.
Insertion is textual (the block is appended to the original text, keeping its
line separator), not AST-based: ``ast.unparse`` would drop comments. The engine
only sees diagnostics, never the expected patch, and never derives a value from
a test assertion. A skeleton that does not match produces no candidate; a match
yields at most ``MAX_K``. Candidates are only proposals: the sandbox tests decide
(RFC-0002).

Scope of this first step: only the local-definition skeletons. The edit-distance
skeleton, the match-bonus skeleton and the ``X(...)`` call trigger of RFC-0003
are deferred to the following PRs.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable
from dataclasses import dataclass

MAX_K = 2
# pytest format: ImportError: cannot import name 'X' from 'module' (path)
_IMPORT_TRIGGER = (
    r"cannot import name '(?P<name>[A-Za-z_][A-Za-z0-9_]*)' from '(?P<module>[A-Za-z0-9_.]+)'"
)
_SEPARATOR = re.compile(r"\r\n|\n|\r")


@dataclass(frozen=True, slots=True)
class Squelette:
    """A declared skeleton: stable id, diagnostic trigger, reason, insertion."""

    id: str
    declencheur: str  # regex over diagnostics, with named groups ``name`` and ``module``
    raison: str
    insere: Callable[[str, str], str]  # (module text, name) -> new module text


@dataclass(frozen=True, slots=True)
class Candidat:
    """One proposed module text, produced by one skeleton for one name."""

    squelette: str
    name: str
    text: str


def _append(source: str, body: tuple[str, ...]) -> str:
    """Append a block after the original text, keeping its line separator."""
    match = _SEPARATOR.search(source)
    sep = match.group(0) if match else "\n"
    base = source.rstrip("\r\n")
    block = sep.join(body) + sep
    return base + sep * 3 + block if base else block


def _definition(returns: str) -> Callable[[str, str], str]:
    def insere(source: str, name: str) -> str:
        return _append(source, (f"def {name}(*args, **kwargs):", f"    return {returns}"))

    return insere


CATALOGUE: tuple[Squelette, ...] = tuple(
    sorted(
        (
            Squelette(
                id="definition_locale_identite",
                declencheur=_IMPORT_TRIGGER,
                raison="A missing name can be a pass-through helper returning its argument.",
                insere=_definition("args[0] if args else None"),
            ),
            Squelette(
                id="definition_locale_longueur",
                declencheur=_IMPORT_TRIGGER,
                raison="A missing name can be a size helper returning the argument length.",
                insere=_definition("len(args[0]) if args else 0"),
            ),
        ),
        key=lambda s: s.id,
    )
)


def _defined_names(tree: ast.Module) -> frozenset[str]:
    """Every name bound anywhere in the module (conservative: nested ones count)."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Import):
            names.update((a.asname or a.name.split(".")[0]) for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.update((a.asname or a.name) for a in node.names)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
    return frozenset(names)


def propose(
    source: str,
    diagnostics: str,
    *,
    module: str | None = None,
    k: int = MAX_K,
) -> tuple[Candidat, ...]:
    """Return at most ``min(k, MAX_K)`` candidates for ``source``.

    ``source`` is never modified. When ``module`` is given, only diagnostics that
    name that module are used; otherwise any module is accepted. An unparsable
    source, an already bound name or a trigger that does not match give no
    candidate. Order: names sorted and deduplicated, then skeleton id.
    """
    limit = max(0, min(k, MAX_K))
    if limit == 0:
        return ()
    try:
        defined = _defined_names(ast.parse(source))
    except SyntaxError:
        return ()
    out: list[Candidat] = []
    for name in _wanted_names(diagnostics, module):
        if name in defined:
            continue
        for sq in CATALOGUE:
            if not _matches(sq, diagnostics, name, module):
                continue
            text = sq.insere(source, name)
            try:
                ast.parse(text)
            except SyntaxError:
                continue
            out.append(Candidat(sq.id, name, text))
            if len(out) == limit:
                return tuple(out)
    return tuple(out)


def _hits(sq: Squelette, diagnostics: str, module: str | None) -> set[str]:
    return {
        m.group("name")
        for m in re.finditer(sq.declencheur, diagnostics)
        if module is None or m.group("module") == module
    }


def _wanted_names(diagnostics: str, module: str | None) -> tuple[str, ...]:
    found: set[str] = set()
    for sq in CATALOGUE:
        found |= _hits(sq, diagnostics, module)
    return tuple(sorted(found))


def _matches(sq: Squelette, diagnostics: str, name: str, module: str | None) -> bool:
    return name in _hits(sq, diagnostics, module)
