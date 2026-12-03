"""Reading a request for code: which task, in which language, function or program.

Pure text analysis on the folded message; the words naming each task live in the
library. Only Python is written: any other language is reported, not guessed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from axiome.code.library import select

PYTHON = "Python"
SHORT_NAME = 2  # a language name this short is only read after "in" / "en" ("go", "c")
_TOKEN = re.compile(r"[a-z0-9+#]+")
_PROGRAM = frozenset({"programme", "program", "script", "application", "appli", "classe", "class"})


@dataclass(frozen=True, slots=True)
class CodeRequest:
    language: str = PYTHON  # display name of the language asked for
    candidates: tuple[str, ...] = ()  # library ids named by the request, best score only
    program: bool = False  # asked for a whole program or class, not a function


def tokens(folded: str) -> list[str]:
    return _TOKEN.findall(folded)


def language_of(folded: str, languages: Mapping[str, str], marker: re.Pattern[str]) -> str:
    for found in marker.finditer(folded):
        if found["l"] in languages:
            return languages[found["l"]]
    for token in tokens(folded):
        if len(token) > SHORT_NAME and token in languages:
            return languages[token]
    return PYTHON


def parse(folded: str, languages: Mapping[str, str], marker: re.Pattern[str]) -> CodeRequest:
    words = tokens(folded)
    return CodeRequest(
        language_of(folded, languages, marker),
        tuple(entry.id for entry in select(words)),
        bool(_PROGRAM.intersection(words)),
    )
