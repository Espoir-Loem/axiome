"""Climbing the classes of an item: clades, masked classes, and which branches survive."""

from __future__ import annotations

import pytest

from axiome.core.clock import FixedClock
from axiome.kernel import Kernel
from axiome.knowledge.wikidata import Librarian, Wikidata
from tests.wikidata_fake import ITEMS, MUL, FakeWikidata

# qid: (fr, en, description, P279, P31, P171)
TAXA = {
    # "shark" is a taxon whose parent taxon is a clade, and a kind of fish for the common name
    "Q30": ("requins", "shark", "", ["Q31"], ["Q16521"], ["Q32"]),
    "Q31": ("poisson", "fish", "", [], [], []),
    "Q32": ("néosélaciens", "Neoselachii", "", [], ["Q713623"], ["Q33"]),  # instance of clade
    "Q33": ("chondrichtyens", "Chondrichthyes", "", [], ["Q16521"], ["Q40"]),
    "Q40": ("animal", "animal", "", [], [], []),
    "Q713623": ("clade", "clade", "", [], [], []),
}
# X has three classes (A, B, C), each with three more: only the first six of the next level
# are followed, and the goal sits behind the main class of C.
BRANCHES = {
    "Q50": ("xi", "xi", "", ["Q51", "Q52", "Q53"], [], []),
    "Q51": ("alpha", "alpha", "", ["Q511", "Q512", "Q513"], [], []),
    "Q52": ("beta", "beta", "", ["Q521", "Q522", "Q523"], [], []),
    "Q53": ("gamma", "gamma", "", ["Q531", "Q532", "Q533"], [], []),
    "Q531": ("gamma un", "gamma one", "", ["Q60"], [], []),
    "Q60": ("but", "goal", "", [], [], []),
}
for _a in ("Q511", "Q512", "Q513", "Q521", "Q522", "Q523", "Q532", "Q533"):
    BRANCHES[_a] = (f"dead {_a}", f"dead {_a}", "", [], [], [])


@pytest.fixture
def librarian(monkeypatch: pytest.MonkeyPatch) -> Librarian:
    for qid, row in {**TAXA, **BRANCHES}.items():
        monkeypatch.setitem(ITEMS, qid, row)
    return Librarian(Kernel.in_memory(FixedClock()), Wikidata(FakeWikidata(), interval_s=0))


def facts(lib: Librarian) -> set[str]:
    return {str(f) for f in lib.kernel.state.model.facts() if f.predicate == "is_a"}


def test_a_clade_is_placed_by_its_parent_taxon(librarian: Librarian) -> None:
    clade = librarian.wikidata.entities(["Q32"])["Q32"]
    assert clade.parents == ("Q33",)  # not "clade", the class of what it is


def test_a_class_hidden_by_the_parent_taxon_is_still_found(librarian: Librarian) -> None:
    done = librarian.connect("Q30", "Q31", "fr")  # shark -> fish, by "subclass of"
    assert done.concept == "shark" and done.end == "Q31"
    assert "is_a(shark, fish)" in facts(librarian)


def test_the_taxon_chain_is_climbed_through_a_clade(librarian: Librarian) -> None:
    done = librarian.connect("Q30", "Q40", "fr")
    assert done.concept == "shark" and done.end == "Q40"
    assert {"is_a(shark, neoselachii)", "is_a(neoselachii, chondrichthyes)"} <= facts(librarian)


def test_the_main_class_of_every_branch_is_followed_first(librarian: Librarian) -> None:
    done = librarian.connect("Q50", "Q60", "fr")  # behind the first class of the third branch
    assert done.concept == "xi" and done.end == "Q60"
    assert "is_a(gamma_one, goal)" in facts(librarian)


def test_a_goal_that_is_not_an_ancestor_is_not_reached(librarian: Librarian) -> None:
    assert librarian.connect("Q31", "Q40", "fr").concept is None  # fish -> animal: no such edge


def test_an_item_with_only_a_scientific_name_still_links_the_chain(
    librarian: Librarian, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(MUL, "Q32", "Neoselachii")  # no French or English label at all
    done = librarian.connect("Q30", "Q40", "fr")
    assert done.end == "Q40"
    assert "is_a(shark, neoselachii)" in facts(librarian)
    forms = {w.form for lang in ("fr", "en") for w in librarian.kernel.store.words(lang)}
    assert "Neoselachii" not in forms  # a name for the chain, not a word to speak
