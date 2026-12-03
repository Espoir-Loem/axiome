"""Analyst: understands what the user wants.

Checklist: detect explicit level requests and style waivers, find the intent,
resolve every mention to a concept (or flag it unknown / ambiguous), resolve
pronouns and follow-ups against the conversation context, and measure how
technical the user's wording is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from enum import Enum

from axiome.code.library import select
from axiome.code.request import CodeRequest, parse, tokens
from axiome.dialogue.level import Level
from axiome.language.lexicon import GENERAL_DOMAIN, edit_distance
from axiome.language.pack import LanguagePack
from axiome.perception.normalize import fold, squash, words

SHORT_PHRASE = 4  # an unmatched message of at most this many words is read as a topic
MEANINGFUL_WORD = 2  # a message with no word of at least this many letters is incomplete
CONSONANT_RUN = 6  # a word with this many consonants in a row is keyboard noise ("asdfghjkl")
_ARITH = re.compile(r"[\d\s+\-*/^%().,]+")
_OPERATOR = re.compile(r"[\d)]\s*[+\-*/^%]\s*[\d(]|\d\s*\^")
_LEADING_OPERATOR = re.compile(r"^[+\-*/^%]")
_CONSONANTS = re.compile(r"[bcdfghjklmnpqrstvwxz]+")
_TOKEN = re.compile(r"[a-z0-9]+")
_ELONGATED = re.compile(r"(.)\1+$")
SOCIAL_MAX_WORDS = 3  # a typo is corrected in a message this short ("mrci beaucoup")
SOCIAL_MIN_LENGTH = 4  # shorter tokens are too ambiguous ("byte" is not "bye")
SOCIAL_LONG = 6  # from this length, two typos are tolerated


def _letters(text: str) -> int:
    return sum(c.isalnum() for c in text)


class Intent(Enum):
    GREETING = "greeting"
    THANKS = "thanks"
    FAREWELL = "farewell"
    IDENTITY = "identity"
    CAPABILITIES = "capabilities"
    CAPABILITY_CODE = "capability_code"
    CONFUSION = "confusion"
    LEVEL = "level"
    PROPERTIES = "properties"
    UNIT = "unit"
    COMPLEXITY = "complexity"
    MEMBERS = "members"
    CHECK_IS_A = "check_is_a"
    DEFINITION = "definition"
    RESEARCH = "research"
    FOLLOW_UP = "follow_up"
    TEACH_IS_A = "teach_is_a"
    HOW_ARE_YOU = "how_are_you"
    USER_FINE = "user_fine"
    NAME = "name"
    USER_NAME = "user_name"
    ACK = "ack"
    CHAT = "chat"  # addressed to Axiome but not understood: never a web search
    INCOMPLETE = "incomplete"  # nothing meaningful to work on ("h", "?")
    SINGLE_LETTER = "single_letter"  # topic is one letter: the letter itself, or a cut question
    ASK_USER_NAME = "ask_user_name"
    IDENTITY_AI = "identity_ai"
    HELP = "help"
    DATE = "date"
    CLOCK = "clock"
    FORECAST = "forecast"
    WRITE_CODE = "write_code"
    PURPOSE = "purpose"
    COMPARE = "compare"
    WHY_IS_A = "why_is_a"
    WHY = "why"
    WHO = "who"
    CHECK_PROPERTY = "check_property"
    REQUIREMENTS = "requirements"
    ARITHMETIC = "arithmetic"
    LAUGHTER = "laughter"
    FILLER = "filler"
    GIBBERISH = "gibberish"
    LIMITS = "limits"
    LETTER = "letter"
    USER_FINE_ASK = "user_fine_ask"
    WHY_LAST = "why_last"
    MORE = "more"
    TRANSLATE = "translate"
    UNKNOWN = "unknown"


TOPICAL = frozenset(
    {
        Intent.PROPERTIES,
        Intent.UNIT,
        Intent.COMPLEXITY,
        Intent.MEMBERS,
        Intent.DEFINITION,
        Intent.RESEARCH,
        Intent.WHO,
        Intent.WHY,
    }
)


# Questions a short follow-up can repeat on another subject ("and quicksort?").
REPEATABLE = frozenset(
    {
        Intent.PROPERTIES,
        Intent.UNIT,
        Intent.COMPLEXITY,
        Intent.MEMBERS,
        Intent.DEFINITION,
        Intent.WHO,
        Intent.CHECK_IS_A,
        Intent.CHECK_PROPERTY,
        Intent.REQUIREMENTS,
    }
)


@dataclass(frozen=True, slots=True)
class Mention:
    text: str  # the user's own words (original spelling)
    concepts: tuple[str, ...]  # candidates; empty when unknown
    pronoun: bool = False
    article: str = ""  # article the user put before the word (gives its gender)
    corrected: bool = False  # resolved through a typo correction

    @property
    def concept(self) -> str | None:
        return self.concepts[0] if len(self.concepts) == 1 else None

    @property
    def ambiguous(self) -> bool:
        return len(self.concepts) > 1


@dataclass(frozen=True, slots=True)
class Analysis:
    intent: Intent
    subject: Mention | None = None
    obj: Mention | None = None
    level: Level | None = None  # explicit request in this message
    waivers: frozenset[str] = frozenset()
    technical_terms: int = 0
    domain: str = GENERAL_DOMAIN
    detail: str = ""  # extra slot: arithmetic expression, property adjective, need...
    code: CodeRequest | None = None  # the task and language of a request for code
    confirmed: bool = False  # the user agreed to a web search of this word


@dataclass
class Context:
    """What the conversation is about (updated by the session after each turn)."""

    topic: Mention | None = None
    intent: Intent | None = None
    history: list[str] = field(default_factory=list)
    expect: str = ""  # what Axiome just asked for ("user_name"), valid for one turn
    last: Analysis | None = None  # the last complete question: short follow-ups reuse it
    last_result: str = ""  # the last calculated value: "and times 3?" continues from it


def _cut(orig: str, folded: str, pattern: re.Pattern[str]) -> tuple[str, str]:
    """Remove every match of ``pattern`` (found on ``folded``) from both strings."""
    spans = [m.span() for m in pattern.finditer(folded)]
    for start, end in reversed(spans):
        orig, folded = orig[:start] + orig[end:], folded[:start] + folded[end:]
    return orig, folded


def _tidy(orig: str, folded: str) -> tuple[str, str]:
    """Squash spaces and drop leftover separators, keeping both strings aligned."""
    keep = [
        i for i, c in enumerate(folded) if not (c.isspace() and (i == 0 or folded[i - 1].isspace()))
    ]
    orig, folded = "".join(orig[i] for i in keep), "".join(folded[i] for i in keep)
    strip = " ,;:"
    left = len(folded) - len(folded.lstrip(strip))
    right = len(folded.rstrip(strip))
    orig, folded = orig[left:right], folded[left:right]
    folded = re.sub(r" ([?!.])$", r"\1", folded)
    orig = re.sub(r" ([?!.])$", r"\1", orig)
    return orig, folded


def _detail(match: re.Match[str] | None) -> str:
    if match is None:
        return ""
    groups = match.groupdict()
    return groups.get("p") or groups.get("q") or groups.get("l") or ""


def _continue(analysis: Analysis, context: Context) -> Analysis:
    """A follow-up ("and quicksort?", "I meant a queue") asks the last question again."""
    last = context.last
    if last is not None and last.intent in REPEATABLE:
        return replace(last, subject=analysis.subject, level=analysis.level)
    intent = context.intent if context.intent in TOPICAL else Intent.DEFINITION
    return replace(analysis, intent=intent or Intent.DEFINITION)


def _gibberish(folded: str) -> bool:
    tokens = words(folded)
    return len(tokens) == 1 and any(
        len(run) >= CONSONANT_RUN for run in _CONSONANTS.findall(tokens[0])
    )


class Analyst:
    def __init__(self, pack: LanguagePack) -> None:
        self.pack = pack

    def _strip_article(self, orig: str, folded: str) -> tuple[str, str, str]:
        for article in self.pack.articles:
            glue = "" if article.endswith("'") else " "
            prefix = article + glue
            if folded.startswith(prefix) and len(folded) > len(prefix):
                return orig[len(prefix) :], folded[len(prefix) :], article
        return orig, folded, ""

    def resolve(self, orig: str, folded: str, context: Context) -> Mention:
        orig, folded = orig.strip(" ?.!"), folded.strip(" ?.!")
        if folded in self.pack.pronouns:
            if context.topic is not None:
                return context.topic
            return Mention(orig, (), pronoun=True)
        orig, folded, article = self._strip_article(orig, folded)
        found = self.pack.lexicon.lookup(folded)
        if found:
            return Mention(orig, found, article=article)
        guess = self.pack.lexicon.closest(folded)
        return Mention(orig, guess, article=article, corrected=bool(guess))

    def _valid(self, intent: Intent, m: re.Match[str], context: Context) -> bool:
        """Some patterns are too broad on their own: check that the words make sense."""
        if intent is Intent.CHECK_PROPERTY:
            return self.pack.lexicon.adjective(m["p"]) is not None
        if intent is Intent.WRITE_CODE:  # a loose phrasing needs a task we know
            return m.groupdict().get("w") is None or bool(select(tokens(m.string)))
        if intent is Intent.WHY_IS_A:
            return all(
                self.resolve(m[g], m[g], context).concepts or m[g] in self.pack.pronouns
                for g in ("x", "y")
            )
        return True

    def _social_word(self, token: str) -> str | None:
        """The greeting, thanks or farewell word a mistyped ``token`` stands for."""
        if len(token) < SOCIAL_MIN_LENGTH or self.pack.lexicon.lookup(token):
            return None
        known = sorted({w for group in self.pack.social_words.values() for w in group})
        if token in known:
            return None
        collapsed = _ELONGATED.sub(r"\1", token)  # "byee", "mercii"
        if collapsed in known:
            return collapsed
        limit = 2 if len(token) >= SOCIAL_LONG else 1
        near = [
            w
            for w in known
            if len(w) >= SOCIAL_MIN_LENGTH and edit_distance(token, w, limit) <= limit
        ]
        return near[0] if near else None

    def correct_social(self, orig: str, folded: str) -> tuple[str, str]:
        """Fix a typo in a short greeting, thanks or farewell before anything looks it up."""
        found = list(_TOKEN.finditer(folded))
        if not found or len(found) > SOCIAL_MAX_WORDS:
            return orig, folded
        for m in reversed(found):
            word = self._social_word(m.group())
            if word is not None:
                orig = orig[: m.start()] + word + orig[m.end() :]
                folded = folded[: m.start()] + word + folded[m.end() :]
        return orig, folded

    def _confirmed(self, folded: str, context: Context, waivers: frozenset[str]) -> Analysis | None:
        """ "Yes" to "Did you mean X?" or to "Shall I search for X?"."""
        kind, _, word = context.expect.partition(":")
        if kind not in ("suggest", "search") or not self.pack.confirm_yes.fullmatch(folded):
            return None
        if kind == "suggest":
            return self.analyze(word, replace(context, expect=""))
        return Analysis(
            Intent.DEFINITION,
            Mention(word, ()),
            waivers=waivers,
            domain=GENERAL_DOMAIN,
            confirmed=True,
        )

    def arithmetic(self, folded: str, previous: str = "") -> str | None:
        """The expression if the message is a calculation ("combien font 2 + 2 ?").

        A message starting with an operator ("et fois 3 ?") continues ``previous``.
        """
        text = self.pack.arith_prefix.sub("", folded.strip()).rstrip(" ?!=.")
        first, _, rest = text.partition(" ")
        if first in self.pack.continuers:
            text = rest
        for spoken in sorted(self.pack.operators, key=lambda w: (-len(w), w)):
            text = re.sub(rf"\b{re.escape(spoken)}\b", f" {self.pack.operators[spoken]} ", text)
        text = " ".join(text.split())
        if previous and _LEADING_OPERATOR.match(text):
            base = previous if previous.lstrip("-").isdigit() else f"({previous})"
            text = f"{base} {text}"
        if text and _ARITH.fullmatch(text) and _OPERATOR.search(text):
            return text
        return None

    def _match(
        self, folded: str, context: Context | None = None
    ) -> tuple[Intent, re.Match[str] | None]:
        ctx = context or Context()
        for name, pattern in self.pack.intents:
            m = pattern.search(folded)
            if m and self._valid(Intent(name), m, ctx):
                return Intent(name), m
        tokens = words(folded)
        if self.pack.personal_markers.intersection(tokens):
            return Intent.CHAT, None
        if _gibberish(folded) and not self.pack.lexicon.lookup(folded.strip(" ?.!")):
            return Intent.GIBBERISH, None
        if folded.strip(" ?.!") and len(tokens) <= SHORT_PHRASE:
            return Intent.DEFINITION, None
        return Intent.UNKNOWN, None

    def _mentions(
        self,
        intent: Intent,
        match: re.Match[str] | None,
        orig: str,
        folded: str,
        context: Context,
    ) -> tuple[Mention | None, Mention | None]:
        groups = match.groupdict() if match is not None else {}
        subject = obj = None
        if match is not None and groups.get("n"):
            subject = Mention(orig[match.start("n") : match.end("n")], ())
        elif match is not None and "x" in groups:
            subject = self.resolve(orig[match.start("x") : match.end("x")], match["x"], context)
        elif intent in (Intent.DEFINITION, Intent.GIBBERISH):
            subject = self.resolve(orig, folded, context)
        elif intent is Intent.WHY:
            subject = Mention(orig.strip(" ?.!"), ())
        if match is not None and groups.get("y"):
            obj = self.resolve(orig[match.start("y") : match.end("y")], match["y"], context)
            if groups.get("ya") and not obj.article:
                obj = Mention(obj.text, obj.concepts, obj.pronoun, match["ya"].strip())
        return subject, obj

    def _shortcut(self, folded: str, waivers: frozenset[str], context: Context) -> Analysis | None:
        """Messages recognized as a whole: a calculation, a laugh, a hesitation."""
        expression = self.arithmetic(folded, context.last_result)
        if expression is not None:
            return Analysis(Intent.ARITHMETIC, waivers=waivers, detail=expression)
        for intent, pattern in (
            (Intent.LAUGHTER, self.pack.laughter),
            (Intent.FILLER, self.pack.filler),
        ):
            if pattern.fullmatch(folded):
                return Analysis(intent, waivers=waivers)
        return None

    def _classify(
        self, orig: str, folded: str, level: Level | None, context: Context
    ) -> tuple[Intent, re.Match[str] | None, str, str]:
        if level is not None and self.pack.level_only.fullmatch(folded.strip()):
            return Intent.LEVEL, None, orig, folded
        intent, match = self._match(folded, context)
        if intent is Intent.UNKNOWN and ", " in folded:  # "context..., actual question?"
            cut = folded.rindex(", ") + 2
            orig, folded = orig[cut:], folded[cut:]
            intent, match = self._match(folded, context)
        if (
            intent is not Intent.LETTER
            and context.expect.startswith("letter:")
            and self.pack.letter_confirm.search(folded)  # "oui, la lettre"
        ):
            letter = context.expect.removeprefix("letter:")
            return Intent.LETTER, re.match(r"(?P<p>.+)", letter), orig, folded
        if match is None and context.expect == "user_name" and 0 < len(words(folded)) <= 2:
            name = orig.strip(" ?.!")  # the answer to "what's your name?"
            return Intent.USER_NAME, re.match(r"(?P<n>.+)", name), name, name
        return intent, match, orig, folded

    def analyze(self, text: str, context: Context) -> Analysis:
        orig = squash(text)
        folded = squash(fold(text))
        waivers = frozenset(c for c, p in self.pack.style.waivers.items() if p.search(folded))
        level: Level | None = None
        for name, signal in sorted(self.pack.level_signals.items()):
            if signal.search(folded):
                level = Level.BEGINNER if name == "beginner" else Level.EXPERT
                orig, folded = _cut(orig, folded, signal)
        orig, folded = _tidy(orig, folded)
        confirmed = self._confirmed(folded, context, waivers)
        if confirmed is not None:
            return confirmed
        orig, folded = self.correct_social(orig, folded)
        shortcut = self._shortcut(folded, waivers, context)
        if shortcut is not None:
            return shortcut
        greeting = self.pack.greeting_prefix.match(folded)
        if greeting is not None:  # "salut, ça va ?": answer the question
            orig, folded = orig[greeting.end() :], folded[greeting.end() :]
        intent, match, orig, folded = self._classify(orig, folded, level, context)
        subject, obj = self._mentions(intent, match, orig, folded, context)
        if intent is not Intent.LEVEL and not any(
            len(w) >= MEANINGFUL_WORD for w in words(fold(text))
        ):
            intent, subject, obj = Intent.INCOMPLETE, None, None
        elif intent in TOPICAL and subject is not None and _letters(subject.text) == 1:
            intent = Intent.SINGLE_LETTER
        lexicon = self.pack.lexicon
        own = set(subject.concepts if subject else ()) | set(obj.concepts if obj else ())
        technical = {
            c
            for c in lexicon.scan(text)
            if c not in own and (lx := lexicon.get(c)) is not None and lx.level >= 1
        }
        domain = GENERAL_DOMAIN
        focus = subject.concept if subject else None
        if focus is None and context.topic is not None:
            focus = context.topic.concept
        if focus is not None:
            domain = lexicon.lexeme(focus).domain
        detail = _detail(match)
        if intent is Intent.PURPOSE and match is not None:
            detail, subject = match["x"], None
        code = None
        if intent is Intent.WRITE_CODE:
            code = parse(folded, self.pack.code_languages, self.pack.code_language_marker)
        analysis = Analysis(
            intent, subject, obj, level, waivers, len(technical), domain, detail, code
        )
        return _continue(analysis, context) if intent is Intent.FOLLOW_UP else analysis
