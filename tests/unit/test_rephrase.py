"""Rephrasing: politeness, tags, typos and missing marks never change the question."""

from __future__ import annotations

import pytest

from axiome.core.clock import FixedClock
from axiome.dialogue.events import Thinking
from axiome.dialogue.layout import render
from axiome.dialogue.session import Session
from axiome.kernel import Kernel
from axiome.language.pack import load_pack
from axiome.perception.normalize import fold, squash
from axiome.team.analyst import Analyst, Context, Intent


@pytest.fixture(scope="module")
def fr() -> Analyst:
    return Analyst(load_pack("fr"))


@pytest.fixture(scope="module")
def en() -> Analyst:
    return Analyst(load_pack("en"))


def intent_of(analyst: Analyst, text: str) -> Intent:
    return analyst.analyze(text, Context()).intent


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("un chat, c'est un mammifère ?", Intent.CHECK_IS_A),
        ("dis-moi si le pingouin est un oiseau", Intent.CHECK_IS_A),
        ("la baleine est un poisson, non ?", Intent.CHECK_IS_A),
        ("quicksort, c'est un tri ?", Intent.CHECK_IS_A),
        ("peux-tu me dire ce qu'est une pile ?", Intent.DEFINITION),
        ("quelle différence entre une pile et une file ?", Intent.COMPARE),
        ("quelle diference entre une pile et une file", Intent.COMPARE),
        ("en quelle unité mesure-t-on la longueur ?", Intent.UNIT),
        ("heapsort est il stable", Intent.CHECK_PROPERTY),
        ("quicksort stable ??", Intent.CHECK_PROPERTY),
        ("à quoi sert le patron singleton ?", Intent.USE),
        ("kel est la complexite du tri rapide", Intent.COMPLEXITY),
        ("quel est la complexitée du tri rapide ?", Intent.COMPLEXITY),
        ("écris une fonction python qui inverse une chaîne", Intent.CODE_REQUEST),
    ],
)
def test_french_questions_survive_rephrasing(fr: Analyst, text: str, intent: Intent) -> None:
    assert intent_of(fr, text) is intent


@pytest.mark.parametrize(
    ("text", "intent"),
    [
        ("tell me if a bird is a mammal", Intent.CHECK_IS_A),
        ("is a bird a mammal, right?", Intent.CHECK_IS_A),
        ("please what is a stack", Intent.DEFINITION),
        ("what is a stack used for?", Intent.USE),
    ],
)
def test_english_questions_survive_rephrasing(en: Analyst, text: str, intent: Intent) -> None:
    assert intent_of(en, text) is intent


def test_a_question_is_never_taken_for_a_statement(fr: Analyst) -> None:
    assert intent_of(fr, "dis-moi si le pingouin est un oiseau") is not Intent.TEACH_IS_A
    assert intent_of(fr, "le pingouin est un oiseau") is Intent.TEACH_IS_A


@pytest.mark.parametrize(
    ("text", "expression"),
    [
        ("quel est le double de 21 ?", "21 * 2"),
        ("la moitié de 9", "9 / 2"),
        ("le carré de 5", "5 ^ 2"),
    ],
)
def test_spoken_arithmetic_is_rewritten(fr: Analyst, text: str, expression: str) -> None:
    assert fr.arithmetic(squash(fold(text))) == expression


@pytest.mark.parametrize(
    "text",
    [
        "écris une fonction",
        "commente ce code",
        "commenter",
        "combine",
        "un objet complexe",
        "une valeur différente",
        "une propriété mesurable",
        "un exemple",
    ],
)
def test_real_words_are_never_rewritten_into_cue_words(fr: Analyst, text: str) -> None:
    assert fr.rephraser.apply(text, fold(text)) == (text, fold(text))
    subject = fr.analyze(text, Context()).subject
    assert subject is None or subject.text in text


def test_typo_correction_is_a_second_reading_only(fr: Analyst) -> None:
    text = "quelle diference entre une pile et une file"
    assert "diference" in fr.rephraser.apply(text, fold(text))[1]
    assert "quelle difference" in fr.rephraser.apply(text, fold(text), fuzzy=True)[1]
    assert fr.analyze("combine", Context()).intent is Intent.DEFINITION


def test_orig_and_folded_stay_aligned(fr: Analyst) -> None:
    orig, folded = fr.rephraser.apply(
        "Kel est la Complexité, non ?", "kel est la complexite, non ?"
    )
    assert len(orig) == len(folded)
    assert folded == "quelle est la complexite?"


def test_similar_matches_inflection_filler_and_head_noun(fr: Analyst) -> None:
    lexicon = fr.pack.lexicon
    assert lexicon.similar("patron structurel") == ("structural_pattern",)
    assert lexicon.similar("patron singleton") == ("singleton",)
    assert lexicon.similar("xyzzy") == ()
    assert lexicon.similar("") == ()


def test_use_answers_from_the_lexicon_or_falls_back_to_a_definition() -> None:

    session = Session(Kernel.in_memory(FixedClock("2026-11-11T09:30:00+00:00")), "fr", None)

    def say(text: str) -> str:
        return render(e for e in session.respond(text) if not isinstance(e, Thinking))

    assert "sert à" in say("à quoi sert le singleton ?")
    assert "mammifère" in say("à quoi sert le chat ?")
