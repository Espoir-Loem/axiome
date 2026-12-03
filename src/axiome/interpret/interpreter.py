"""The interpreter protocol, a cache by fingerprint and a journal that never stores text."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unicodedata
from collections.abc import Collection
from pathlib import Path
from typing import Protocol

from axiome.core.errors import InterpreterError
from axiome.interpret.directive import Directive, parse_directive


class Interpreter(Protocol):
    """Anything that turns a sentence into a directive.

    ``name`` identifies the provider and its configuration version: it is part of the
    cache key, so a changed interpreter never reads another one's answers.
    """

    name: str

    def interpret(self, text: str) -> Directive: ...


def fingerprint(name: str, text: str) -> str:
    """Stable key of a (provider, sentence) pair: NFC, case-folded, spaces collapsed."""
    normal = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    return hashlib.sha256(f"{name}\0{normal}".encode()).hexdigest()


class CachedInterpreter:
    """Same sentence, same directive: answers are kept on disk, keyed by fingerprint.

    The cache is never a source of truth: an entry is re-validated against the closed
    schema on every read, and a corrupt or forged one is ignored and recomputed.
    """

    def __init__(self, inner: Interpreter, directory: Path, intents: Collection[str]) -> None:
        self.inner = inner
        self.name = inner.name
        self.directory = directory
        self.intents = frozenset(intents)

    def interpret(self, text: str) -> Directive:
        key = fingerprint(self.name, text)
        cached = self._load(key)
        if cached is not None:
            return cached
        directive = self.inner.interpret(text)
        self._store(key, directive)
        return directive

    def _load(self, key: str) -> Directive | None:
        try:
            envelope = json.loads((self.directory / f"{key}.json").read_text(encoding="utf-8"))
            if envelope.get("key") != key:
                return None
            return parse_directive(json.dumps(envelope["directive"]), self.intents)
        except (OSError, ValueError, KeyError, AttributeError, InterpreterError):
            return None

    def _store(self, key: str, directive: Directive) -> None:
        payload = {
            "intent": directive.intent,
            "params": dict(directive.params),
            "language": directive.language,
            "confidence": directive.confidence,
        }
        try:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(dir=self.directory, suffix=".tmp")
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump({"key": key, "directive": payload}, stream, sort_keys=True)
            os.replace(temporary, self.directory / f"{key}.json")
        except OSError:
            return  # a cache that cannot be written is only slower


def record(journal: Path, provider: str, text: str, outcome: str) -> None:
    """Append one line saying that a sentence was sent: who, a short fingerprint, its size.

    The sentence itself is never written, only what is needed to audit what left.
    """
    line = {
        "provider": provider,
        "fingerprint": fingerprint(provider, text)[:16],
        "size": len(text),
        "outcome": outcome,
    }
    try:
        journal.parent.mkdir(parents=True, exist_ok=True)
        with journal.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(line, sort_keys=True) + "\n")
    except OSError:
        return


def interpret_or_none(
    interpreter: Interpreter, text: str, journal: Path | None = None
) -> Directive | None:
    """Ask the interpreter; on any refusal return ``None`` so the caller falls back to rules.

    Only an :class:`InterpreterError` is absorbed: a bug in an interpreter still surfaces.
    """
    try:
        directive = interpreter.interpret(text)
    except InterpreterError:
        if journal is not None:
            record(journal, interpreter.name, text, "refused")
        return None
    if journal is not None:
        record(journal, interpreter.name, text, "ok")
    return directive
