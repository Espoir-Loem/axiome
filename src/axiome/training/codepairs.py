"""Verified "broken code -> repair edit" pairs by inverse mutation (RFC-0006, step 1).

For each source file of a target repository whose targeted tests pass, every
mutation that ``axiome.code.generate`` knows how to invert is applied, one family
at a time, positions sorted. The sandbox runs the tests: a pair is kept ONLY if
they fail on the mutant (the defect is detectable) and pass again after the
inverse edit (verified, never assumed). The output is deterministic: sorted
order, no clock, no randomness, byte-identical reproducible ``.jsonl.gz``.
``seed`` only salts the train/validation/test hash; a file never straddles two
partitions.
"""

from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import json
import re
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axiome.code.generate import _apply, _Edit, _node_edits
from axiome.code.sandbox import SandboxLimits, run_tests
from axiome.code.source import read_repository

PARTITIONS = ("train", "validation", "test")
FAMILIES = (
    "constant",
    "comparison",
    "arithmetic",
    "boolean",
    "not_removed",
    "condition_negation",
)
WINDOW = 2
OUTPUT_LINES = 8
DEFAULT_BUDGET = 40
_COMPARISON = frozenset({"==", "!=", "<", ">", "<=", ">=", "in", "not in", "is", "is not"})
_ARITHMETIC = frozenset({"+", "-", "*", "/", "//", "%"})
_LICENSE = re.compile(r'^license\s*=\s*(?:\{\s*(?:text|file)\s*=\s*)?"([^"]+)"', re.M)
_NOISE = re.compile(r"\bin \d+(\.\d+)?s\b|/\S*axiome-sandbox-\w+/tree/?")


@dataclass(frozen=True, slots=True)
class _Mutation:
    family: str
    line: int
    start: int
    old: str
    new: str
    text: str


def classify(old: str, new: str) -> str:
    """Name the mutation family of the replacement ``old -> new``."""
    if old == "" and new == "not ":
        return "condition_negation"
    if new == "" and old.strip() == "not":
        return "not_removed"
    if old in ("and", "or"):
        return "boolean"
    if old in _COMPARISON:
        return "comparison"
    if old in _ARITHMETIC:
        return "arithmetic"
    return "constant"


def mutations(path: str, text: str) -> list[_Mutation]:
    """Every invertible mutation of ``text``, grouped by family then position."""
    try:
        tree = ast.parse(text, filename=path)
    except SyntaxError:
        return []
    lines = text.splitlines()
    newline = "\n" if text.endswith("\n") else ""
    edits: list[_Edit] = []
    for node in ast.walk(tree):
        edits.extend(_node_edits(lines, node))
    edits.sort(key=lambda e: (e.lineno, e.start, e.end, e.replacement))
    found: list[_Mutation] = []
    seen = {text}
    for edit in edits:
        mutated = _apply(lines, edit, newline)
        if mutated in seen:
            continue
        seen.add(mutated)
        old = lines[edit.lineno - 1][edit.start : edit.end]
        family = classify(old, edit.replacement)
        found.append(_Mutation(family, edit.lineno, edit.start, old, edit.replacement, mutated))
    return sorted(found, key=lambda m: (FAMILIES.index(m.family), m.line, m.start, m.new))


def invert(mutant: str, mutation: _Mutation) -> str:
    """Apply the repair edit: put ``old`` back over the replacement."""
    lines = mutant.splitlines()
    row = lines[mutation.line - 1]
    end = mutation.start + len(mutation.new)
    lines[mutation.line - 1] = f"{row[: mutation.start]}{mutation.old}{row[end:]}"
    return "\n".join(lines) + ("\n" if mutant.endswith("\n") else "")


def condense(output: str) -> list[str]:
    """First informative lines of a failing run, stripped of timings and temp paths."""
    keep = [
        _NOISE.sub("", line).rstrip()
        for line in output.splitlines()
        if line.startswith(("E ", "FAILED", "ERROR")) or "Error" in line
    ]
    return keep[:OUTPUT_LINES]


def partition_of(path: str, seed: int) -> str:
    """Partition by file: a pure function of (seed, path)."""
    bucket = int.from_bytes(hashlib.sha256(f"{seed}:{path}".encode()).digest()[:4], "big") % 10
    return PARTITIONS[0 if bucket < 8 else (1 if bucket == 8 else 2)]


