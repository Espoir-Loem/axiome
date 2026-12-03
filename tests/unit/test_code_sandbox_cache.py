"""Sandbox result cache: content-addressed, never a source of truth."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from importlib import metadata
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


def _failing_tests_tree(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    (root / "test_x.py").write_text("def test_x():\n    assert False\n", encoding="utf-8")
    return root


def test_forged_entry_is_ignored(tmp_path: Path, launches: list[int]) -> None:
    root, cache = _failing_tests_tree(tmp_path), tmp_path / "cache"
    command = [sys.executable, "-m", "pytest", "-q"]
    real = run(root, command, isolate_network=False, cache_dir=cache)
    assert real.returncode != 0
    (entry,) = cache.glob("*.json")
    key = entry.stem
    forged = {"returncode": 0, "stdout": "ok", "stderr": "", "timed_out": False}
    bad = (
        forged,
        {"key": key, "sha256": "0" * 64, "result": forged},
        {"key": "other", "sha256": sandbox._seal(forged), "result": forged},
    )
    for envelope in bad:
        entry.write_text(json.dumps(envelope), encoding="utf-8")
        again = run(root, command, isolate_network=False, cache_dir=cache)
        # pytest prints its duration, so two real runs differ in text: compare the verdict.
        assert again.returncode == real.returncode
        assert again.stdout != "ok"
    assert len(launches) == 4


def test_wrong_types_are_ignored(tmp_path: Path, launches: list[int]) -> None:
    root, cache = _tree(tmp_path), tmp_path / "cache"
    good = run(root, COMMAND, isolate_network=False, cache_dir=cache)
    (entry,) = cache.glob("*.json")
    base = {
        "returncode": 0,
        "stdout": "hi\n",
        "stderr": "",
        "timed_out": False,
        "truncated": False,
        "network_isolated": False,
        "degraded_network": False,
    }
    for patch in ({"returncode": "0"}, {"returncode": True}, {"stdout": 1}, {"truncated": 1}):
        payload = {**base, **patch}
        envelope = {"key": entry.stem, "sha256": sandbox._seal(payload), "result": payload}
        entry.write_text(json.dumps(envelope), encoding="utf-8")
        assert run(root, COMMAND, isolate_network=False, cache_dir=cache) == good
    assert len(launches) == 5


posix_only = pytest.mark.skipif(
    sys.platform == "win32", reason="signals, exec bit and 0700 modes exist only on POSIX"
)


@posix_only
def test_signal_kill_is_not_cached(tmp_path: Path, launches: list[int]) -> None:
    root, cache = _tree(tmp_path), tmp_path / "cache"
    killed = [sys.executable, "-c", "import os, signal; os.kill(os.getpid(), signal.SIGKILL)"]
    for _ in range(2):
        assert run(root, killed, isolate_network=False, cache_dir=cache).returncode < 0
    assert len(launches) == 2
    assert not list(cache.glob("*.json"))


def test_key_depends_on_interpreter_and_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path)

    def key() -> str:
        return cache_key(root, COMMAND, SandboxLimits(), True, {})

    base = key()
    monkeypatch.setattr(sys, "executable", "/other/python")
    changed = key()
    assert changed != base
    monkeypatch.setattr(sys, "prefix", "/other/prefix")
    assert key() != changed
    monkeypatch.undo()
    monkeypatch.setattr(sandbox, "_tool_versions", lambda: ("9.9", ""))
    assert key() != base


def test_tool_versions_absent_is_empty_string(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(name: str) -> str:
        raise metadata.PackageNotFoundError(name)

    monkeypatch.setattr(metadata, "version", missing)
    assert sandbox._tool_versions() == ("", "")


@posix_only
def test_symlinked_directory_and_exec_bit_change_the_key(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "data.txt").write_text("1", encoding="utf-8")
    (root / "link").symlink_to(outside, target_is_directory=True)

    def key() -> str:
        return cache_key(root, COMMAND, SandboxLimits(), True, {})

    base = key()
    (outside / "data.txt").write_text("2", encoding="utf-8")
    changed = key()
    assert changed != base
    (root / "a.py").chmod(0o755)
    assert key() != changed


@posix_only
def test_cache_directory_is_private_and_owned(tmp_path: Path, launches: list[int]) -> None:
    root, cache = _tree(tmp_path), tmp_path / "cache"
    run(root, COMMAND, isolate_network=False, cache_dir=cache)
    assert cache.stat().st_mode & 0o777 == 0o700
    cache.chmod(0o755)
    run(root, COMMAND, isolate_network=False, cache_dir=cache)
    assert cache.stat().st_mode & 0o777 == 0o700


@posix_only
def test_foreign_or_linked_cache_directory_disables_the_cache(
    tmp_path: Path, launches: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path)
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    for _ in range(2):
        run(root, COMMAND, isolate_network=False, cache_dir=link)
    assert len(launches) == 2
    assert not list(real.glob("*.json"))
    monkeypatch.setattr(os, "getuid", lambda: -1)
    for _ in range(2):
        run(root, COMMAND, isolate_network=False, cache_dir=tmp_path / "c2")
    assert len(launches) == 4


def test_store_failure_leaves_no_temporary_file(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    cache.mkdir()
    entry = cache / "k.json"
    entry.mkdir()  # replace() onto a directory fails
    sandbox._store(entry, "k", SandboxResult(0, "", ""))
    assert not list(cache.glob(".entry-*"))
