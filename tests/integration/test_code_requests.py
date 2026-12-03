"""Requests for code: understood, answered with a function checked in the sandbox."""

from __future__ import annotations

from datetime import timezone
from unittest import mock

import pytest

from axiome.code import library
from axiome.code.library import BY_ID, Verification
from axiome.core.clock import FixedClock
from axiome.core.errors import CodeError
from axiome.dialogue.events import Say
from axiome.dialogue.session import Session
from axiome.kernel import Kernel
from axiome.language.pack import load_pack
from axiome.team.analyst import Analyst, Context, Intent

NOW = "2026-03-01T09:05:00+00:00"


def session(lang: str = "fr") -> Session:
    return Session(Kernel.in_memory(FixedClock(NOW)), lang, timezone=timezone.utc)


def intent_of(lang: str, text: str) -> tuple[Intent, tuple[str, ...]]:
    analysis = Analyst(load_pack(lang)).analyze(text, Context())
    return analysis.intent, analysis.code.candidates if analysis.code else ()


FRENCH = [
    ("je veux une fonction qui trie en python", "sort_list"),
    ("écris-moi un tri en python", "sort_list"),
    ("fonction pour calculer le pgcd", "gcd"),
    ("Écris une fonction python qui inverse une chaîne", "reverse_string"),
    ("j'ai besoin d'une fonction qui calcule la factorielle", "factorial"),
    ("code-moi une recherche dichotomique", "binary_search"),
    ("donne-moi une fonction qui dit si un nombre est premier", "is_prime"),
    ("je voudrais une fonction qui trouve le plus petit élément", "minimum"),
    ("comment aplatir une liste de listes en python ?", "flatten"),
    ("une fonction qui supprime les doublons", "unique_ordered"),
    ("programme-moi une fonction qui additionne une liste", "sum_list"),
    ("implémente fibonacci", "fibonacci"),
]
ENGLISH = [
    ("how do I sort a list in python ?", "sort_list"),
    ("write me a function that computes the gcd", "gcd"),
    ("I want a function that reverses a string", "reverse_string"),
    ("can you write a python function to check for palindromes?", "is_palindrome"),
    ("write a function in python that finds the largest item", "maximum"),
    ("give me a function for the factorial", "factorial"),
    ("a function that counts occurrences in a list", "count_occurrences"),
    ("how can I flatten a nested list in python?", "flatten"),
    ("implement binary search in python", "binary_search"),
    ("I need a script that removes duplicates from a list", "unique_ordered"),
    ("create a python function to merge sorted lists", "merge_sorted"),
    ("show me how to compute the fibonacci sequence in python", "fibonacci"),
]


@pytest.mark.parametrize(("text", "entry"), FRENCH)
def test_french_phrasings_name_the_task(text: str, entry: str) -> None:
    assert intent_of("fr", text) == (Intent.WRITE_CODE, (entry,))


@pytest.mark.parametrize(("text", "entry"), ENGLISH)
def test_english_phrasings_name_the_task(text: str, entry: str) -> None:
    assert intent_of("en", text) == (Intent.WRITE_CODE, (entry,))


@pytest.mark.parametrize(
    ("lang", "text"),
    [
        ("fr", "c'est quoi un décorateur en python ?"),
        ("fr", "explique-moi la fonction exponentielle"),
        ("fr", "c'est quoi le tri fusion ?"),
        ("fr", "comment fonctionne le tri rapide ?"),
        ("en", "what is a python decorator?"),
        ("en", "how does quicksort work?"),
        ("en", "what is the function of the heart?"),
    ],
)
def test_questions_about_notions_are_not_code_requests(lang: str, text: str) -> None:
    assert intent_of(lang, text)[0] is not Intent.WRITE_CODE


def test_the_maintainers_exact_request() -> None:
    answer = session().answer_text("je veux une fonction qui trie en python")
    code = BY_ID["sort_list"].code("fr")
    assert answer.startswith("Voici une fonction Python : **tri de liste**.")
    assert f"```python\n{code}```" in answer
    assert answer.endswith("Vérifié : 216 tests passés dans le bac à sable.")
    assert "pas encore" not in answer


def test_english_answer_is_in_english() -> None:
    answer = session("en").answer_text("how do I sort a list in python ?")
    assert answer.startswith("Here is a Python function: **list sort**.")
    assert "Verified: 216 tests passed in the sandbox." in answer
    assert '"""Return a new list' in answer


def test_the_answer_is_byte_for_byte_deterministic() -> None:
    first = [session().answer_text("fonction pour calculer le pgcd") for _ in range(3)]
    assert len(set(first)) == 1
    assert first[0].encode() == session().answer_text("fonction pour calculer le pgcd").encode()


