"""Compiled ``rephrase`` section of a language pack (the data behind the rephraser)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Rephrasing:
    """Compiled ``rephrase`` section of a language pack."""

    respellings: Mapping[str, str]  # chat spellings -> the word ("kel" -> "quelle")
    cues: frozenset[str]  # words a typo is corrected to ("complexite")
    wrappers: tuple[re.Pattern[str], ...]  # politeness removed from the start or end
    asking: tuple[re.Pattern[str], ...]  # "dis-moi si": removed, and the rest is a question
    tags: tuple[re.Pattern[str], ...]  # ", non ?": replaced by a plain question mark
    question_signal: re.Pattern[str]  # words showing a question even without a "?"
    rewrites: tuple[tuple[re.Pattern[str], str], ...]  # "le double de 21" -> "21 * 2"

    @staticmethod
    def build(data: Mapping[str, object]) -> Rephrasing:
        def patterns(key: str) -> tuple[re.Pattern[str], ...]:
            return tuple(re.compile(p) for p in data.get(key, ()))  # type: ignore[attr-defined]

        raw_rewrites: Iterable[tuple[str, str]] = data.get("rewrites", ())  # type: ignore[assignment]
        return Rephrasing(
            respellings=dict(data.get("respellings", {})),  # type: ignore[call-overload]
            cues=frozenset(data.get("cues", ())),  # type: ignore[call-overload]
            wrappers=patterns("wrappers"),
            asking=patterns("asking"),
            tags=patterns("tags"),
            question_signal=re.compile(str(data.get("question_signal", "(?!)"))),
            rewrites=tuple((re.compile(p), r) for p, r in raw_rewrites),
        )
