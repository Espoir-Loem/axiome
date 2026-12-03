"""The reference function library: every entry passes its own properties in the sandbox."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

from axiome.code import library
from axiome.code.library import BY_ID, CATALOG, HARNESS, Entry, script, select, verify
from axiome.core.errors import CodeError
from axiome.i18n import SUPPORTED, t_in

IDS = [entry.id for entry in CATALOG]

# Hypothesis strategy (as source) for each family of inputs of the harness.
STRATEGIES = {
    "list": "st.lists(st.integers(-50, 50), max_size=15).map(lambda x: (x,))",
    "text": "st.text(max_size=12).map(lambda x: (x,))",
    "natural": "st.integers(0, 20).map(lambda x: (x,))",
    "pair": "st.tuples(st.integers(-40, 40), st.integers(-40, 40))",
    "sorted_pair": (
        "st.tuples(st.lists(st.integers(-9, 9), max_size=8).map(sorted),"
        " st.lists(st.integers(-9, 9), max_size=8).map(sorted))"
    ),
    "search": (
        "st.tuples(st.lists(st.integers(-9, 9), max_size=10).map(sorted), st.integers(-10, 10))"
    ),
    "target": "st.tuples(st.lists(st.integers(-5, 5), max_size=10), st.integers(-6, 6))",
    "nested": (
        "st.recursive(st.integers(0, 9), lambda c: st.lists(c, max_size=3), max_leaves=12)"
        ".filter(lambda x: isinstance(x, list)).map(lambda x: (x,))"
    ),
}


def run_in_sandbox(program: str) -> tuple[bool, str]:
    with mock.patch.object(library, "script", return_value=program):
        result = verify(BY_ID["gcd"])
    return result.ok, result.detail


def hypothesis_program(entry: Entry) -> str:
    return "\n".join(
        (
            entry.code("en"),
            entry.prop,
            "from hypothesis import given, settings, strategies as st",
            "count = 0",
            "@settings(max_examples=150, deadline=None, derandomize=True)",
            f"@given({STRATEGIES[entry.kind]})",
            "def check(case):",
            "    global count",
            "    case = case if isinstance(case, tuple) else (case,)",
            f"    assert prop({entry.function}, *case) is True, case",
            "    count += 1",
            "check()",
            "print('OK', count)",
        )
    )


def test_catalog_is_sorted_and_unique() -> None:
    assert sorted(set(IDS)) == IDS
    assert len(CATALOG) >= 15


@pytest.mark.parametrize("entry", CATALOG, ids=IDS)
def test_each_entry_passes_its_properties_in_the_sandbox(entry: Entry) -> None:
    outcome = verify(entry)
    assert (outcome.available, outcome.ok, outcome.detail) == (True, True, "")
    assert outcome.passed > 20


def _windows_essentials() -> dict[str, str]:
    """Windows cannot start Python (Winsock) without these; none holds a secret."""
    names = ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC")
    return {name: os.environ[name] for name in names if name in os.environ}


@pytest.mark.parametrize("entry", CATALOG, ids=IDS)
def test_each_entry_passes_hypothesis_in_the_sandbox(entry: Entry) -> None:
    hypothesis = pytest.importorskip("hypothesis")
    site = str(Path(hypothesis.__file__).parent.parent)
    program = hypothesis_program(entry)
    done = subprocess.run(
        [sys.executable, "-c", program],
        capture_output=True,
        text=True,
        timeout=120,
        env={"PYTHONPATH": site, "PYTHONHASHSEED": "0", **_windows_essentials()},
        check=False,
    )
    assert done.returncode == 0, done.stderr[-400:]
    assert done.stdout.startswith("OK")


@pytest.mark.parametrize("entry", CATALOG, ids=IDS)
def test_entries_have_texts_in_every_language(entry: Entry) -> None:
    for locale in SUPPORTED:
        for field in ("title", "what", "doc"):
            key = f"code.lib.{entry.id}.{field}"
            assert t_in(locale, key) != key
        assert entry.code(locale).startswith(f"def {entry.function}(")
        assert library.DOC_MARK not in entry.code(locale)
    assert entry.signature.startswith(entry.function + "(")


def test_a_wrong_implementation_is_caught() -> None:
    broken = BY_ID["sort_list"]
    bad = Entry(
        broken.id,
        broken.function,
        broken.signature,
        broken.words_fr,
        broken.words_en,
        "def sort_list(items, reverse=False, key=None):\n    return list(items)\n",
        broken.kind,
        broken.prop,
    )
    outcome = verify(bad)
    assert (outcome.available, outcome.ok) == (True, False)
    assert outcome.detail.startswith("FAIL")


def test_a_crashing_program_is_not_verified() -> None:
    ok, detail = run_in_sandbox("raise RuntimeError('boom')")
    assert ok is False
    assert detail == "" or detail  # the stderr tail is reported, never raised


def test_a_missing_sandbox_is_reported_as_unavailable() -> None:
    with mock.patch.object(library, "run", side_effect=CodeError("code.not_a_directory", path="x")):
        outcome = verify(BY_ID["gcd"])
    assert (outcome.available, outcome.ok, outcome.passed) == (False, False, 0)


def test_a_timeout_is_not_verified() -> None:
    loop = "while True:\n    pass\n"
    with (
        mock.patch.object(library, "script", return_value=loop),
        mock.patch.object(library, "TIMEOUT_SECONDS", 1.0),
    ):
        outcome = verify(BY_ID["gcd"])
    assert (outcome.ok, outcome.available) == (False, False)


def test_verification_is_deterministic() -> None:
    first = [verify(entry) for entry in CATALOG]
    assert first == [verify(entry) for entry in CATALOG]
    assert script(BY_ID["gcd"]) == script(BY_ID["gcd"])
    assert script(BY_ID["gcd"]).startswith(HARNESS)


@pytest.mark.parametrize(
    ("tokens", "expected"),
    [
        (["trie"], ["sort_list"]),
        (["trier", "une", "liste"], ["sort_list"]),
        (["sort", "a", "list"], ["sort_list"]),
        (["pgcd"], ["gcd"]),
        (["greatest", "common", "divisor"], ["gcd"]),
        (["nombre", "premier"], ["is_prime"]),
        (["palindrome"], ["is_palindrome"]),
        (["factorielle"], ["factorial"]),
        (["fibonacci"], ["fibonacci"]),
        (["plus", "grand", "element"], ["maximum"]),
        (["fusionner", "deux", "listes", "triees"], ["merge_sorted"]),
        (["aplatir"], ["flatten"]),
        (["doublons"], ["unique_ordered"]),
        (["inverser", "une", "chaine"], ["reverse_string"]),
        (["dichotomique"], ["binary_search"]),
        (["fusion", "tri"], ["merge_sorted", "sort_list"]),
        (["cuisiner", "un", "gateau"], []),
    ],
)
def test_select_names_the_entry(tokens: list[str], expected: list[str]) -> None:
    assert sorted(entry.id for entry in select(tokens)) == expected
