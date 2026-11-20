"""Rephrasing: bring a message close to the shapes the intent patterns know.

People do not ask in one fixed form: they add politeness ("peux-tu me dire…"),
tags ("…, non ?"), typos on the words that carry the question ("kel", "complexite"
misspelled) and sometimes forget the question mark. This step is deterministic and
purely data driven (``rephrase`` in ``intents.json``); it never guesses a subject.
It works on the folded text and its original in lockstep, so spans stay aligned.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from axiome.language.lexicon import LONG_WORD, edit_distance
from axiome.language.rephrasing import Rephrasing
from axiome.perception.normalize import words

MIN_CUE_LENGTH = 5  # shorter words are too ambiguous to correct
_TOKEN = re.compile(r"[a-z0-9]+(?:['-][a-z0-9]+)*")
_REPEATED_MARKS = re.compile(r"[?!]*\?[?!]*$")
_ENDS_WITH_MARK = re.compile(r"[?!.]$")


def _sub(orig: str, folded: str, pattern: re.Pattern[str], new: str) -> tuple[str, str, bool]:
    """Replace the first match of ``pattern`` (found on ``folded``) in both strings."""
    m = pattern.search(folded)
    if m is None:
        return orig, folded, False
    start, end = m.span()
    return orig[:start] + new + orig[end:], folded[:start] + new + folded[end:], True


class Rephraser:
    def __init__(self, rules: Rephrasing, known: Iterable[str]) -> None:
        self.rules = rules
        # Words that must never be "corrected": the lexicon and the cues themselves.
        self.known = frozenset(known) | rules.cues | frozenset(rules.respellings.values())

    def apply(self, orig: str, folded: str, *, fuzzy: bool = False) -> tuple[str, str]:
        """Rephrase a message. ``fuzzy`` also corrects typos on cue words.

        Typo correction can turn a real word into a cue ("combine" into "combien"),
        so callers use it only as a second reading, when the first one understood
        nothing. Chat respellings ("kel") are unambiguous and always applied.
        """
        rules = self.rules
        orig, folded = self._words(orig, folded, fuzzy)
        for pattern in rules.wrappers:
            orig, folded, _ = _sub(orig, folded, pattern, "")
        asked = False
        for pattern in rules.asking:
            orig, folded, hit = _sub(orig, folded, pattern, "")
            asked = asked or hit
        for pattern in rules.tags:
            orig, folded, _ = _sub(orig, folded, pattern, "?")
        orig, folded, _ = _sub(orig, folded, _REPEATED_MARKS, "?")
        orig, folded = orig.strip(" ,"), folded.strip(" ,")
        if (
            folded
            and not _ENDS_WITH_MARK.search(folded)
            and (asked or rules.question_signal.search(folded))
        ):
            orig, folded = orig + "?", folded + "?"
        return orig, folded

    def rewrite(self, folded: str) -> str:
        """Spoken arithmetic ("le double de 21") turned into an expression."""
        for pattern, replacement in self.rules.rewrites:
            folded, count = pattern.subn(replacement, folded, count=1)
            if count:
                break
        return folded

    def _words(self, orig: str, folded: str, fuzzy: bool = False) -> tuple[str, str]:
        """Respell chat words, and fix one typo on a cue word, keeping both strings aligned."""
        out_orig, out_folded, last = [], [], 0
        for m in _TOKEN.finditer(folded):
            token = m.group()
            fixed = self._fix(token, fuzzy)
            if fixed is None or fixed == token:
                continue
            out_orig += [orig[last : m.start()], fixed]
            out_folded += [folded[last : m.start()], fixed]
            last = m.end()
        if not out_orig:
            return orig, folded
        return "".join(out_orig) + orig[last:], "".join(out_folded) + folded[last:]

    def _fix(self, token: str, fuzzy: bool) -> str | None:
        respelled = self.rules.respellings.get(token)
        if respelled is not None:
            return respelled
        if not fuzzy or len(token) < MIN_CUE_LENGTH or token in self.known:
            return None
        limit = 1 if len(token) < LONG_WORD else 2
        scored = sorted(
            (edit_distance(token, cue, limit), cue)
            for cue in self.rules.cues
            if abs(len(cue) - len(token)) <= limit
        )
        near = [pair for pair in scored if pair[0] <= limit]
        if not near or (len(near) > 1 and near[1][0] == near[0][0]):
            return None  # nothing close, or a tie: never guess
        return near[0][1]


def known_words(forms: Iterable[str]) -> frozenset[str]:
    """Every word of the given phrases (lexicon forms, stopwords...)."""
    return frozenset(w for form in forms for w in words(form))
