from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiome.core.errors import InterpreterError
from axiome.interpret import CachedInterpreter, Directive, interpret_or_none, parse_directive
from axiome.interpret.interpreter import fingerprint, record

INTENTS = {"write_code", "definition", "greeting"}
GOOD = '{"intent": "write_code", "params": {"topic": "sum"}, "language": "fr", "confidence": 0.9}'


def test_a_valid_directive_is_read_even_inside_prose() -> None:
    directive = parse_directive(f"Voici : {GOOD} fin.", INTENTS)
    assert directive == Directive("write_code", {"topic": "sum"}, "fr", 0.9)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "pas de json",
        '{"intent": "write_code"}',  # missing keys
        GOOD.replace('"confidence": 0.9', '"confidence": 0.9, "extra": 1'),  # extra key
        GOOD.replace("write_code", "format_disk"),  # unknown intent
        GOOD.replace("0.9", "1.5"),  # out of range
        GOOD.replace("0.9", "true"),  # a bool is not a number
        GOOD.replace('"fr"', '"francais"'),  # not a language code
        GOOD.replace('{"topic": "sum"}', '{"topic": {"a": 1}}'),  # nested value
        GOOD.replace('{"topic": "sum"}', '{"not an identifier": "x"}'),
        GOOD.replace('{"topic": "sum"}', '{"t": 1.5}'),  # float parameter
        GOOD.replace('"sum"', '"' + "x" * 201 + '"'),  # oversized value
        "x" * 5000,
    ],
)
def test_anything_outside_the_closed_schema_is_refused(text: str) -> None:
    with pytest.raises(InterpreterError):
        parse_directive(text, INTENTS)


class Counting:
    name = "fake-v1"

    def __init__(self, answer: str = GOOD) -> None:
        self.answer = answer
        self.calls = 0

    def interpret(self, text: str) -> Directive:
        self.calls += 1
        return parse_directive(self.answer, INTENTS)


def test_the_same_sentence_costs_one_call(tmp_path: Path) -> None:
    inner = Counting()
    cached = CachedInterpreter(inner, tmp_path / "cache", INTENTS)
    first = cached.interpret("Écris une fonction")
    again = cached.interpret("  écris   UNE fonction ")  # same sentence once normalised
    assert first == again
    assert inner.calls == 1


def test_another_provider_never_reads_these_answers(tmp_path: Path) -> None:
    a, b = Counting(), Counting()
    b.name = "fake-v2"
    CachedInterpreter(a, tmp_path, INTENTS).interpret("x")
    CachedInterpreter(b, tmp_path, INTENTS).interpret("x")
    assert (a.calls, b.calls) == (1, 1)


def test_a_forged_or_corrupt_entry_is_ignored(tmp_path: Path) -> None:
    inner = Counting()
    cached = CachedInterpreter(inner, tmp_path, INTENTS)
    cached.interpret("x")
    (entry,) = tmp_path.glob("*.json")
    forged = {
        "key": entry.stem,
        "directive": {"intent": "format_disk", "params": {}, "language": "fr", "confidence": 1},
    }
    for content in (json.dumps(forged), "not json", json.dumps({"key": "other"})):
        entry.write_text(content, encoding="utf-8")
        assert cached.interpret("x").intent == "write_code"
    assert inner.calls == 4


def test_a_refusal_falls_back_and_is_journaled_without_the_text(tmp_path: Path) -> None:
    journal = tmp_path / "sent.jsonl"
    bad = Counting("pas de json")
    assert interpret_or_none(bad, "mon secret", journal) is None
    good = Counting()
    assert interpret_or_none(good, "mon secret", journal) is not None
    lines = journal.read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["outcome"] for line in lines] == ["refused", "ok"]
    assert "secret" not in journal.read_text(encoding="utf-8")
    assert json.loads(lines[0])["size"] == len("mon secret")


def test_a_bug_in_an_interpreter_is_not_swallowed() -> None:
    class Broken:
        name = "broken"

        def interpret(self, text: str) -> Directive:
            raise RuntimeError("bug")

    with pytest.raises(RuntimeError):
        interpret_or_none(Broken(), "x")


def test_fingerprint_is_stable_and_provider_specific() -> None:
    assert fingerprint("a", "É") == fingerprint("a", "é")  # NFC
    assert fingerprint("a", "x") != fingerprint("b", "x")


def test_record_survives_an_unwritable_journal(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("", encoding="utf-8")
    record(blocker / "sub" / "j.jsonl", "p", "t", "ok")  # parent is a file: no crash
