"""The dialogue state: an explicit, inspectable memory of the conversation (RFC-0007).

Nothing here is opaque: the state is a function of the turns played so far, so the
same conversation gives the same state and the same answers. It keeps

* the **topics**, in order of first appearance (bounded), with their class and
  the turn they appeared at, and the current **focus** (what a pronoun means);
* the **enumeration** the user may point into ("the first", "the last"): the items
  of the last list, comparison or "which one" answer;
* the **last production**, with an identifier, the target of refinements;
* the persistent **directives** ("answer short", "answer in English") and their lifting;
* the **pending** question Axiome asked and the request it waits to replay;
* a deterministic **summary** of what was talked about.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from axiome.dialogue.events import Say

if TYPE_CHECKING:
    from axiome.team.analyst import Analysis

MAX_TOPICS = 12
MAX_HISTORY = 12
SHORT = "short"
LANG = "lang"
CLARIFY = "clarify"  # which of two subjects does a pronoun mean?
WHICH = "which"  # "which one is faster?" with a single subject: compared to what?


@dataclass(frozen=True, slots=True)
class Topic:
    concept: str
    text: str  # the user's words when it first appeared
    cls: str  # direct class of the concept ("" when unknown)
    turn: int  # turn of first appearance


@dataclass(frozen=True, slots=True)
class Production:
    """What Axiome last produced: refinements ("shorter", "in descending order") act on it."""

    id: int
    turn: int
    kind: str  # "answer", "list", "compare" or "which"
    subjects: tuple[str, ...] = ()
    items: tuple[str, ...] = ()  # listed members, in the order they were shown
    payload: tuple[str, ...] = ()  # kind-specific facts: ("speed", c1, v1, c2, v2), ("is_a", cls)
    said: tuple[Say, ...] = ()
    analysis: Analysis | None = None


@dataclass(frozen=True, slots=True)
class Pending:
    """A question Axiome asked: the request to replay once the user has answered."""

    kind: str
    request: str
    options: tuple[str, ...] = ()
    detail: str = ""


@dataclass
class DialogueState:
    language: str  # the user's language: a directive back to it is a lifting
    turn: int = 0
    topics: list[Topic] = field(default_factory=list)
    focus: str | None = None
    enumeration: tuple[str, ...] = ()
    pair: tuple[str, ...] = ()  # two subjects introduced at once: a pronoun is ambiguous
    last: Production | None = None
    directives: dict[str, str] = field(default_factory=dict)
    pending: Pending | None = None
    expect: str = ""  # mirror of the analyst's one-turn expectation ("user_name")
    history: list[Analysis] = field(default_factory=list)  # repeatable questions
    questions: int = 0
    _productions: int = field(default=0, repr=False)

    # -- topics ----------------------------------------------------------------
    def mention(self, concept: str, text: str, cls: str) -> None:
        """A subject was talked about: remember its first appearance, and focus on it."""
        if concept not in self.concepts():
            self.topics.append(Topic(concept, text, cls, self.turn))
            del self.topics[:-MAX_TOPICS]
            if self.enumeration and concept not in self.enumeration:
                self.enumeration = ()
        self.focus = concept
        self.pair = ()

    def concepts(self) -> list[str]:
        return [t.concept for t in self.topics]

    def topic(self, concept: str) -> Topic | None:
        return next((t for t in self.topics if t.concept == concept), None)

    def referents(self) -> list[str]:
        """What "the first", "the last" point into: the enumeration, else a coherent set."""
        if len(self.enumeration) >= 2:
            return list(self.enumeration)
        focus = self.topic(self.focus) if self.focus else None
        if focus is not None and focus.cls:
            same = [t.concept for t in self.topics if t.cls == focus.cls]
            if len(same) >= 2:
                return same
        return self.concepts()

    def before(self) -> str | None:
        """The subject that appeared just before the focus."""
        concepts = self.concepts()
        if self.focus not in concepts:
            return concepts[-2] if len(concepts) >= 2 else None
        at = concepts.index(self.focus)
        return concepts[at - 1] if at > 0 else None

    def focus_on(self, concept: str) -> None:
        self.focus = concept
        self.pair = ()

    # -- productions -----------------------------------------------------------
    def produce(self, kind: str, **fields: object) -> Production:
        self._productions += 1
        made = Production(self._productions, self.turn, kind, **fields)  # type: ignore[arg-type]
        self.last = made
        return made

    def refine(self, **fields: object) -> Production:
        assert self.last is not None
        self._productions += 1
        self.last = replace(self.last, id=self._productions, turn=self.turn, **fields)  # type: ignore[arg-type]
        return self.last

    def remember_question(self, analysis: Analysis) -> None:
        self.history.append(analysis)
        del self.history[:-MAX_HISTORY]
        self.questions += 1

    # -- directives ------------------------------------------------------------
    @property
    def short(self) -> bool:
        return SHORT in self.directives

    @property
    def voice(self) -> str:
        return self.directives.get(LANG, self.language)

    def direct(self, name: str, value: str = "") -> None:
        if name == LANG and value == self.language:
            self.directives.pop(LANG, None)  # back to the user's own language: lifted
        else:
            self.directives[name] = value

    def lift(self, name: str) -> None:
        self.directives.pop(name, None)

    # -- inspection ------------------------------------------------------------
    def snapshot(self) -> dict[str, object]:
        """The state as plain data (what the benches and ``:état`` read)."""
        names = sorted(f"{k}:{v}" if v else k for k, v in self.directives.items())
        pending = [self.pending.kind] if self.pending else []
        if self.expect:
            pending.append(self.expect.split(":")[0])
        return {
            "turn": self.turn,
            "top": self.focus or "",
            "topics": self.concepts(),
            "enumeration": list(self.enumeration),
            "directives": names,
            "pending": sorted(pending),
            "last": self.last.kind if self.last else "",
        }
