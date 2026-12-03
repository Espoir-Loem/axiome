"""Reference resolution: patterns are data, the state decides what a referent means."""

from __future__ import annotations

import pytest

from axiome.dialogue.state import DialogueState, Pending
from axiome.language.lexicon import Lexicon
from axiome.language.pack import load_pack
from axiome.team import references as ref


def _setup(code: str) -> tuple[DialogueState, ref.Patterns, Lexicon, dict[str, str]]:
    pack = load_pack(code)
    return DialogueState(code), ref.patterns(code), pack.lexicon, dict(pack.languages)


def _resolve(code: str, state: DialogueState, text: str) -> ref.Reference | None:
    _, pat, lexicon, languages = _setup(code)
    return ref.resolve(text, state, pat, lexicon, languages)


def test_pick_counts_from_either_end() -> None:
    items = ["a", "b", "c"]
    assert [ref.pick(n, items) for n in (1, 2, 3, -1, 4, -4)] == ["a", "b", "c", "c", None, None]


@pytest.mark.parametrize(
    ("code", "text", "kind"),
    [
        ("fr", "réponds court", ref.SHORT_ON),
        ("en", "keep it short", ref.SHORT_ON),
        ("fr", "parle-moi en anglais", ref.LANGUAGE),
        ("en", "answer in French from now on", ref.LANGUAGE),
        ("fr", "résume ce dont on a parlé", ref.SUMMARY),
        ("en", "what have we talked about?", ref.SUMMARY),
        ("fr", "et avant ça ?", ref.BEFORE),
        ("en", "and before that?", ref.BEFORE),
        ("fr", "lequel est le plus rapide ?", ref.WHICH),
        ("en", "which one is faster?", ref.WHICH),
        ("fr", "plus court", ref.SHORTER),
        ("fr", "explique", ref.EXPLAIN),
        ("fr", "en décroissant", ref.SORT),
        ("en", "alphabetically", ref.SORT),
        ("fr", "comme tout à l'heure pour le chat", ref.AGAIN),
        ("en", "same as before", ref.AGAIN),
    ],
)
def test_message_kinds(code: str, text: str, kind: str) -> None:
    found = _resolve(code, DialogueState(code), text)
    assert found is not None and found.kind == kind


def test_a_plain_question_is_not_a_reference() -> None:
    for code, text in (("fr", "qu'est-ce qu'un chat ?"), ("en", "which are the mammals?")):
        assert _resolve(code, DialogueState(code), text) is None


def test_short_off_only_applies_while_short_is_on() -> None:
    state = DialogueState("fr")
    assert _resolve("fr", state, "détaille") is None  # "tell me more" stays a question
    state.direct("short")
    found = _resolve("fr", state, "tu peux détailler à nouveau")
    assert found is not None and found.kind == ref.SHORT_OFF


def test_ordinals_demonstratives_and_the_other_one_are_spelled_out() -> None:
    state = DialogueState("fr")
    for concept in ("quicksort", "merge_sort"):
        state.mention(concept, concept, "sorting_algorithm")
    first = _resolve("fr", state, "le premier est-il stable ?")
    assert first and first.concepts == ("quicksort",) and "tri rapide" in first.text
    last = _resolve("fr", state, "et le dernier ?")
    assert last and last.concepts == ("merge_sort",)
    that = _resolve("fr", state, "celui-là est-il stable ?")
    assert that and that.concepts == ("merge_sort",)  # the focus
    other = _resolve("fr", state, "et l'autre ?")
    assert other and other.concepts == ("quicksort",)
    assert _resolve("fr", state, "et le troisième ?") is None  # out of range


def test_a_pick_out_of_a_list_asks_what_it_is() -> None:
    state = DialogueState("fr")
    state.produce("list", subjects=("mammal",), items=("cat", "dog"))
    state.enumeration = ("cat", "dog")
    found = _resolve("fr", state, "et le deuxième ?")
    assert found and found.text.startswith("qu'est-ce que le chien")


def test_the_second_is_a_word_of_its_own_when_it_names_a_concept() -> None:
    state = DialogueState("fr")
    state.mention("cat", "chat", "mammal")
    state.mention("dog", "chien", "mammal")
    assert _resolve("fr", state, "qu'est-ce que la seconde ?") is None


def test_a_comma_after_a_referent_leaves_the_question() -> None:
    state = DialogueState("fr")
    for c in ("quicksort", "merge_sort"):
        state.mention(c, c, "sorting_algorithm")
    found = _resolve("fr", state, "et le premier, quelle est sa complexité ?")
    assert found and found.text.startswith("quelle est sa complexite")


def test_a_pronoun_after_two_subjects_at_once_is_ambiguous() -> None:
    state = DialogueState("fr")
    state.mention("cat", "chat", "mammal")
    state.mention("dog", "chien", "mammal")
    state.focus, state.pair = None, ("cat", "dog")
    found = _resolve("fr", state, "est-il un mammifère ?")
    assert found and found.kind == ref.CLARIFY and found.concepts == ("cat", "dog")
    assert _resolve("fr", state, "le chat est-il un mammifère ?") is None  # named: not ambiguous


def test_replies_to_a_question_of_axiome() -> None:
    state, pat, lexicon, _ = _setup("fr")
    pending = Pending("clarify", "est-il stable ?", ("quicksort", "merge_sort"))
    second = ref.answer("le deuxième", pending, state, pat, lexicon)
    assert second and second.concepts == ("merge_sort",)
    named = ref.answer("le tri rapide", pending, state, pat, lexicon)
    assert named and named.concepts == ("quicksort",)
    assert ref.answer("merci", pending, state, pat, lexicon) is None
    asked = Pending("which", "lequel est le plus lent ?", ("insertion_sort",), "slow")
    compared = ref.answer("avec le tri par tas", asked, state, pat, lexicon)
    assert compared and compared.concepts == ("heapsort",)


def test_criterion_reads_speed_words_in_both_languages() -> None:
    fr, en = ref.patterns("fr"), ref.patterns("en")
    assert ref.criterion("est le plus rapide", fr) == "fast"
    assert ref.criterion("la plus lente", fr) == "slow"
    assert ref.criterion("is the fastest", en) == "fast"
    assert ref.criterion("a data structure", en) == "data structure"
