"""Multi-turn conversation benches (``evals/dialogue_*``): the dialogue state, graded turn by turn.

A line is one conversation; every turn carries its own expectation:

    {"id": "dlg-w-01", "category": "referents", "lang": "fr",
     "turns": [["qu'est-ce qu'un quicksort ?", {"contains": ["tri rapide"]}],
               ["lequel est le plus rapide ?", {"contains": ["tri fusion"],
                                                "state": {"top": "merge_sort"}}]]}

Besides the checks of :mod:`axiome.evaluation.runner`, a turn may require
``in_order`` (substrings in that order) and ``state`` (keys compared with
``Session.state.snapshot()``: ``top``, ``topics_include``, ``directives``,
``pending``, ``last``). The headline score is the number of conversations in
which every turn passes; the per-turn score is reported next to it.
"""

from __future__ import annotations

import json
import traceback
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import timezone
from pathlib import Path
from typing import Any

from axiome.core.clock import FixedClock
from axiome.dialogue.events import Say, Searching, Thinking
from axiome.dialogue.layout import render
from axiome.dialogue.session import Session
from axiome.evaluation.runner import EVAL_TIME, Case, FixtureProvider, grade
from axiome.kernel import Kernel
from axiome.perception.normalize import fold
from axiome.team.researcher import Researcher


@dataclass(frozen=True, slots=True)
class Conversation:
    id: str
    category: str
    lang: str
    turns: tuple[tuple[str, dict[str, Any]], ...]


@dataclass(frozen=True, slots=True)
class TurnOutcome:
    text: str
    answer: str
    failures: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ConversationOutcome:
    conversation: Conversation
    turns: tuple[TurnOutcome, ...]

    @property
    def passed(self) -> bool:
        return all(not t.failures for t in self.turns)


@dataclass
class DialogueReport:
    outcomes: list[ConversationOutcome] = field(default_factory=list)

    @property
    def score(self) -> tuple[int, int]:
        return sum(o.passed for o in self.outcomes), len(self.outcomes)

    @property
    def turn_score(self) -> tuple[int, int]:
        turns = [t for o in self.outcomes for t in o.turns]
        return sum(not t.failures for t in turns), len(turns)

    def by_category(self) -> dict[str, tuple[int, int]]:
        total: Counter[str] = Counter()
        ok: Counter[str] = Counter()
        for o in self.outcomes:
            total[o.conversation.category] += 1
            ok[o.conversation.category] += o.passed
        return {c: (ok[c], total[c]) for c in sorted(total)}

    def markdown(self) -> str:
        passed, total = self.score
        done, turns = self.turn_score
        lines = [
            "# Rapport d'évaluation (conversations)",
            "",
            f"Conversations réussies : **{passed}/{total}** ({(100 * passed) // max(1, total)} %)",
            f"Tours réussis : **{done}/{turns}** ({(100 * done) // max(1, turns)} %)",
            "",
            "| Catégorie | Réussies | Total |",
            "|---|---|---|",
        ]
        lines += [f"| {c} | {ok} | {n} |" for c, (ok, n) in self.by_category().items()]
        failed = [o for o in self.outcomes if not o.passed]
        if failed:
            lines += ["", "## Échecs", ""]
        for o in failed:
            lines.append(f"### {o.conversation.id} ({o.conversation.lang})")
            for n, t in enumerate(o.turns, start=1):
                if t.failures:
                    shown = t.answer.replace("\n", " / ")[:200]
                    lines.append(f"- tour {n} `{t.text}` : {'; '.join(t.failures)} | {shown}")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"


def load_conversations(paths: Iterable[Path]) -> list[Conversation]:
    out: list[Conversation] = []
    for path in sorted(paths):
        for line in path.read_text("utf-8").splitlines():
            if not line.strip():
                continue
            data = json.loads(line)
            turns = tuple((str(t[0]), dict(t[1])) for t in data["turns"])
            out.append(Conversation(data["id"], data["category"], data["lang"], turns))
    ids = [c.id for c in out]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError(f"duplicate conversation ids: {duplicates}")
    return out


def _order(answer: str, needles: list[str]) -> list[str]:
    text, at = fold(answer), 0
    for needle in needles:
        found = text.find(fold(needle), at)
        if found < 0:
            return [f"« {needle} » absent ou hors de l'ordre attendu"]
        at = found + len(fold(needle))
    return []


def _state(session: Session, expected: dict[str, Any]) -> list[str]:
    state = getattr(session, "state", None)
    if state is None:
        return ["pas d'état de dialogue"]
    seen = state.snapshot()
    out: list[str] = []
    for key, want in sorted(expected.items()):
        if key == "topics_include":
            out += [f"sujet absent : {c}" for c in want if c not in seen["topics"]]
        elif seen.get(key if key != "top" else "top") != want:
            out.append(f"état {key} = {seen.get(key)!r}, attendu {want!r}")
    return out


def run_conversation(conv: Conversation, records: dict[str, list[dict[str, str]]]) -> ConversationOutcome:
    kernel = Kernel.in_memory(FixedClock(EVAL_TIME))
    session = Session(kernel, conv.lang, Researcher([FixtureProvider(records)]), timezone=timezone.utc)
    outcomes: list[TurnOutcome] = []
    for text, expect in conv.turns:
        try:
            events = list(session.respond(text))
        except Exception:
            outcomes.append(TurnOutcome(text, "", (f"plantage : {traceback.format_exc(limit=3)}",)))
            continue
        answer = render(e for e in events if not isinstance(e, Thinking))
        searched = any(isinstance(e, Searching) for e in events)
        tells: list[str] = []
        for e in events:
            if isinstance(e, Say):
                tells += session.reviewer.style(e.text)[1]
        case = Case(conv.id, conv.category, conv.lang, text, expect)
        failures = grade(case, answer, searched, sorted(set(tells)))
        failures += _order(answer, expect.get("in_order", []))
        if "state" in expect:
            failures += _state(session, expect["state"])
        outcomes.append(TurnOutcome(text, answer, tuple(failures)))
    return ConversationOutcome(conv, tuple(outcomes))


def run(suite_dir: Path, fixtures: Path) -> DialogueReport:
    records = json.loads(fixtures.read_text("utf-8")) if fixtures.exists() else {}
    report = DialogueReport()
    for conv in load_conversations(suite_dir.glob("*.jsonl")):
        report.outcomes.append(run_conversation(conv, records))
    return report
