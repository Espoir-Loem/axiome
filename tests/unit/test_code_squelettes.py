"""Skeleton catalogue: sorted, triggered by diagnostics only, copy-only, bounded."""

from __future__ import annotations

import ast
import re

import pytest

from axiome.code.squelettes import CATALOGUE, MAX_K, Candidat, propose

TOY = "import math\n\n\ndef area(r):\n    return math.pi * r * r\n"
DIAG = "ImportError: cannot import name 'perimeter' from 'toy' (toy.py)"
BODIES = {
    "    return args[0] if args else None",
    "    return len(args[0]) if args else 0",
}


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
    many = DIAG + " cannot import name 'a' from 'toy' cannot import name 'b' from 'toy'"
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


def test_assertion_values_are_never_read_and_bodies_are_closed() -> None:
    variants = (
        "assert perimeter(2) == 12",
        "assert 12 == perimeter(2)",
        "assert perimeter(2) == 99\n +  where 99 = len('x')",
        "E  assert None == 12\nE   +  where 12 = perimeter(2)",
    )
    reference = [c.text for c in propose(TOY, DIAG)]
    for extra in variants:
        got = propose(TOY, DIAG + "\n" + extra)
        assert [c.text for c in got] == reference
        for cand in got:
            assert cand.text.splitlines()[-1] in BODIES


@pytest.mark.parametrize(
    "src",
    [
        "a = 1\n",
        "a: int = 2\n",
        "class a:\n    pass\n",
        "import a\n",
        "import a.c\n",
        "import x.y as a\n",
        "from m import a\n",
        "from m import z as a\n",
        "x, (a, y) = 1, (2, 3)\n",
        "try:\n    def a():\n        pass\nexcept ImportError:\n    pass\n",
        "if True:\n    a = 1\n",
    ],
)
def test_every_binding_form_counts_as_defined(src: str) -> None:
    assert propose(src, "cannot import name 'a' from 'toy'") == ()


def test_fair_order_names_then_skeletons() -> None:
    diag = "cannot import name 'b' from 'toy' cannot import name 'a' from 'toy' (x) 'a' from 'toy'"
    got = propose(TOY, diag)
    assert [(c.name, c.squelette) for c in got] == [
        ("a", "definition_locale_identite"),
        ("a", "definition_locale_longueur"),
    ]


def test_trigger_requires_pytest_format_and_known_module() -> None:
    assert propose(TOY, "cannot import name 'perimeter'") == ()
    assert propose(TOY, DIAG, module="other") == ()
    assert len(propose(TOY, DIAG, module="toy")) == MAX_K
    other = "cannot import name 'q' from 'other' " + DIAG
    assert {c.name for c in propose(TOY, other, module="toy")} == {"perimeter"}


def test_crlf_is_preserved() -> None:
    src = TOY.replace("\n", "\r\n")
    for cand in propose(src, DIAG):
        assert cand.text.startswith(src.rstrip("\r\n"))
        assert "\r\n" in cand.text
        assert cand.text.replace("\r\n", "").count("\n") == 0
        assert cand.text.count("\r\n") == cand.text.count("\n")


def test_unicode_separator_in_a_string_is_untouched() -> None:
    src = 'NOTE = "a\u2028b\x0bc"\n# keep me\n'
    for cand in propose(src, DIAG):
        assert cand.text.startswith(src.rstrip("\n"))
        assert "\u2028" in cand.text
        assert "# keep me" in cand.text