def license_of(root: Path) -> str:
    """The license declared in ``pyproject.toml`` (3.10 has no tomllib), or ``unknown``."""
    try:
        text = (root / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        return "unknown"
    match = _LICENSE.search(text)
    return match.group(1) if match else "unknown"


def tests_for(root: Path, path: str) -> tuple[str, ...]:
    """Test files that mention the module of ``path`` (empty: file ignored)."""
    stem = Path(path).stem
    pattern = re.compile(rf"\b{re.escape(stem)}\b")
    found = [
        str(test.relative_to(root))
        for test in sorted((root / "tests").rglob("test_*.py"))
        if pattern.search(test.read_text(encoding="utf-8", errors="replace"))
    ]
    return tuple(found)


def build(
    root: Path,
    *,
    files: Sequence[str] = (),
    limit: int = 0,
    seed: int = 0,
    budget: int = DEFAULT_BUDGET,
    limits: SandboxLimits | None = None,
) -> list[dict[str, Any]]:
    """Return the verified pairs, in a fixed order (``limit`` 0: no cap)."""
    licence = license_of(root)
    pairs: list[dict[str, Any]] = []
    sources = sorted(
        s.path
        for s in read_repository(root)
        if s.path.startswith("src/") and (not files or s.path in files)
    )
    for path in sources:
        targets = tests_for(root, path)
        if not targets or (limit and len(pairs) >= limit):
            continue
        original = (root / path).read_text(encoding="utf-8")
        if not run_tests(root, ("-x", *targets), limits).passed:
            continue
        runs = 0
        for mutation in mutations(path, original):
            if runs >= budget or (limit and len(pairs) >= limit):
                break
            runs += 1
            fixed = invert(mutation.text, mutation)
            if fixed != original:
                continue
            broken = run_tests(root, ("-x", *targets), limits, overlay={path: mutation.text})
            if broken.passed or broken.timed_out:
                continue
            if not run_tests(root, ("-x", *targets), limits, overlay={path: fixed}).passed:
                continue
            pairs.append(_record(path, mutation, licence, partition_of(path, seed), broken))
    return pairs


def _record(path: str, m: _Mutation, licence: str, partition: str, broken: Any) -> dict[str, Any]:
    rows = m.text.splitlines()
    low = max(0, m.line - 1 - WINDOW)
    body: dict[str, Any] = {
        "path": path,
        "family": m.family,
        "line": m.line,
        "broken": "\n".join(rows[low : m.line + WINDOW]),
        "window_start": low + 1,
        "repair": {
            "op": "replace",
            "line": m.line,
            "start": m.start,
            "end": m.start + len(m.new),
            "replacement": m.old,
        },
        "test_output": condense(broken.stdout + "\n" + broken.stderr),
        "license": licence,
        "partition": partition,
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return {"id": digest, **body}


def write(pairs: Sequence[dict[str, Any]], output: Path) -> None:
    """Write ``pairs`` as a reproducible gzip JSONL (no mtime, no file name)."""
    data = "".join(json.dumps(p, sort_keys=True, ensure_ascii=False) + "\n" for p in pairs)
    with output.open("wb") as raw, gzip.GzipFile("", "wb", 9, raw, mtime=0) as handle:
        handle.write(data.encode("utf-8"))


def summarize(pairs: Sequence[dict[str, Any]]) -> str:
    counts = Counter((p["family"], p["partition"]) for p in pairs)
    rows = [f"pairs: {len(pairs)}"]
    for family in FAMILIES:
        cells = " ".join(f"{part}={counts[(family, part)]}" for part in PARTITIONS)
        rows.append(f"  {family}: {cells}")
    return "\n".join(rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="axiome.training.codepairs")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, default=Path("training/codepairs.jsonl.gz"))
    parser.add_argument("--limit", type=int, default=0, help="max pairs kept (0: no cap)")
    parser.add_argument("--seed", type=int, default=0, help="salt of the partition hash")
    parser.add_argument("--budget", type=int, default=DEFAULT_BUDGET, help="mutants tried per file")
    parser.add_argument("files", nargs="*", help="restrict to these source files")
    args = parser.parse_args(argv)
    pairs = build(
        args.root.resolve(),
        files=args.files,
        limit=args.limit,
        seed=args.seed,
        budget=args.budget,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(pairs, args.output)
    sys.stdout.write(summarize(pairs) + "\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
