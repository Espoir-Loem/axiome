"""The dialogue state: bounded topics, referents, directives and the snapshot contract."""

from __future__ import annotations

from axiome.dialogue.state import MAX_TOPICS, SHORT, DialogueState, Pending


def _state() -> DialogueState:
    return DialogueState("fr")


def test_snapshot_shape_is_the_bench_contract() -> None:
    state = _state()
    assert state.snapshot() == {
        "turn": 0,
        "top": "",
        "topics": [],
        "enumeration": [],
        "directives": [],
        "pending": [],
        "last": "",
    }
    state.mention("quicksort", "tri rapide", "sorting_algorithm")
    state.direct(SHORT)
    state.direct("lang", "en")
    state.pending = Pending("clarify", "est-il stable ?", ("a", "b"))
    state.expect = "user_name"
    snap = state.snapshot()
    assert snap["top"] == "quicksort" and snap["topics"] == ["quicksort"]
    assert snap["directives"] == ["lang:en", "short"]  # sorted, "name:value"
    assert snap["pending"] == ["clarify", "user_name"]


def test_topics_keep_the_order_of_first_appearance_and_are_bounded() -> None:
    state = _state()
    for i in range(MAX_TOPICS + 3):
        state.turn = i
        state.mention(f"c{i}", f"c{i}", "")
    assert len(state.topics) == MAX_TOPICS
    assert state.concepts()[0] == "c3" and state.concepts()[-1] == f"c{MAX_TOPICS + 2}"
    state.mention("c5", "c5", "")  # mentioned again: focus moves, order does not
    assert state.focus == "c5" and state.concepts()[2] == "c5"


def test_referents_prefer_the_enumeration_then_the_class_of_the_focus() -> None:
    state = _state()
    state.mention("cat", "chat", "mammal")
    state.mention("stack", "pile", "data_structure")
    state.mention("dog", "chien", "mammal")
    assert state.referents() == ["cat", "dog"]  # same class as the focus
    state.enumeration = ("whale", "dog", "cat")
    assert state.referents() == ["whale", "dog", "cat"]
    state.mention("tree", "arbre", "graph")  # a subject outside the enumeration ends it
    assert not state.enumeration


def test_before_is_the_subject_preceding_the_focus() -> None:
    state = _state()
    assert state.before() is None
    for c in ("a", "b", "c"):
        state.mention(c, c, "")
    assert state.before() == "b"
    state.focus_on("a")
    assert state.before() is None


def test_a_directive_back_to_the_user_language_is_a_lifting() -> None:
    state = _state()
    state.direct("lang", "en")
    assert state.voice == "en"
    state.direct("lang", "fr")
    assert state.voice == "fr" and state.snapshot()["directives"] == []
    state.direct(SHORT)
    assert state.short
    state.lift(SHORT)
    assert not state.short


def test_productions_get_increasing_identifiers() -> None:
    state = _state()
    first = state.produce("answer", subjects=("cat",))
    second = state.produce("list", items=("a", "b"))
    assert (first.id, second.id) == (1, 2) and state.last is second
    refined = state.refine(items=("b", "a"))
    assert refined.id == 3 and refined.kind == "list" and refined.items == ("b", "a")
