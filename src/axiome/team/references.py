"""References: what "the first", "that one", "which one", "before that" point at (RFC-0007).

Pure text-to-intent resolution against the dialogue state. Patterns are data
(``data/lang/<code>/references.json``), so a language is added without code. Nothing
here answers: a :class:`Reference` says what the user meant, and the dialogue layer
(``dialogue/followups.py``) acts on it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from importlib import resources

from axiome.dialogue.state import DialogueState, Pending
from axiome.language.lexicon import Lexicon
from axiome.perception.normalize import fold, squash, words

PACKAGE = "axiome.data.lang"
SHORT_REQUEST = 6  # a refinement is a short message; longer ones are real questions

# What a reference asks for.
REWRITE = "rewrite"  # the message again, with its referent spelled out
SHORT_ON, SHORT_OFF, LANGUAGE = "short_on", "short_off", "language"
SUMMARY, BEFORE, AGAIN, WHICH = "summary", "before", "again", "which"
SHORTER, EXPLAIN, SORT = "shorter", "explain", "sort"
CLARIFY = "clarify"  # a pronoun with two possible referents
ANSWER = "answer"  # the user answered a question Axiome asked


@dataclass(frozen=True, slots=True)
class Reference:
    kind: str
    text: str = ""  # REWRITE: the message to analyze instead
    concepts: tuple[str, ...] = ()  # the referent(s) it resolved to
    arg: str = ""  # language code, sort direction, comparison criterion


@dataclass(frozen=True, slots=True)
class Patterns:
    ordinals: Mapping[str, int]
    referent: re.Pattern[str]
    bare_ordinal: re.Pattern[str]
    demonstrative: re.Pattern[str]
    other: re.Pattern[str]
    before: re.Pattern[str]
    again: re.Pattern[str]
    which: re.Pattern[str]
    summary: re.Pattern[str]
    shorter: re.Pattern[str]
    explain: re.Pattern[str]
    sorts: tuple[tuple[str, re.Pattern[str]], ...]  # (direction, pattern), first match wins
    short_on: re.Pattern[str]
    short_off: re.Pattern[str]
    lang: re.Pattern[str]
    compare: re.Pattern[str]
    compare_rewrite: str
    own_name: re.Pattern[str]
    own_name_rewrite: str
    define: str
    lead_follow: re.Pattern[str]
    more: str
    pronoun: re.Pattern[str]
    lead_in: re.Pattern[str]
    fast: tuple[str, ...]
    slow: tuple[str, ...]
    articles: tuple[str, ...]
    copulas: tuple[str, ...]


@cache
def patterns(code: str) -> Patterns:
    path = resources.files(PACKAGE).joinpath(code).joinpath("references.json")
    raw = json.loads(path.read_text("utf-8"))

    def rx(key: str) -> re.Pattern[str]:
        return re.compile(raw[key])

    return Patterns(
        ordinals=raw["ordinals"],
        referent=rx("referent"),
        bare_ordinal=rx("bare_ordinal"),
        demonstrative=rx("demonstrative"),
        other=rx("other"),
        before=rx("before"),
        again=rx("again"),
        which=rx("which"),
        summary=rx("summary"),
        shorter=rx("shorter"),
        explain=rx("explain"),
        sorts=(("desc", rx("sort_desc")), ("reverse", rx("sort_reverse")), ("asc", rx("sort_asc"))),
        short_on=rx("short_on"),
        short_off=rx("short_off"),
        lang=rx("lang"),
        compare=rx("compare"),
        compare_rewrite=raw["compare_rewrite"],
        own_name=rx("own_name"),
        own_name_rewrite=raw["own_name_rewrite"],
        define=raw["define"],
        lead_follow=rx("lead_follow"),
        more=raw["more"],
        pronoun=rx("pronoun"),
        lead_in=rx("lead_in"),
        fast=tuple(raw["fast"]),
        slow=tuple(raw["slow"]),
        articles=tuple(raw["articles"]),
        copulas=tuple(raw["copulas"]),
    )


def pick(ordinal: int, items: list[str]) -> str | None:
    """The ``ordinal``-th item (1-based, negative from the end), or None when out of range."""
    at = ordinal - 1 if ordinal > 0 else ordinal
    return items[at] if -len(items) <= at < len(items) else None


def strip_leading(text: str, prefixes: tuple[str, ...]) -> str:
    """Drop leading articles / copulas ("est le plus rapide" -> "plus rapide")."""
    changed = True
    while changed:
        changed = False
        for prefix in prefixes:
            if text.startswith(prefix):
                text, changed = text[len(prefix) :], True
    return text.strip()


def criterion(rest: str, pat: Patterns) -> str:
    """The comparison asked for by "which one is ...": "fast", "slow" or the folded words."""
    text = strip_leading(squash(rest), (*pat.copulas, *pat.articles))
    text = strip_leading(text, (*pat.articles, *pat.copulas))
    if text in pat.fast:
        return "fast"
    if text in pat.slow:
        return "slow"
    return text


def _substitute(
    folded: str, state: DialogueState, pat: Patterns, lexicon: Lexicon
) -> Reference | None:
    """Spell out "the first", "that one", "the other one" with the subject they mean."""
    refs = state.referents()
    found: tuple[int, int, str | None] | None = None
    for hit in pat.referent.finditer(folded):
        if lexicon.lookup(hit["o"]):  # "la seconde" is also a word of its own
            continue
        found = (hit.start(), hit.end(), pick(pat.ordinals[hit["o"]], refs))
        break
    for rx, target in ((pat.demonstrative, state.focus), (pat.other, _other(state, refs))):
        spot = rx.search(folded)
        if spot and (found is None or spot.start() < found[0]):
            found = (spot.start(), spot.end(), target)
    if found is None:
        return None
    start, end, concept = found
    if concept is None:
        return None
    phrase = fold(format(lexicon.phrase(concept), "def"))
    rewritten = f"{folded[:start]}{phrase}{folded[end:]}"
    head = pat.lead_follow.pattern + re.escape(phrase)
    lead = re.match(head + r"\s*,\s*(?P<q>.+)$", rewritten)
    bare = head + r"\s*[?!.]*$"
    if state.last is not None and state.last.kind == "list" and re.match(bare, rewritten):
        rewritten = pat.define.format(x=phrase)  # a pick out of a list: what is it?
    return Reference(REWRITE, lead["q"] if lead else rewritten, (concept,))


def _other(state: DialogueState, refs: list[str]) -> str | None:
    rest = [c for c in refs if c != state.focus]
    return rest[0] if len(rest) == 1 and state.focus in refs else None


def answer(
    text: str, pending: Pending, state: DialogueState, pat: Patterns, lexicon: Lexicon
) -> Reference | None:
    """The user's reply to a question Axiome asked ("the second", "with heapsort")."""
    folded = squash(fold(text)).strip()
    options = list(pending.options)
    ordinal = pat.bare_ordinal.match(folded)
    if ordinal and ordinal["o"]:
        chosen = pick(pat.ordinals[ordinal["o"]], options)
        return Reference(ANSWER, concepts=(chosen,)) if chosen else None
    named = lexicon.scan(pat.lead_in.sub("", folded, count=1))
    named = [c for c in named if c not in (state.focus,) or pending.kind == "clarify"]
    if pending.kind == "clarify":
        named = [c for c in named if c in options]
    return Reference(ANSWER, concepts=(named[-1],)) if named else None


