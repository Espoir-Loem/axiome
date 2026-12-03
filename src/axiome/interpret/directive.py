"""The structured directive an interpreter returns, validated against a closed schema."""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from axiome.core.errors import InterpreterError

MAX_TEXT = 4096
MAX_PARAMS = 8
MAX_VALUE = 200
_KEYS = frozenset({"intent", "params", "language", "confidence"})
_LANGUAGE = re.compile(r"^[a-z]{2,3}$")
Scalar = str | int | bool


@dataclass(frozen=True, slots=True)
class Directive:
    """What the user wants, in Axiome's own vocabulary. Never free text to execute."""

    intent: str
    params: Mapping[str, Scalar]
    language: str
    confidence: float


def parse_directive(text: str, intents: Collection[str]) -> Directive:
    """Read the first JSON object of ``text`` and validate it; raise on anything else.

    An unknown intent, an extra key, a nested value or an oversized field is refused:
    the schema is closed so that a model's answer cannot smuggle in anything.
    """
    if len(text) > MAX_TEXT:
        raise InterpreterError("interpret.bad_directive", reason="too long")
    start = text.find("{")
    if start < 0:
        raise InterpreterError("interpret.bad_directive", reason="no object")
    try:
        data, _end = json.JSONDecoder().raw_decode(text[start:])
    except ValueError as exc:
        raise InterpreterError("interpret.bad_directive", reason="not json") from exc
    if not isinstance(data, dict) or set(data) != _KEYS:
        raise InterpreterError("interpret.bad_directive", reason="keys")
    intent = data["intent"]
    if not isinstance(intent, str) or intent not in intents:
        raise InterpreterError("interpret.bad_directive", reason="intent")
    language = data["language"]
    if not isinstance(language, str) or not _LANGUAGE.match(language):
        raise InterpreterError("interpret.bad_directive", reason="language")
    confidence = data["confidence"]
    if isinstance(confidence, bool) or not isinstance(confidence, int | float):
        raise InterpreterError("interpret.bad_directive", reason="confidence")
    if not 0.0 <= confidence <= 1.0:
        raise InterpreterError("interpret.bad_directive", reason="confidence")
    return Directive(intent, _params(data["params"]), language, float(confidence))


def _params(raw: object) -> dict[str, Scalar]:
    if not isinstance(raw, dict) or len(raw) > MAX_PARAMS:
        raise InterpreterError("interpret.bad_directive", reason="params")
    params: dict[str, Scalar] = {}
    for key, value in raw.items():
        scalar = isinstance(value, str | int | bool) and not isinstance(value, float)
        too_long = isinstance(value, str) and len(value) > MAX_VALUE
        if not isinstance(key, str) or not key.isidentifier() or not scalar or too_long:
            raise InterpreterError("interpret.bad_directive", reason="params")
        params[key] = value
    return params
