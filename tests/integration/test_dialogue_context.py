"""Following a conversation (RFC-0007): referents, directives, refinements, ambiguity."""

from __future__ import annotations

from pathlib import Path

import pytest

from axiome.cli.main import _handle
from axiome.core.clock import FixedClock
from axiome.dialogue.session import Session
from axiome.evaluation import dialogue
from axiome.kernel import Kernel
from axiome.perception.normalize import fold


def fresh(lang: str = "fr") -> Session:
    return Session(Kernel.in_memory(FixedClock()), lang, None)


def play(lang: str, *turns: str) -> list[str]:
    session = fresh(lang)
    return [session.answer_text(t) for t in turns]


def said(answer: str, *needles: str) -> bool:
    return all(fold(n) in fold(answer) for n in needles)


def test_the_four_measured_failures_are_fixed() -> None:
    out = play(
        "fr",
        "qu'est-ce qu'un quicksort ?",
        "et le tri fusion ?",
        "lequel est le plus rapide ?",
        "pourquoi ?",
        "et avant ça ?",
    )
    assert said(out[2], "tri fusion", "O(n log n)", "tri rapide", "O(n^2)")
    assert said(out[3], "Parce que", "tri fusion", "O(n log n)", "O(n^2)")
    assert said(out[4], "tri rapide") and not said(out[4], "Je ne connais pas")
    assert not any(said(a, "pas compris") or said(a, "Pourquoi quoi") for a in out)


def test_ordinals_demonstratives_and_the_other_one() -> None:
    s = fresh()
    for q in ("qu'est-ce qu'un chat ?", "et un chien ?", "et une baleine ?"):
        s.answer_text(q)
    assert said(s.answer_text("le deuxième est-il un mammifère ?"), "Oui", "chien")
    assert said(s.answer_text("et le dernier ?"), "Oui", "baleine")
    assert said(s.answer_text("celui-là est-il un vertébré ?"), "Oui", "baleine")
    assert s.state.snapshot()["top"] == "whale"
    s2 = fresh()
    s2.answer_text("compare le chat et le manchot")
    s2.answer_text("lequel est un mammifère ?")
    assert said(s2.answer_text("et l'autre ?"), "manchot")


def test_an_ordinal_with_a_comma_keeps_the_question_and_its_pronoun() -> None:
    out = play(
        "fr",
        "le tri fusion est-il stable ?",
        "et le tri rapide ?",
        "lequel est stable ?",
        "et le premier, quelle est sa complexité ?",
    )
    assert said(out[2], "tri fusion", "stable") and said(out[2], "Je ne sais pas pour")
    assert said(out[3], "tri fusion", "O(n log n)")


def test_before_that_walks_back_through_the_subjects() -> None:
    s = fresh()
    for q in ("qu'est-ce qu'un arbre ?", "et un tas ?", "et un arbre binaire de recherche ?"):
        s.answer_text(q)
    assert said(s.answer_text("et avant ça ?"), "tas")
    assert said(s.answer_text("et avant ça ?"), "arbre")
    assert said(s.answer_text("et avant ça ?"), "rien")


def test_same_as_before_reapplies_an_earlier_kind_of_question() -> None:
    out = play(
        "fr",
        "quelle est la complexité du tri par tas ?",
        "qu'est-ce qu'une pile ?",
        "comme tout à l'heure pour le tri par insertion",
    )
    assert said(out[2], "tri par insertion", "O(n^2)")
    en = play(
        "en",
        "what is the complexity of quicksort?",
        "is a whale a mammal?",
        "same as before for heapsort",
    )
    assert said(en[2], "heapsort", "O(n log n)")


def test_which_one_compares_complexities_by_property_and_by_class() -> None:
    s = fresh()
    s.answer_text("compare le tri par tas et le tri par insertion")
    assert said(
        s.answer_text("lequel est le plus lent ?"), "tri par insertion", "plus lent", "O(n^2)"
    )
    assert said(s.answer_text("pourquoi ?"), "Parce que", "O(n log n)", "O(n^2)")
    three = fresh()
    for q in ("qu'est-ce qu'un tri rapide ?", "et le tri fusion ?", "et le tri par tas ?"):
        three.answer_text(q)
    ranking = three.answer_text("lequel est le plus rapide ?")
    assert said(ranking, "Du plus rapide au plus lent") and ranking.index("rapide (") > 0
    assert said(three.answer_text("lequel est stable ?"), "tri fusion")
    animals = fresh("en")
    animals.answer_text("compare a stack and a queue")
    assert said(animals.answer_text("which one is a data structure?"), "Both")
    assert said(animals.answer_text("why?"), "Because", "data structure")


def test_which_with_a_single_subject_asks_compared_to_what() -> None:
    s = fresh()
    s.answer_text("qu'est-ce que le tri par insertion ?")
    assert said(s.answer_text("lequel est le plus lent ?"), "avec quoi comparer")
    assert s.state.snapshot()["pending"] == ["which"]
    answer = s.answer_text("avec le tri par tas")
    assert said(answer, "tri par insertion", "O(n^2)") and s.state.snapshot()["pending"] == []


