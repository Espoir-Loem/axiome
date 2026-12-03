"""Verified generation: bounded, deterministic, accepted only when tests pass."""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from axiome.code.generate import (
    ACCEPTED,
    BUDGET_EXHAUSTED,
    NO_CANDIDATES,
    default_workers,
    generate,
)
from axiome.code.sandbox import SandboxLimits
from axiome.core.errors import CodeError, CodeSyntaxError

MOD = "def double(n):\n    return n + 3\n"
TEST = "from mod import double\n\n\ndef test_double():\n    assert double(2) == 4\n"

PAIR_SOURCE = "def bounds():\n    first = 1\n    second = 1\n    return first, second\n"
PAIR_TEST = "from mod import bounds\n\n\ndef test_bounds():\n    assert bounds() == (2, 2)\n"

HELPER_SOURCE = "def double(n):\n    return n + 1\n"
MAIN_SOURCE = "from helper import double\n\n\ndef run(n):\n    return double(n) + 1\n"
MAIN_TEST = "from main import run\n\n\ndef test_run():\n    assert run(1) == 5\n"


def project(tmp_path: Path) -> Path:
    (tmp_path / "mod.py").write_text(MOD, encoding="utf-8")
    (tmp_path / "test_mod.py").write_text(TEST, encoding="utf-8")
    return tmp_path


def two_files(tmp_path: Path) -> Path:
    (tmp_path / "helper.py").write_text(HELPER_SOURCE, encoding="utf-8")
    (tmp_path / "main.py").write_text(MAIN_SOURCE, encoding="utf-8")
    (tmp_path / "test_main.py").write_text(MAIN_TEST, encoding="utf-8")
    return tmp_path


def test_accepts_only_a_patch_that_passes_the_tests(tmp_path: Path) -> None:
    result = generate(project(tmp_path), "mod.py", budget=10, isolate_network=False)
    assert result.status == ACCEPTED
    assert result.accepted
    assert "+    return n + 2" in result.patch
    assert result.attempts[-1].passed
    assert all(not attempt.passed for attempt in result.attempts[:-1])


def test_budget_exhaustion_is_honest(tmp_path: Path) -> None:
    result = generate(project(tmp_path), "mod.py", budget=2, isolate_network=False)
    assert result.status == BUDGET_EXHAUSTED
    assert not result.accepted
    assert len(result.attempts) == 2
    assert all(not attempt.passed for attempt in result.attempts)


def test_search_is_deterministic(tmp_path: Path) -> None:
    first = generate(project(tmp_path), "mod.py", budget=10, seed=3, isolate_network=False)
    second = generate(project(tmp_path), "mod.py", budget=10, seed=3, isolate_network=False)
    assert first.patch == second.patch
    assert [a.index for a in first.attempts] == [a.index for a in second.attempts]