def test_the_code_block_is_not_rewritten_by_the_style_gate() -> None:
    events = list(session().respond("écris une fonction qui inverse une chaîne"))
    block = next(e for e in events if isinstance(e, Say) and e.role == "code")
    assert block.text == f"```python\n{BY_ID['reverse_string'].code('fr')}```"


def test_an_unknown_task_is_said_honestly_with_the_catalog() -> None:
    answer = session().answer_text("écris une fonction qui convertit des euros en dollars")
    assert answer.startswith("Je ne sais pas écrire cette fonction. Voici ce que je sais écrire : ")
    assert "```" not in answer
    assert "tri de liste" in answer
    assert (
        session("en")
        .answer_text("write a function that parses a csv file")
        .startswith("I can't write that function.")
    )


@pytest.mark.parametrize(
    ("lang", "text", "expected"),
    [
        (
            "fr",
            "écris une fonction en java qui trie",
            "Je n'écris que du Python pour l'instant, pas du Java.",
        ),
        ("fr", "écris une fonction en c++ qui trie", "pas du C++."),
        (
            "en",
            "write a function in javascript that sorts",
            "I only write Python for now, not JavaScript.",
        ),
        ("en", "how do I sort a list in rust ?", "not Rust."),
    ],
)
def test_other_languages_are_refused(lang: str, text: str, expected: str) -> None:
    answer = session(lang).answer_text(text)
    assert expected in answer
    assert "```" not in answer


def test_an_ambiguous_request_asks_which_function() -> None:
    answer = session().answer_text("écris une fonction qui fusionne et trie")
    assert answer == (
        "Ta demande peut désigner plusieurs fonctions : fusion de deux listes triées "
        "et tri de liste. Laquelle veux-tu ?"
    )


def test_a_whole_program_is_said_to_be_out_of_reach() -> None:
    answer = session().answer_text("programme-moi un script qui trie une liste")
    assert answer.startswith("Je n'écris pas encore de programme complet, seulement des fonctions.")
    assert "def sort_list(" in answer


def test_without_a_sandbox_the_code_is_flagged_not_verified() -> None:
    gone = Verification(False, 0, False)
    with mock.patch("axiome.dialogue.session.run_properties", return_value=gone):
        events = list(session().respond("écris une fonction qui inverse une chaîne"))
    says = [e for e in events if isinstance(e, Say)]
    assert says[-1].text.startswith("Non vérifié : le bac à sable n'est pas disponible")
    assert says[-1].status is not None and says[-1].status.name == "UNVERIFIED"
    assert any(e.role == "code" for e in says)


def test_a_missing_sandbox_directory_degrades_the_same_way() -> None:
    boom = CodeError("code.not_a_directory", path="x")
    with mock.patch.object(library, "run", side_effect=boom):
        answer = session("en").answer_text("write a function to reverse a string")
    assert "Not verified" in answer
    assert "def reverse_string(" in answer


def test_a_function_failing_its_tests_is_withheld() -> None:
    failed = Verification(True, 0, False, "FAIL ([1, 0],)")
    with mock.patch("axiome.dialogue.session.run_properties", return_value=failed):
        answer = session().answer_text("écris une fonction qui trie une liste")
    assert "Je ne donne pas cette fonction" in answer
    assert "```" not in answer
    assert "FAIL ([1, 0],)" in answer


def test_conversation_keeps_working_around_a_code_request() -> None:
    s = session()
    assert s.answer_text("salut").startswith("Bonjour")
    assert "def gcd(" in s.answer_text("fonction pour calculer le pgcd")
    assert s.answer_text("merci").startswith("Avec plaisir")


@pytest.mark.parametrize(
    "text",
    [
        "j'aimerais une fonction qui calcule la factorielle d'un nombre",
        "j’aimerais une fonction qui calcule la factorielle d’un nombre",
        "je voudrais une fonction qui calcule la factorielle",
        "j'ai envie d'une fonction qui calcule la factorielle",
        "j’aurais envie d’une fonction qui calcule la factorielle",
    ],
)
def test_elided_wishes_are_understood(text: str) -> None:
    assert intent_of("fr", text) == (Intent.WRITE_CODE, ("factorial",))


def test_english_merge_of_sorted_lists_gives_the_merge_function() -> None:
    answer = session("en").answer_text("I want a function that merges two sorted lists")
    assert answer.startswith("Here is a Python function: **merge of two sorted lists**.")
    assert "def merge_sorted(" in answer