def test_a_pronoun_after_a_comparison_is_a_question_not_a_guess() -> None:
    s = fresh()
    s.answer_text("compare le chat et le chien")
    asked = s.answer_text("est-il un mammifère ?")
    assert said(asked, "chat", "chien", "?") and s.state.snapshot()["pending"] == ["clarify"]
    assert said(s.answer_text("le premier"), "Oui", "chat")
    assert s.state.snapshot()["pending"] == []
    assert said(s.answer_text("pourquoi ?"), "chat", "mammifère")


def test_refining_the_last_list_and_the_last_answer() -> None:
    s = fresh()
    assert said(s.answer_text("quels sont les mammifères ?"), "chat")
    desc = s.answer_text("en décroissant")
    assert desc.index("chien") < desc.index("chat") < desc.index("baleine")
    asc = s.answer_text("dans l'ordre alphabétique")
    assert asc.index("baleine") < asc.index("chat") < asc.index("chien")
    assert said(s.answer_text("à l'envers"), "chien")
    assert said(s.answer_text("et le deuxième ?"), "chat")
    s.answer_text("qu'est-ce qu'un tri fusion ?")
    short = s.answer_text("plus court")
    assert said(short, "algorithme de tri") and not said(short, "stable")
    assert said(s.answer_text("explique"), "stable")
    assert said(fresh().answer_text("plus court"), "pas de réponse")


def test_explaining_a_comparison_gives_its_details() -> None:
    s = fresh()
    s.answer_text("quelle est la différence entre une pile et une file ?")
    assert said(s.answer_text("plus court"), "structures")
    assert said(s.answer_text("explique"), "FIFO")


def test_standing_directives_apply_until_lifted() -> None:
    s = fresh()
    assert said(s.answer_text("qu'est-ce qu'une pile ?"), "LIFO")
    s.answer_text("réponds court")
    assert s.state.snapshot()["directives"] == ["short"]
    assert len(s.answer_text("qu'est-ce qu'un arbre ?")) < 40
    s.answer_text("parle-moi en anglais")
    assert s.state.snapshot()["directives"] == ["lang:en", "short"]
    assert said(s.answer_text("qu'est-ce qu'une pile ?"), "data structure")
    s.answer_text("reviens en français")
    assert s.state.snapshot()["directives"] == ["short"]
    s.answer_text("réponds normalement")
    assert said(s.answer_text("qu'est-ce qu'une pile ?"), "LIFO")
    assert s.state.snapshot()["directives"] == []
    en = fresh("en")
    en.answer_text("answer in French from now on")
    assert said(en.answer_text("what is a dog?"), "chien")
    en.answer_text("back to English please")
    assert said(en.answer_text("what is a dog?"), "dog", "mammal")


def test_summary_lists_the_subjects_in_order() -> None:
    s = fresh()
    assert said(s.answer_text("résume"), "encore parlé de rien")
    for q in ("qu'est-ce qu'un chat ?", "et un manchot ?", "combien font 2 + 2 ?", "et la pile ?"):
        s.answer_text(q)
    summary = s.answer_text("résume ce dont on a parlé")
    assert summary.index("chat") < summary.index("manchot") < summary.index("pile")
    en = fresh("en")
    en.answer_text("what is a whale?")
    assert said(en.answer_text("what have we talked about?"), "whale")


def test_off_topic_turns_do_not_break_the_state() -> None:
    s = fresh()
    s.answer_text("qu'est-ce qu'un tri rapide ?")
    for turn in ("bonjour", "il fait beau aujourd'hui", "combien font 6 fois 7 ?", "merci"):
        s.answer_text(turn)
    assert s.state.snapshot()["top"] == "quicksort"
    assert said(s.answer_text("et sa complexité ?"), "tri rapide", "O(n^2)")


def test_a_name_asked_by_axiome_is_answered_in_one_word_and_remembered() -> None:
    s = fresh("en")
    s.answer_text("what's my name?")
    assert s.state.snapshot()["pending"] == ["user_name"]
    assert said(s.answer_text("Sam"), "Sam") and s.state.snapshot()["pending"] == []
    s.answer_text("what is a stack?")
    assert said(s.answer_text("and my name?"), "Sam")


def test_same_conversation_same_state_same_answers() -> None:
    turns = (
        "qu'est-ce qu'un tri rapide ?",
        "et le tri fusion ?",
        "lequel est le plus rapide ?",
        "pourquoi ?",
    )
    a, b = fresh(), fresh()
    assert [a.answer_text(t) for t in turns] == [b.answer_text(t) for t in turns]
    assert a.state.snapshot() == b.state.snapshot()


def test_state_command_describes_the_state(capsys: pytest.CaptureFixture[str]) -> None:
    s = fresh()
    s.answer_text("qu'est-ce qu'un chat ?")
    for command in (":état", ":etat", ":state"):
        assert _handle(s, command, color=False)
    out = capsys.readouterr().out
    assert out.count("sujets : cat [mammal] (1)") == 3 and "focus : cat" in out
    english = fresh("en")
    english.answer_text("what is a cat?")
    _handle(english, ":state", color=False)
    assert "topics: cat [mammal] (1)" in capsys.readouterr().out


def test_the_work_bench_stays_green() -> None:
    root = Path(__file__).resolve().parents[2] / "evals" / "dialogue_work"
    report = dialogue.run(root)
    failed = [
        (o.conversation.id, [t.failures for t in o.turns if t.failures])
        for o in report.outcomes
        if not o.passed
    ]
    assert not failed, failed
