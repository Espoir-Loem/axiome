"""Following the conversation: the dialogue layer around the team (RFC-0007).

Before a message reaches the analyst, :meth:`Followups.intercept` resolves what it
refers to (``team/references.py``): a referent is spelled out and the message is analyzed
as usual; a directive, a summary, a "which one" or a refinement is answered here, from the
:class:`~axiome.dialogue.state.DialogueState`. After the answer, :meth:`Followups.finish`
updates the state. Nothing here guesses: an ambiguous pronoun becomes a question.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from axiome.dialogue.events import Event, Say
from axiome.dialogue.level import Level
from axiome.dialogue.state import CLARIFY, LANG, SHORT, WHICH, Pending
from axiome.i18n import t_in
from axiome.perception.normalize import fold
from axiome.reasoning.terms import Atom
from axiome.team import references as ref
from axiome.team.analyst import REPEATABLE, TOPICAL, Analysis, Intent, Mention
from axiome.team.planner import Aspect, make_plan
from axiome.team.verifier import (
    Fact,
    ancestry,
    base_facts,
    disjointness,
    held,
    is_a_path,
    verify,
)
from axiome.team.writer import EXPLICIT_MEMBER_CAP, LEAD, NOTE, POINT, SOCIAL, SOURCE, Claim

if TYPE_CHECKING:
    from axiome.dialogue.session import Session

Handler = Callable[[Level], Iterable[Event | Claim]]
SUBJECTED = TOPICAL | {
    Intent.CHECK_IS_A,
    Intent.CHECK_PROPERTY,
    Intent.REQUIREMENTS,
    Intent.WHY_IS_A,
    Intent.COMPARE,
}
# Growth orders, slowest-growing first (a smaller rank is faster).
GROWTH = ("o(1)", "o(log n)", "o(n)", "o(n log n)", "o(n^2)", "o(n^3)", "o(2^n)")
MIN_COMPARED = 2


@dataclass(frozen=True, slots=True)
class Intercept:
    """What to do with a message: analyze ``text`` (or ``analysis``), or run ``handler``."""

    text: str
    analysis: Analysis | None = None
    handler: Handler | None = None


def growth(value: str) -> int | None:
    key = " ".join(value.lower().split())
    return GROWTH.index(key) if key in GROWTH else None


def shorten(claims: list[Claim]) -> list[Claim]:
    """The short form of an answer: its first lead sentence, notes and sources kept."""
    out: list[Claim] = []
    lead = False
    for claim in claims:
        if claim.role == LEAD and not lead:
            lead = True
            out.append(claim)
        elif claim.role in (SOCIAL, NOTE, SOURCE):
            out.append(claim)
    return out


class Followups:
    def __init__(self, session: Session) -> None:
        self.s = session

    # -- before the answer ----------------------------------------------------------
    def intercept(self, text: str) -> Intercept:
        s, st = self.s, self.s.state
        st.turn += 1
        if s.context.expect:  # Axiome's own question (a name, a letter) takes the next message
            st.pending = None
            return Intercept(text)
        pack, lexicon = ref.patterns(s.input_pack.code), s.input_pack.lexicon
        if st.pending is not None:
            pending, st.pending = st.pending, None
            got = ref.answer(text, pending, st, pack, lexicon)
            if got is not None:
                return self._answered(pending, got)
        found = ref.resolve(text, st, pack, lexicon, s.input_pack.languages)
        return Intercept(text) if found is None else self._dispatch(found, text)

    def _dispatch(self, found: ref.Reference, text: str) -> Intercept:
        s, st = self.s, self.s.state
        kind = found.kind
        if kind == ref.REWRITE:
            if found.concepts:
                self._focus(found.concepts[0])
            return Intercept(found.text)
        if kind in (ref.SHORT_ON, ref.SHORT_OFF, ref.LANGUAGE):
            return self._directive(found)
        if kind == ref.SUMMARY:
            return Intercept(text, handler=lambda level: self._summary())
        if kind == ref.BEFORE:
            return self._before()
        if kind == ref.AGAIN:
            return self._again(text, found)
        if kind == ref.WHICH:
            if self._criterion(found.arg) is None:
                return Intercept(text)  # "which are the mammals?" is a plain question
            return Intercept(text, handler=lambda level: self._which(found.arg, text, level))
        if kind == ref.SHORTER:
            return Intercept(text, handler=lambda level: self._shorter())
        if kind == ref.EXPLAIN:
            return self._explain(text)
        if kind == ref.SORT:
            return Intercept(text, handler=lambda level: self._sort(found.arg, level))
        assert kind == ref.CLARIFY
        st.pending = Pending(CLARIFY, text, found.concepts)
        a, b = found.concepts[:2]
        return Intercept(
            text,
            handler=lambda level: [
                s.writer.social("clarify_pronoun", a=s.writer.np(a), b=s.writer.np(b))
            ],
        )

    def _directive(self, found: ref.Reference) -> Intercept:
        s, st = self.s, self.s.state
        if found.kind == ref.LANGUAGE:
            s.speak(found.arg)
            st.direct(LANG, found.arg)
            return self._say("directive_lang", lang=s.pack.language_names.get(found.arg, found.arg))
        if found.kind == ref.SHORT_ON:
            st.direct(SHORT)
            return self._say("directive_short_on")
        st.lift(SHORT)
        return self._say("directive_short_off")

    def _answered(self, pending: Pending, got: ref.Reference) -> Intercept:
        concept = got.concepts[0]
        if pending.kind == CLARIFY:
            self._focus(concept)
            return Intercept(pending.request)
        candidates = [*pending.options, concept]
        return Intercept(
            pending.request,
            handler=lambda level: self._which(pending.detail, pending.request, level, candidates),
        )

    def _say(self, key: str, **slots: object) -> Intercept:
        return Intercept("", handler=lambda level: [self.s.writer.social(key, **slots)])

    def _focus(self, concept: str) -> None:
        """Make ``concept`` what the next pronoun means."""
        s = self.s
        s.state.focus_on(concept)
        s.context.topic = Mention(s.input_pack.lexicon.lexeme(concept).lemma, (concept,))

    # -- the answers of the dialogue layer -------------------------------------------
    def _summary(self) -> list[Claim]:
        s = self.s
        concepts = s.state.concepts()
        if not concepts:
            return [s.writer.social("summary_empty")]
        item = s.pack.templates["summary_item"]
        names = [item.format(c=s.writer.np(c)) for c in concepts]
        return [s.writer.social("summary", items=s.pack.join(names))]

    def _before(self) -> Intercept:
        s, target = self.s, self.s.state.before()
        if target is None:
            return self._say("before_none")
        self._focus(target)
        return self._say("before_answer", x=s.writer.np(target))

    def _again(self, text: str, found: ref.Reference) -> Intercept:
        st = self.s.state
        if not st.history:
            return self._say("again_none")
        latest = st.history[-1]
        previous = next((a for a in reversed(st.history) if a.intent is not latest.intent), latest)
        concept = found.concepts[0] if found.concepts else st.focus
        if concept is None:
            return self._say("no_topic")
        self._focus(concept)
        mention = Mention(self.s.input_pack.lexicon.lexeme(concept).lemma, (concept,))
        return Intercept(text, analysis=replace(previous, subject=mention))

    def _shorter(self) -> list[Claim]:
        s, last = self.s, self.s.state.last
        lead = next((say for say in last.said if say.role == LEAD), None) if last else None
        if lead is None:
            return [s.writer.social("refine_none")]
        s.state.refine()
        return [Claim(lead.text, lead.status, lead.support, role=LEAD)]

    def _explain(self, text: str) -> Intercept:
        s, last = self.s, self.s.state.last
        pack = ref.patterns(s.input_pack.code)
        if last is None:
            return self._say("refine_none")
        if last.kind == "which":
            return Intercept(text, handler=lambda level: self.why(level) or [])
        if last.kind in ("compare", "list") and last.analysis is not None:
            analysis = last.analysis
            if last.kind == "compare":
                return Intercept(text, handler=lambda level: s._compare(analysis, Level.EXPERT))
            return Intercept(text, handler=lambda level: s._topical(analysis, Level.EXPERT))
        return Intercept(pack.more)

    def _sort(self, direction: str, level: Level) -> list[Claim]:
        s, st = self.s, self.s.state
        last = st.last
        if last is None or last.kind != "list" or not last.items:
            return [s.writer.social("refine_none")]
        lexicon = s.pack.lexicon
        if direction == "reverse":
            items = list(reversed(last.items))
        else:
            items = sorted(
                last.items, key=lambda c: fold(lexicon.lexeme(c).lemma), reverse=direction == "desc"
            )
        cls = last.subjects[0]
        facts = [f for i in items if (f := held(s.kernel, Atom("is_a", (i, cls)))) is not None]
        shown = s.pack.join([format(s.writer.np(i), "def") for i in items])
        claim = s.writer.fact_claim("members", facts, level, LEAD, c=s.writer.np(cls), items=shown)
        st.refine(items=tuple(items))
        st.enumeration = tuple(items)
        return [claim]

    # -- "which one" ------------------------------------------------------------------
    def _criterion(self, arg: str) -> tuple[str, str] | None:
        """What a "which one" asks: ("speed", fast|slow), ("has_property", p) or ("is_a", c)."""
        if arg in ("fast", "slow"):
            return "speed", arg
        pack = ref.patterns(self.s.input_pack.code)
        lexicon = self.s.input_pack.lexicon
        word = ref.strip_leading(arg, pack.copulas)
        if prop := lexicon.adjective(word):
            return "has_property", prop
        found = lexicon.lookup(ref.strip_leading(word, pack.articles))
        return ("is_a", found[0]) if len(found) == 1 else None

    def _which(
        self,
        arg: str,
        request: str,
        level: Level,
        candidates: list[str] | None = None,
    ) -> list[Claim]:
        s, st = self.s, self.s.state
        said = self._criterion(arg)
        if said is None:
            return [s.writer.social("which_criterion")]
        cands = candidates if candidates is not None else st.referents()
        if len(cands) < MIN_COMPARED:
            if st.focus is None:
                return [s.writer.social("no_topic")]
            st.pending = Pending(WHICH, request, (st.focus,), arg)
            return [s.writer.social("which_ask", x=s.writer.np(st.focus))]
        kind, value = said
        if kind == "speed":
            return self._which_speed(value, cands, level)
        return self._which_holds(kind, value, cands, level)

    def _names(self, concepts: Iterable[str]) -> str:
        return self.s.pack.join([format(self.s.writer.np(c), "def") for c in concepts])

    def _which_speed(self, way: str, cands: list[str], level: Level) -> list[Claim]:
        s, st = self.s, self.s.state
        w = s.writer
        values: dict[str, str] = {}
        ranked: list[tuple[str, Fact]] = []
        for c in cands:
            stated = base_facts(s.kernel, "worst_time_complexity", c)
            if stated and growth(str(stated[0].atom.args[1])) is not None:
                values[c] = str(stated[0].atom.args[1])
                ranked.append((c, stated[0]))
        out: list[Claim] = []
        unknown = [c for c in cands if c not in {c for c, _ in ranked}]
        if len(ranked) < MIN_COMPARED:
            out.append(w.social("which_no_data"))
        else:
            ranked.sort(key=lambda cf: (growth(values[cf[0]]) or 0, cands.index(cf[0])))
            order = [c for c, _ in ranked]
            used = [f for _, f in ranked]
            best, worst = order[0], order[-1]
            st.enumeration = tuple(cands)
            st.produce(
                "which",
                subjects=tuple(cands),
                items=tuple(order),
                payload=("speed", *[x for c in order for x in (c, values[c])]),
            )
            if growth(values[best]) == growth(values[worst]):
                out.append(
                    w.fact_claim(
                        "speed_tie", used, level, LEAD, items=self._names(order), v=values[best]
                    )
                )
            else:
                self._focus(best if way == "fast" else worst)
                out.append(self._speed_claim(way, ranked, values, level))
        if unknown:
            out.append(w.social("unknown_complexity", items=self._names(unknown)))
        return out

    def _speed_claim(
        self, way: str, ranked: list[tuple[str, Fact]], values: dict[str, str], level: Level
    ) -> Claim:
        s = self.s
        w, templates = s.writer, s.pack.templates
        used = [f for _, f in ranked]
        if len(ranked) == MIN_COMPARED:
            (fast, _), (slow, _) = ranked
            if way == "fast":
                a, b, adj = fast, slow, templates["adj_fast"]
            else:
                feminine = s.pack.lexicon.lexeme(slow).gender == "f"
                a, b, adj = slow, fast, templates["adj_slow_f" if feminine else "adj_slow_m"]
            return w.fact_claim(
                "speed_pair",
                used,
                level,
                LEAD,
                a=w.np(a),
                av=values[a],
                b=w.np(b),
                bv=values[b],
                adj=adj,
            )
        order = [c for c, _ in ranked]
        order = order if way == "fast" else list(reversed(order))
        items = s.pack.join([f"{format(w.np(c), 'def')} ({values[c]})" for c in order])
        key = "speed_rank_fast" if way == "fast" else "speed_rank_slow"
        return w.fact_claim(key, used, level, LEAD, items=items)

    def _which_holds(self, kind: str, goal: str, cands: list[str], level: Level) -> list[Claim]:
        s, st = self.s, self.s.state
        w = s.writer
        yes: list[tuple[str, list[Fact]]] = []
        unknown: list[str] = []
        for c in cands:
            proof: list[Fact] | None
            if kind == "has_property":
                atom = Atom("has_property", (c, goal))
                fact = held(s.kernel, atom)
                proof = [fact] if fact is not None else None
                closed = atom in s.kernel.state.refuted
            else:
                proof = is_a_path(s.kernel, c, goal)
                closed = disjointness(s.kernel, c, goal) is not None
            if proof:
                yes.append((c, proof))
            elif not closed:
                unknown.append(c)
        st.enumeration = tuple(cands)
        st.produce(
            "which", subjects=tuple(cands), items=tuple(c for c, _ in yes), payload=(kind, goal)
        )
        if len(yes) == 1:
            self._focus(yes[0][0])
        out: list[Claim] = []
        names = self._names([c for c, _ in yes])
        if len(yes) == len(cands) and len(yes) >= MIN_COMPARED:
            key = "which_all_2" if len(yes) == MIN_COMPARED else "which_all_n"
            facts = [f for _, proof in yes for f in proof]
            out.append(w.fact_claim(key, facts, level, LEAD, items=names))
        else:
            for i, (c, proof) in enumerate(yes):
                key = "has_property" if kind == "has_property" else "is_a"
                slots = {"s": w.np(c), ("p" if kind == "has_property" else "o"): w.np(goal)}
                out.append(w.fact_claim(key, proof, level, LEAD if i == 0 else POINT, **slots))
        if not yes and not unknown:
            out.append(w.social("which_none", items=self._names(cands)))
        if unknown:
            out.append(w.social("which_unknown", items=self._names(unknown)))
        return out

    # -- "why" after a comparison or a "which one" ------------------------------------
    def why(self, level: Level) -> list[Claim] | None:
        s, last = self.s, self.s.state.last
        w = s.writer
        if last is None or last.kind not in ("compare", "which"):
            return None
        if last.kind == "compare":
            a, b = last.subjects
            up_b = ancestry(s.kernel, b)[1:]
            common = next((c for c in ancestry(s.kernel, a)[1:] if c in up_b), None)
            pa = is_a_path(s.kernel, a, common) if common else None
            pb = is_a_path(s.kernel, b, common) if common else None
            if common is None or not pa or not pb:
                return [w.social("why_compare_none")]
            facts = [*pa, *pb]
            return [
                w.fact_claim(
                    "why_compare", facts, level, LEAD, a=w.np(a), b=w.np(b), c=w.np(common)
                )
            ]
        kind, *rest = last.payload
        if kind == "speed":
            pairs = list(zip(rest[::2], rest[1::2], strict=True))
            (best, bv), (worst, wv) = pairs[0], pairs[-1]
            facts = [
                f for c in (best, worst) for f in base_facts(s.kernel, "worst_time_complexity", c)
            ]
            if growth(bv) == growth(wv):
                return [
                    w.fact_claim(
                        "speed_why_tie", facts, level, LEAD, items=self._names([best, worst]), v=bv
                    )
                ]
            return [
                w.fact_claim(
                    "speed_why", facts, level, LEAD, a=w.np(best), av=bv, b=w.np(worst), bv=wv
                )
            ]
        winner = last.items[0] if last.items else None
        if winner is None:
            return [w.social("why_compare_none")]
        if kind == "has_property":
            return w.check_property(winner, rest[0], level)
        path = is_a_path(s.kernel, winner, rest[0])
        return w.because(path, level) if path else [w.social("why_compare_none")]

    # -- after the answer --------------------------------------------------------------
    def finish(self, hit: Intercept, analysis: Analysis, level: Level, said: list[Say]) -> None:
        s, st = self.s, self.s.state
        st.expect = s.context.expect
        if hit.handler is None:
            self._observe(analysis, level)
        if st.last is not None and st.last.turn == st.turn:
            st.last = replace(st.last, said=tuple(said))

    def _mention(self, concept: str, mention: Mention | None) -> None:
        parents = ancestry(self.s.kernel, concept)[1:2]
        text = mention.text if mention is not None else concept
        self.s.state.mention(concept, text, parents[0] if parents else "")

    def _observe(self, analysis: Analysis, level: Level) -> None:
        st = self.s.state
        if analysis.intent not in SUBJECTED or analysis.subject is None:
            return
        first = None if analysis.subject.pronoun else analysis.subject.concept
        if first is None:
            return
        self._mention(first, analysis.subject)
        if analysis.intent in REPEATABLE:
            st.remember_question(analysis)
        second = (
            analysis.obj.concept if analysis.intent is Intent.COMPARE and analysis.obj else None
        )
        if second is not None:
            self._mention(second, analysis.obj)
            st.focus, st.pair, st.enumeration = None, (first, second), (first, second)
            st.produce("compare", subjects=(first, second), analysis=analysis)
        elif analysis.intent is Intent.MEMBERS:
            items = self._members(analysis, level)
            st.enumeration = items
            st.produce("list", subjects=(first,), items=items, analysis=analysis)
        else:
            st.produce("answer", subjects=(first,), analysis=analysis)

    def _members(self, analysis: Analysis, level: Level) -> tuple[str, ...]:
        plan = make_plan(analysis)
        if plan is None:
            return ()
        facts = verify(self.s.kernel, plan).of(Aspect.MEMBERS)
        chosen = ([f for f in facts if f.base] or list(facts))[: EXPLICIT_MEMBER_CAP[level]]
        return tuple(str(f.atom.args[0]) for f in chosen)

    def describe(self) -> str:
        """The state as text, for ``:état``."""
        st = self.s.state
        snap = st.snapshot()
        code = self.s.input_pack.code

        def t(key: str, **slots: object) -> str:
            return t_in(code, key, **slots)

        none = t("state.none")
        topics = ", ".join(f"{x.concept} [{x.cls or '?'}] ({x.turn})" for x in st.topics) or none
        last = f"#{st.last.id} {st.last.kind} ({st.last.turn})" if st.last else none
        return "\n".join(
            [
                t("state.turn", n=st.turn),
                t("state.topics", items=topics),
                t("state.focus", x=st.focus or none),
                t("state.enumeration", items=", ".join(st.enumeration) or none),
                t("state.directives", items=", ".join(snap["directives"]) or none),  # type: ignore[arg-type]
                t("state.pending", items=", ".join(snap["pending"]) or none),  # type: ignore[arg-type]
                t("state.last", x=last),
            ]
        )