def test_no_mutation_means_no_candidate(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text('NAME = "value"\n', encoding="utf-8")
    (tmp_path / "test_mod.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    result = generate(tmp_path, "mod.py", isolate_network=False)
    assert result.status == NO_CANDIDATES
    assert result.attempts == ()


def test_unknown_target_is_reported(tmp_path: Path) -> None:
    with pytest.raises(CodeError, match="unknown file"):
        generate(tmp_path, "absent.py", isolate_network=False)


def test_unknown_extra_target_is_reported(tmp_path: Path) -> None:
    with pytest.raises(CodeError, match=r"absent\.py"):
        generate(project(tmp_path), "mod.py", extra_targets=("absent.py",), isolate_network=False)


def test_unparsable_target_is_reported(tmp_path: Path) -> None:
    (tmp_path / "bad.py").write_text("def broken(:\n", encoding="utf-8")
    with pytest.raises(CodeError, match=r"bad\.py"):
        generate(tmp_path, "bad.py", isolate_network=False)


def test_syntax_error_has_a_position(tmp_path: Path) -> None:
    (tmp_path / "broken.py").write_text("def f(\n", encoding="utf-8")
    with pytest.raises(CodeError) as match:
        generate(project(tmp_path), "broken.py", budget=10, isolate_network=False)
    assert match.value.args[0] == "code.syntax_error"
    assert isinstance(match.value, CodeSyntaxError)
    assert (match.value.path, match.value.line) == ("broken.py", 1)


def test_bad_budget_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(CodeError) as match:
        generate(project(tmp_path), "mod.py", budget=0, isolate_network=False)
    assert match.value.args[0] == "code.bad_budget"
    assert "invalid generation budget: 0" in str(match.value)


def test_bad_depth_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(CodeError) as match:
        generate(project(tmp_path), "mod.py", depth=0, budget=10, isolate_network=False)
    assert match.value.args[0] == "code.bad_depth"
    assert "invalid search depth: 0" in str(match.value)


@pytest.mark.parametrize(
    "case",
    [
        (
            "binary",
            "counter.py",
            "def add_one(n):\n    return n - 1\n",
            "from counter import add_one\n\n\ndef test_add_one():\n    assert add_one(2) == 3\n",
            "+    return n + 1",
        ),
        (
            "boolean",
            "logic.py",
            "def either(a, b):\n    return a and b\n",
            "from logic import either\n\n\ndef test_either():\n"
            "    assert either(True, False) is True\n",
            "+    return a or b",
        ),
        (
            "condition",
            "label.py",
            'def label(flag):\n    if flag:\n        return "on"\n    return "off"\n',
            'from label import label\n\n\ndef test_label():\n    assert label(False) == "on"\n',
            "+    if not flag:",
        ),
        (
            "ifexp",
            "ternary.py",
            'def label(flag):\n    return "on" if flag else "off"\n',
            'from ternary import label\n\n\ndef test_label():\n    assert label(True) == "off"\n',
            '+    return "on" if not flag else "off"',
        ),
    ],
    ids=["binary", "boolean", "condition", "ifexp"],
)
def test_new_mutation_families_are_searched(
    tmp_path: Path, case: tuple[str, str, str, str, str]
) -> None:
    name, target, source, test, expected = case
    root = tmp_path / name
    root.mkdir()
    (root / target).write_text(source, encoding="utf-8")
    (root / f"test_{target}").write_text(test, encoding="utf-8")
    result = generate(root, target, budget=8, isolate_network=False)
    assert result.accepted, result.attempts
    assert expected in result.patch


def test_comparison_and_not_mutations_are_searched(tmp_path: Path) -> None:
    compared_root = tmp_path / "compared"
    compared_root.mkdir()
    (compared_root / "mod.py").write_text("def below(n):\n    return n < 10\n", encoding="utf-8")
    (compared_root / "test_mod.py").write_text(
        "from mod import below\n\n\ndef test_below():\n"
        "    assert below(5) is False\n    assert below(15) is True\n",
        encoding="utf-8",
    )
    compared = generate(compared_root, "mod.py", budget=12, isolate_network=False)
    assert compared.accepted
    assert "+    return n >= 10" in compared.patch

    negated_root = tmp_path / "negated"
    negated_root.mkdir()
    (negated_root / "flag.py").write_text("def ok(flag):\n    return not flag\n", encoding="utf-8")
    (negated_root / "test_flag.py").write_text(
        "from flag import ok\n\n\ndef test_ok():\n    assert ok(False) is False\n",
        encoding="utf-8",
    )
    negated = generate(negated_root, "flag.py", budget=1, isolate_network=False)
    assert negated.accepted
    assert "+    return flag" in negated.patch


def test_depth_composes_edits_on_distinct_lines(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text(PAIR_SOURCE, encoding="utf-8")
    (tmp_path / "test_mod.py").write_text(PAIR_TEST, encoding="utf-8")
    root = tmp_path

    shallow = generate(root, "mod.py", ("test_mod.py",), budget=6, isolate_network=False)
    assert shallow.status == BUDGET_EXHAUSTED

    deep = generate(root, "mod.py", ("test_mod.py",), budget=32, depth=2, isolate_network=False)
    assert deep.status == ACCEPTED
    assert "+    first = 2" in deep.patch
    assert "+    second = 2" in deep.patch


def test_extra_targets_are_required_for_a_multi_file_fix(tmp_path: Path) -> None:
    root = two_files(tmp_path)
    single = generate(root, "main.py", ("test_main.py",), budget=64, depth=2, isolate_network=False)
    assert single.status == BUDGET_EXHAUSTED

    with_extra = generate(
        root,
        "main.py",
        ("test_main.py",),
        budget=64,
        depth=2,
        extra_targets=("helper.py",),
        isolate_network=False,
    )
    assert with_extra.status == ACCEPTED


def test_composed_patch_is_a_single_multi_file_unified_diff(tmp_path: Path) -> None:
    root = two_files(tmp_path)
    result = generate(
        root,
        "main.py",
        ("test_main.py",),
        budget=64,
        depth=2,
        extra_targets=("helper.py",),
        isolate_network=False,
    )
    assert result.status == ACCEPTED
    assert "--- a/helper.py" in result.patch
    assert "--- a/main.py" in result.patch
    assert "+++ b/helper.py" in result.patch
    assert "+++ b/main.py" in result.patch


def test_compositions_are_deduplicated_and_never_announced_false(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text(PAIR_SOURCE, encoding="utf-8")
    (tmp_path / "test_mod.py").write_text(
        "from mod import bounds\n\n\ndef test_bounds():\n    assert bounds() == (99, 99)\n",
        encoding="utf-8",
    )
    result = generate(
        tmp_path, "mod.py", ("test_mod.py",), budget=64, depth=2, isolate_network=False
    )
    assert result.status == BUDGET_EXHAUSTED
    assert result.patch == ""
    assert result.attempts
    assert all(not attempt.passed for attempt in result.attempts)


def test_budget_is_shared_across_depths(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text(PAIR_SOURCE, encoding="utf-8")
    (tmp_path / "test_mod.py").write_text(PAIR_TEST, encoding="utf-8")
    result = generate(
        tmp_path, "mod.py", ("test_mod.py",), budget=5, depth=3, isolate_network=False
    )
    assert result.status == BUDGET_EXHAUSTED
    assert len(result.attempts) == 5
    assert [attempt.index for attempt in result.attempts] == list(range(5))


def test_failure_diagnostics_reorder_candidates_without_changing_mutations(
    tmp_path: Path,
) -> None:
    (tmp_path / "mod.py").write_text(
        "def decoy():\n    return 0\n\n\ndef wanted():\n    return 0\n", encoding="utf-8"
    )
    (tmp_path / "test_mod.py").write_text(
        "from mod import wanted\n\n\ndef test_wanted():\n    assert wanted() == 1\n",
        encoding="utf-8",
    )
    plain = generate(tmp_path, "mod.py", budget=2, isolate_network=False)
    assert plain.status == BUDGET_EXHAUSTED

    guided = generate(
        tmp_path,
        "mod.py",
        budget=2,
        diagnostics="FAILED test_mod.py::test_wanted - assert wanted() == 1",
        isolate_network=False,
    )
    assert guided.status == ACCEPTED
    assert "+    return 1" in guided.patch
    assert "def wanted" in guided.patch


# --- skeleton wiring (RFC-0003, PR5) -------------------------------------------------

IMPORT_DIAGNOSTICS = "ImportError: cannot import name 'identity' from 'helper' (/tmp/x/helper.py)"
SKEL_HELPER = "VALUE = 1\n"
SKEL_MAIN = "from helper import identity\n\n\ndef run(n):\n    return identity(n)\n"
SKEL_TEST = "from main import run\n\n\ndef test_run():\n    assert run(3) == 3\n"


def skeleton_project(tmp_path: Path, test: str = SKEL_TEST) -> Path:
    (tmp_path / "helper.py").write_text(SKEL_HELPER, encoding="utf-8")
    (tmp_path / "main.py").write_text(SKEL_MAIN, encoding="utf-8")
    (tmp_path / "test_main.py").write_text(test, encoding="utf-8")
    return tmp_path


def test_untriggered_skeleton_consumes_no_budget(tmp_path: Path) -> None:
    root = project(tmp_path)
    plain = generate(root, "mod.py", ("test_mod.py",), budget=50)
    with_diag = generate(
        root, "mod.py", ("test_mod.py",), budget=50, diagnostics="AssertionError: 5 == 4"
    )
    assert [a.patch for a in with_diag.attempts] == [a.patch for a in plain.attempts]
    assert with_diag.patch == plain.patch


def test_skeleton_is_accepted_only_when_tests_pass(tmp_path: Path) -> None:
    root = skeleton_project(tmp_path)
    result = generate(
        root, "helper.py", ("test_main.py",), diagnostics=IMPORT_DIAGNOSTICS, budget=20
    )
    assert result.status == ACCEPTED
    assert result.attempts[-1].passed
    assert all(not a.passed for a in result.attempts[:-1])
    assert "+def identity(" in result.patch


def test_skeleton_rejected_when_tests_still_fail(tmp_path: Path) -> None:
    wrong = SKEL_TEST.replace("== 3", "== 99")
    root = skeleton_project(tmp_path, wrong)
    result = generate(
        root, "helper.py", ("test_main.py",), diagnostics=IMPORT_DIAGNOSTICS, budget=20
    )
    assert result.status != ACCEPTED
    assert result.patch == ""
    assert any("def identity" in a.patch for a in result.attempts)
    assert all(not a.passed for a in result.attempts)


def test_skeletons_come_after_local_mutations_and_share_the_budget(tmp_path: Path) -> None:
    root = skeleton_project(tmp_path)
    free = generate(root, "helper.py", ("test_main.py",), diagnostics=IMPORT_DIAGNOSTICS)
    skeleton_at = next(a.index for a in free.attempts if "def identity" in a.patch)
    assert skeleton_at >= 1  # the local mutation of ``VALUE = 1`` is tried first
    tight = generate(
        root, "helper.py", ("test_main.py",), diagnostics=IMPORT_DIAGNOSTICS, budget=skeleton_at
    )
    assert tight.status == BUDGET_EXHAUSTED
    assert len(tight.attempts) == skeleton_at
    assert all("def identity" not in a.patch for a in tight.attempts)


@settings(
    max_examples=15, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(seed=st.integers(min_value=0, max_value=5))
def test_same_diagnostics_give_the_same_patch(
    seed: int, tmp_path_factory: pytest.TempPathFactory
) -> None:
    root = skeleton_project(tmp_path_factory.mktemp("skel"))
    runs = [
        generate(root, "helper.py", ("test_main.py",), diagnostics=IMPORT_DIAGNOSTICS, seed=seed)
        for _ in range(2)
    ]
    assert runs[0].patch == runs[1].patch
    assert runs[0].status == runs[1].status


@pytest.mark.parametrize("workers", [2, 4])
def test_parallel_equals_sequential_on_success(tmp_path: Path, workers: int) -> None:
    root = project(tmp_path)
    kwargs = {"budget": 10, "isolate_network": False}
    base = generate(root, "mod.py", **kwargs)  # type: ignore[arg-type]
    other = generate(root, "mod.py", workers=workers, **kwargs)  # type: ignore[arg-type]
    assert other == base


@pytest.mark.parametrize("workers", [1, 2, 4])
def test_parallel_budget_and_depth_match_sequential(tmp_path: Path, workers: int) -> None:
    root = tmp_path
    (root / "mod.py").write_text(PAIR_SOURCE, encoding="utf-8")
    (root / "test_mod.py").write_text(PAIR_TEST, encoding="utf-8")
    kwargs = {"isolate_network": False, "depth": 2}
    for budget in (3, 40):
        base = generate(root, "mod.py", budget=budget, **kwargs)  # type: ignore[arg-type]
        other = generate(root, "mod.py", budget=budget, workers=workers, **kwargs)  # type: ignore[arg-type]
        assert other == base


def test_a_timing_out_candidate_keeps_the_order(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text("N = 2\n\n\ndef f():\n    return N + 1\n", encoding="utf-8")
    (tmp_path / "test_mod.py").write_text(
        "import mod\n\n\ndef test_f():\n    assert mod.f() == 4\n", encoding="utf-8"
    )
    limits = SandboxLimits(timeout_seconds=20.0)
    base = generate(tmp_path, "mod.py", budget=12, isolate_network=False, limits=limits)
    other = generate(tmp_path, "mod.py", budget=12, isolate_network=False, limits=limits, workers=3)
    assert other == base
    assert [a.index for a in other.attempts] == list(range(len(other.attempts)))


def test_bad_workers_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(CodeError) as match:
        generate(project(tmp_path), "mod.py", workers=0)
    assert match.value.args[0] == "code.bad_workers"


def test_default_workers_reads_cores_and_free_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    meminfo = tmp_path / "meminfo"

    def at(available_kb: int) -> int:
        meminfo.write_text(f"MemTotal: 99999999 kB\nMemAvailable: {available_kb} kB\n")
        return default_workers(meminfo)

    monkeypatch.setattr("os.cpu_count", lambda: 16)
    assert at(10 * 1024 * 1024) == 6
    assert at(1000 * 1024) == 3
    assert at(100 * 1024) == 1
    monkeypatch.setattr("os.cpu_count", lambda: 2)
    assert at(10 * 1024 * 1024) == 2
    monkeypatch.setattr("os.cpu_count", lambda: None)
    assert at(10 * 1024 * 1024) == 1
    meminfo.write_text("MemTotal: 5 kB\n")
    assert default_workers(meminfo) == 1
    assert default_workers(tmp_path / "missing") == 1


def test_targets_outside_the_repository_are_refused_before_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    secret = tmp_path / "secret.py"
    secret.write_text("TOKEN = 1\n", encoding="utf-8")
    read: list[str] = []
    original = Path.read_text

    def spy(self: Path, *args: object, **kwargs: object) -> str:
        read.append(self.name)
        return original(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", spy)
    for target in ("../secret.py", str(secret)):
        with pytest.raises(CodeError, match="outside the repository"):
            generate(root, target, isolate_network=False)
    assert "secret.py" not in read
