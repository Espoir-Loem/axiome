"""Verified broken-to-fixed pairs by inverse mutation (RFC-0006, step 1)."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from axiome.training import codepairs

CALC = "def pos(x):\n    return x > 0\n\n\ndef unchecked(x):\n    return x + 1000\n"
LONELY = "def lonely(x):\n    return x > 0\n"
TESTS = "from toy.calc import pos\n\n\ndef test_pos():\n    assert pos(3)\n    assert not pos(-3)\n"


def make_project(root: Path) -> Path:
    (root / "src" / "toy").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "pyproject.toml").write_text('[project]\nname = "toy"\nlicense = "MIT"\n')
    (root / "src" / "toy" / "calc.py").write_text(CALC)
    (root / "src" / "toy" / "lonely.py").write_text(LONELY)
    (root / "tests" / "test_calc.py").write_text(TESTS)
    return root


@pytest.fixture(scope="module")
def pairs(tmp_path_factory: pytest.TempPathFactory) -> list[dict[str, object]]:
    return codepairs.build(make_project(tmp_path_factory.mktemp("toy")), seed=1)


def test_only_detectable_and_verified_pairs_are_kept(pairs: list[dict[str, object]]) -> None:
    assert pairs
    assert {p["path"] for p in pairs} == {"src/toy/calc.py"}  # lonely.py has no tests
    assert all(p["license"] == "MIT" for p in pairs)
    assert {p["family"] for p in pairs} <= set(codepairs.FAMILIES)
    # `x + 1000` mutants never change a test outcome: rejected.
    assert all("1000" not in str(p["broken"]) and "x - " not in str(p["broken"]) for p in pairs)
    first = pairs[0]
    assert first["family"] == "comparison" or first["family"] == "constant"
    assert len(str(first["id"])) == 64 and first["test_output"]


def test_repair_restores_the_original(pairs: list[dict[str, object]]) -> None:
    for pair in pairs:
        repair = pair["repair"]
        assert isinstance(repair, dict)
        rows = str(pair["broken"]).splitlines()
        row = rows[repair["line"] - int(str(pair["window_start"]))]
        fixed = row[: repair["start"]] + repair["replacement"] + row[repair["end"] :]
        assert fixed in CALC.splitlines()


def test_output_is_byte_identical(tmp_path: Path, pairs: list[dict[str, object]]) -> None:
    again = codepairs.build(make_project(tmp_path / "other"), seed=1)
    assert again == pairs
    one, two = tmp_path / "a.jsonl.gz", tmp_path / "b.jsonl.gz"
    codepairs.write(pairs, one)
    codepairs.write(again, two)
    assert one.read_bytes() == two.read_bytes()
    lines = gzip.decompress(one.read_bytes()).decode().splitlines()
    assert [json.loads(line) for line in lines] == pairs


def test_partitions_are_by_file() -> None:
    paths = [f"src/p/m{n}.py" for n in range(60)]
    parts = {path: codepairs.partition_of(path, 7) for path in paths}
    assert set(parts.values()) == set(codepairs.PARTITIONS)
    assert parts == {path: codepairs.partition_of(path, 7) for path in paths}
    assert parts != {path: codepairs.partition_of(path, 8) for path in paths}


def test_classify_and_invert() -> None:
    assert codepairs.classify("", "not ") == "condition_negation"
    assert codepairs.classify("not", "") == "not_removed"
    assert codepairs.classify("and", "or") == "boolean"
    assert codepairs.classify("==", "!=") == "comparison"
    assert codepairs.classify("+", "-") == "arithmetic"
    assert codepairs.classify("1", "0") == "constant"
    for mutation in codepairs.mutations("m.py", "if a and b:\n    x = 1 + 2\n"):
        assert codepairs.invert(mutation.text, mutation) == "if a and b:\n    x = 1 + 2\n"
    assert codepairs.mutations("m.py", "def (:\n") == []


def test_helpers(tmp_path: Path) -> None:
    assert codepairs.license_of(tmp_path) == "unknown"
    (tmp_path / "pyproject.toml").write_text('[project]\nlicense = {text = "BSD"}\n')
    assert codepairs.license_of(tmp_path) == "BSD"
    noisy = "E assert 1 in 0.12s\nok\nFAILED t"
    assert codepairs.condense(noisy) == ["E assert 1", "FAILED t"]


def test_main_writes_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = make_project(tmp_path / "toy")
    out = tmp_path / "out" / "pairs.jsonl.gz"
    assert codepairs.main(["--root", str(root), "--output", str(out), "--limit", "1"]) == 0
    assert "pairs: 1" in capsys.readouterr().out
    assert out.exists()
