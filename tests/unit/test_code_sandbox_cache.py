"""Sandbox result cache: content-addressed, never a source of truth."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

from axiome.code import sandbox
from axiome.code.sandbox import SandboxLimits, SandboxResult, cache_key, run

COMMAND = [sys.executable, "-c", "print('hi')"]


@pytest.fixture
def launches(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    real = sandbox._execute

    def counting(*args: object, **kwargs: object) -> SandboxResult:
        calls.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(sandbox, "_execute", counting)
    return calls


def _tree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "a.py").write_text("x = 1", encoding="utf-8")
    return root


def test_same_inputs_launch_once(tmp_path: Path, launches: list[int]) -> None:
    root, cache = _tree(tmp_path), tmp_path / "cache"
    first = run(root, COMMAND, isolate_network=False, cache_dir=cache)
    second = run(root, COMMAND, isolate_network=False, cache_dir=cache)
    assert first == second
    assert len(launches) == 1
    assert len(list(cache.glob("*.json"))) == 1


def test_cached_equals_uncached(tmp_path: Path) -> None:
    root, cache = _tree(tmp_path), tmp_path / "cache"
    plain = run(root, COMMAND, isolate_network=False, cache=False, cache_dir=cache)
    run(root, COMMAND, isolate_network=False, cache_dir=cache)
    hit = run(root, COMMAND, isolate_network=False, cache_dir=cache)
    assert plain == hit
    assert run(root, COMMAND, isolate_network=False, cache=False) == plain


def test_disabled_cache_writes_nothing(tmp_path: Path, launches: list[int]) -> None:
    root, cache = _tree(tmp_path), tmp_path / "cache"
    for _ in range(2):
        run(root, COMMAND, isolate_network=False, cache=False, cache_dir=cache)
    assert len(launches) == 2
    assert not cache.exists()


def test_key_changes_with_every_input(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _tree(tmp_path)
    limits = SandboxLimits()

    def key(
        command: list[str] = COMMAND,
        lim: SandboxLimits = limits,
        overlay: dict[str, str] | None = None,
    ) -> str:
        return cache_key(root, command, lim, True, overlay or {"t.py": "a"})

    base = key()
    assert key() == base
    assert key(overlay={"t.py": "b"}) != base
    assert key(overlay={"u.py": "a"}) != base
    assert key(command=[*COMMAND, "x"]) != base
    assert key(lim=SandboxLimits(cpu_seconds=3)) != base
    (root / "a.py").write_text("x = 2", encoding="utf-8")
    assert key() != base
    (root / "a.py").write_text("x = 1", encoding="utf-8")
    assert key() == base
    monkeypatch.setattr(sys, "version", "other")
    assert key() != base


def test_overlay_order_does_not_matter(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    one = cache_key(root, COMMAND, SandboxLimits(), True, {"a": "1", "b": "2"})
    two = cache_key(root, COMMAND, SandboxLimits(), True, {"b": "2", "a": "1"})
    assert one == two


def test_ignored_directories_do_not_affect_the_key(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    before = cache_key(root, COMMAND, SandboxLimits(), True, {})
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "x.pyc").write_bytes(b"1")
    assert cache_key(root, COMMAND, SandboxLimits(), True, {}) == before


def test_corrupt_entry_is_recomputed_and_rewritten(tmp_path: Path, launches: list[int]) -> None:
    root, cache = _tree(tmp_path), tmp_path / "cache"
    good = run(root, COMMAND, isolate_network=False, cache_dir=cache)
    (entry,) = cache.glob("*.json")
    for garbage in ("{not json", '{"returncode": "x", "bogus": 1}', ""):
        entry.write_text(garbage, encoding="utf-8")
        assert run(root, COMMAND, isolate_network=False, cache_dir=cache) == good
        assert entry.read_text(encoding="utf-8").startswith("{")
    assert len(launches) == 4


def test_timeout_is_not_cached(tmp_path: Path, launches: list[int]) -> None:
    root, cache = _tree(tmp_path), tmp_path / "cache"
    slow = [sys.executable, "-c", "import time; time.sleep(5)"]
    limits = SandboxLimits(timeout_seconds=0.3)
    for _ in range(2):
        assert run(root, slow, limits, isolate_network=False, cache_dir=cache).timed_out
    assert len(launches) == 2
    assert not list(cache.glob("*.json"))


def test_degraded_result_is_cached_under_its_own_key(
    tmp_path: Path, launches: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, cache = _tree(tmp_path), tmp_path / "cache"
    monkeypatch.setattr(sandbox, "_can_unshare", lambda: False)
    degraded_key = cache_key(root, COMMAND, SandboxLimits(), True, {})
    for _ in range(2):
        assert run(root, COMMAND, cache_dir=cache).degraded_network
    assert len(launches) == 1
    monkeypatch.setattr(sandbox, "_can_unshare", lambda: True)
    assert cache_key(root, COMMAND, SandboxLimits(), True, {}) != degraded_key


def test_default_cache_dir_follows_tmpdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    assert sandbox.default_cache_dir() == tmp_path / "axiome-sandbox-cache"