def _directive(
    folded: str, state: DialogueState, pat: Patterns, languages: Mapping[str, str]
) -> Reference | None:
    """Standing instructions: short answers, another language, and their lifting."""
    if pat.short_on.match(folded):
        return Reference(SHORT_ON)
    if state.short and pat.short_off.match(folded):
        return Reference(SHORT_OFF)
    spoken = pat.lang.match(folded)
    if spoken and spoken["l"] in languages:
        return Reference(LANGUAGE, arg=languages[spoken["l"]])
    return None


def _rewrite(folded: str, pat: Patterns) -> Reference | None:
    """Refinements of the last list and commands that restate a question."""
    if len(words(folded)) <= SHORT_REQUEST:
        for direction, rx in pat.sorts:
            if rx.search(folded):
                return Reference(SORT, arg=direction)
    if pat.own_name.match(folded):
        return Reference(REWRITE, pat.own_name_rewrite)
    compare = pat.compare.match(folded)
    if compare:
        return Reference(REWRITE, pat.compare_rewrite.format(x=compare["x"], y=compare["y"]))
    return None


def resolve(
    text: str,
    state: DialogueState,
    pat: Patterns,
    lexicon: Lexicon,
    languages: Mapping[str, str],
) -> Reference | None:
    """What a message refers to in the conversation, or None when it stands on its own."""
    folded = squash(fold(text)).strip()
    found = _directive(folded, state, pat, languages)
    if found is not None:
        return found
    for kind, rx in ((SUMMARY, pat.summary), (BEFORE, pat.before)):
        if rx.match(folded):
            return Reference(kind)
    again = pat.again.match(folded)
    if again:
        named = lexicon.scan(again["x"]) if again["x"] else []
        return Reference(AGAIN, concepts=tuple(named[-1:]))
    which = pat.which.match(folded)
    if which is not None:
        return Reference(WHICH, arg=criterion(which["r"] or "", pat))
    for kind, rx in ((SHORTER, pat.shorter), (EXPLAIN, pat.explain)):
        if rx.match(folded):
            return Reference(kind)
    found = _rewrite(folded, pat)
    if found is not None:
        return found
    replaced = _substitute(folded, state, pat, lexicon)
    if replaced is not None:
        return replaced
    pronoun = pat.pronoun.search(folded) if state.pair and state.focus is None else None
    if pronoun is not None and not lexicon.scan(folded[: pronoun.start()]):
        return Reference(CLARIFY, concepts=state.pair)  # nothing named before it: either one
    return None
