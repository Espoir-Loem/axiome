"""Skeleton catalogue: sorted, triggered by diagnostics only, copy-only, bounded."""

from __future__ import annotations

import ast
import re

from axiome.code.squelettes import CATALOGUE, MAX_K, Candidat, propose

TOY = "import math\n\n\ndef area(r):\n    return math.pi * r * r\n"
DIAG = "ImportError: cannot import name 'perimeter' from 'toy' (toy.py)"


def test_catalogue_is_a_sorted_immutable_tuple() -> None:
    assert isinstance(CATALOGUE, tuple)
    ids = [s.id for s in CATALOGUE]
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)


def test_every_skeleton_has_trigger_and_reason() -> None:
    for sq in CATALOGUE:
        assert re.compile(sq.declencheur).groups >= 1
        assert sq.raison.strip()
        assert callable(sq.insere)


def test_untriggered_gives_no_candidate() -> None:
    assert propose(TOY, "AssertionError: assert 1 == 2") == ()
    assert propose(TOY, "") == ()


def test_already_defined_name_gives_no_candidate() -> None:
    assert propose(TOY, "cannot import name 'area' from 'toy'") == ()


def test_unparsable_source_gives_no_candidate() -> None:
    assert propose("def broken(:\n", DIAG) == ()


def test_at_most_k_candidates() -> None:
    assert MAX_K == 2
    assert len(propose(TOY, DIAG)) == 2
    assert len(propose(TOY, DIAG, k=1)) == 1
    assert len(propose(TOY, DIAG, k=99)) == MAX_K
    assert propose(TOY, DIAG, k=0) == ()
    many = DIAG + " cannot import name 'a' cannot import name 'b'"
    assert len(propose(TOY, many)) == MAX_K


def test_candidates_are_valid_modules_that_define_the_name() -> None:
    for cand in propose(TOY, DIAG):
        assert isinstance(cand, Candidat)
        tree = ast.parse(cand.text)
        assert cand.name == "perimeter"
        assert any(isinstance(n, ast.FunctionDef) and n.name == "perimeter" for n in tree.body)
        assert cand.text.startswith(TOY.rstrip("\n"))


def test_original_is_left_intact() -> None:
    before = TOY
    propose(before, DIAG)
    assert before == TOY
    assert all(c.text != TOY for c in propose(TOY, DIAG))


def test_deterministic() -> None:
    assert propose(TOY, DIAG) == propose(TOY, DIAG)
    assert [c.squelette for c in propose(TOY, DIAG)] == sorted(
        c.squelette for c in propose(TOY, DIAG)
    )


def test_empty_module_gets_no_leading_gap() -> None:
    (first, *_) = propose("", DIAG)
    assert first.text.startswith("def perimeter(")


def test_assertion_values_are_never_read() -> None:
    a = propose(TOY, DIAG + "\nassert perimeter(2) == 12")
    b = propose(TOY, DIAG + "\nassert perimeter(2) == 99")
    assert [c.text for c in a] == [c.text for c in b]


def test_assignments_and_classes_count_as_defined() -> None:
    src = "a = 1\nb: int = 2\n\n\nclass C:\n    pass\n"
    for name in ("a", "b", "C"):
        assert propose(src, f"cannot import name '{name}'") == ()
