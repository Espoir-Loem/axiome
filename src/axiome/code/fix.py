"""Repair a failing project: find the file, search a patch, verify it, apply on request.

The tests run in the sandbox first. When they fail, the file to edit comes from
the traceback locations (``path:line:``), never from assertion text, and the
failure output only reorders the candidates of :func:`generate`. A patch is
reported only when the tests pass with it; the project is written to only when
the caller asks, after checking that the file is byte-for-byte what was searched.
"""

from __future__ import annotations

import ast
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from axiome.code.generate import GenerationResult, default_workers, generate
from axiome.code.review import apply_diff
from axiome.code.sandbox import run_tests
from axiome.core.errors import CodeError

# A traceback location line: "src/pkg/mod.py:12: in f" (assertion lines start with "E").
_LOCATION = re.compile(r"^([\w./\\-]+\.py):\d+:", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class FixOutcome:
    """What ``--fix`` found: ``passing`` when nothing is broken, else the search result."""

    passing: bool
    target: str = ""
    digest: str = ""
    result: GenerationResult | None = None


def _is_test_file(path: str) -> bool:
    parts = Path(path).parts
    name = parts[-1]
    return (
        "tests" in parts[:-1]
        or "test" in parts[:-1]
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name == "conftest.py"
    )


def failing_file(root: Path, output: str) -> str:
    """The deepest non-test project file cited by the traceback locations.

    When the traceback only cites tests (an assertion raised in the test itself),
    fall back to the project modules those test files import, in import order.
    """
    base = root.resolve()
    cited: list[str] = []
    tests: list[str] = []
    for match in _LOCATION.finditer(output):
        relative = match.group(1).replace("\\", "/")
        candidate = (base / relative).resolve()
        if not candidate.is_file() or not candidate.is_relative_to(base):
            continue
        bucket = tests if _is_test_file(relative) else cited
        if relative not in bucket:
            bucket.append(relative)
    if cited:
        return cited[-1]
    for relative in tests:
        for module in _imported_modules(base / relative):
            found = _module_file(base, module)
            if found:
                return found
    raise CodeError("code.fix.no_target")


def _imported_modules(path: Path) -> list[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return []
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
            names.extend(f"{node.module}.{alias.name}" for alias in node.names)
    return names


def _module_file(base: Path, module: str) -> str:
    """The project file defining ``module`` (under the root or ``src``), or ""."""
    parts = module.split(".")
    for prefix in ((), ("src",)):
        stem = base.joinpath(*prefix, *parts)
        for candidate in (stem.with_suffix(".py"), stem / "__init__.py"):
            if candidate.is_file() and not _is_test_file(candidate.relative_to(base).as_posix()):
                return candidate.relative_to(base).as_posix()
    return ""


def digest_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def propose(
    root: str | Path,
    tests: tuple[str, ...] = (),
    *,
    target: str | None = None,
    budget: int = 16,
    workers: int | None = None,
) -> FixOutcome:
    """Run the tests; if they fail, search a patch verified by them. Writes nothing."""
    base = Path(root)
    run = run_tests(base, tests)
    if run.passed:
        return FixOutcome(passing=True)
    output = run.stdout + "\n" + run.stderr
    chosen = target or failing_file(base, output)
    digest = digest_of(base / chosen) if (base / chosen).is_file() else ""
    result = generate(
        base,
        chosen,
        tests,
        budget=budget,
        diagnostics=output,
        workers=workers or default_workers(),
    )
    return FixOutcome(False, chosen, digest, result)


def apply(root: str | Path, outcome: FixOutcome) -> str:
    """Write the verified patch; refuse if the file changed since the search."""
    result = outcome.result
    if result is None or not result.accepted:
        raise CodeError("code.fix.nothing_to_apply")
    path = Path(root) / outcome.target
    if digest_of(path) != outcome.digest:
        raise CodeError("code.fix.file_changed", path=outcome.target)
    before = path.read_text(encoding="utf-8")
    after = apply_diff({outcome.target: before}, result.patch)[outcome.target]
    if before.endswith("\n") and not after.endswith("\n"):
        after += "\n"
    path.write_text(after, encoding="utf-8")
    return outcome.target
