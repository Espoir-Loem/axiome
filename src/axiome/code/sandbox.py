"""Confined execution of untrusted code (M7.2).

This is the only module of the code tools allowed to start a process. The
rules of RFC-0002 are applied literally:

* the repository is copied to a temporary directory, removed afterwards; the
  user's working tree is never modified;
* the child runs with a wall-clock timeout, ``resource`` limits (CPU, memory,
  file size, no core dump) and a capped report;
* the environment is rebuilt from scratch: no ``AXIOME_*`` variable, no
  secret, no proxy survives; ``PYTHONHASHSEED=0`` and ``TZ=UTC`` make runs
  reproducible;
* results may be cached by content hash (tree, overlay, command, limits,
  interpreter version). The cache is never a source of truth: a corrupt entry
  is recomputed and rewritten, timeouts are never stored, and degraded runs are
  keyed by unshare availability;
* the network is cut with ``unshare -n`` when the platform allows it. When it
  does not, the report says ``degraded_network``: nothing is silently claimed
  to be isolated.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from functools import cache
from importlib import import_module, metadata
from pathlib import Path
from typing import Any

from axiome.code.source import IGNORED_DIRECTORIES
from axiome.core.errors import CodeError

MEGABYTE = 1024 * 1024


@dataclass(frozen=True, slots=True)
class SandboxLimits:
    """Hard ceilings for one sandboxed run."""

    timeout_seconds: float = 30.0
    cpu_seconds: int = 10
    memory_bytes: int = 512 * MEGABYTE
    file_bytes: int = 10 * MEGABYTE
    output_bytes: int = 64 * 1024


_FIELDS = frozenset(
    {
        "returncode",
        "stdout",
        "stderr",
        "timed_out",
        "truncated",
        "network_isolated",
        "degraded_network",
    }
)


@dataclass(frozen=True, slots=True)
class SandboxResult:
    """What happened, without ever leaking the environment."""

    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False
    truncated: bool = False
    network_isolated: bool = False
    degraded_network: bool = False

    @property
    def passed(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    def report(self) -> str:
        """A short, deterministic summary for the user."""
        status = "passed" if self.passed else ("timeout" if self.timed_out else "failed")
        network = "isolated" if self.network_isolated else "not isolated"
        return f"{status} (exit {self.returncode}, network {network})"


def run(
    root: str | Path,
    command: Sequence[str],
    limits: SandboxLimits | None = None,
    *,
    isolate_network: bool = True,
    overlay: Mapping[str, str] | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
) -> SandboxResult:
    """Run ``command`` in a temporary copy of ``root`` and report the outcome.

    ``overlay`` writes files into the copy only (used by the generation search);
    the original tree is never touched. ``cache=False`` disables the result
    cache; ``cache_dir`` overrides ``$TMPDIR/axiome-sandbox-cache``.
    """
    settings = limits or SandboxLimits()
    source = Path(root)
    if not source.is_dir():
        raise CodeError("code.not_a_directory", path=str(root))
    entry: Path | None = None
    key = ""
    if cache:
        directory = Path(cache_dir) if cache_dir else default_cache_dir()
        if _prepare_directory(directory):
            key = cache_key(source, command, settings, isolate_network, overlay or {})
            entry = directory / f"{key}.json"
            hit = _load(entry, key)
            if hit is not None:
                return hit
    result = _run_uncached(source, command, settings, isolate_network, overlay or {})
    if entry is not None and _cacheable(result):
        _store(entry, key, result)
    return result


def default_cache_dir() -> Path:
    """``$TMPDIR/axiome-sandbox-cache`` (system temporary directory otherwise)."""
    return Path(tempfile.gettempdir()) / "axiome-sandbox-cache"


def cache_key(
    root: Path,
    command: Sequence[str],
    limits: SandboxLimits,
    isolate_network: bool,
    overlay: Mapping[str, str],
) -> str:
    """SHA-256 of everything that can change the outcome of a run.

    The copied tree is part of the key: hashing only the overlay would serve a
    stale result as soon as a file of the repository changed.
    """
    digest = hashlib.sha256()

    def feed(*parts: bytes) -> None:
        for part in parts:
            digest.update(len(part).to_bytes(8, "big"))
            digest.update(part)

    feed(sys.version.encode(), json.dumps([list(command), asdict(limits)]).encode())
    feed(sys.executable.encode(), sys.prefix.encode(), *(v.encode() for v in _tool_versions()))
    feed(b"net" if isolate_network else b"nonet", b"unshare" if _can_unshare() else b"nounshare")
    for label, files in (("tree", _tree_files(root)), ("overlay", sorted(overlay.items()))):
        feed(label.encode())
        for relative, content in files:
            feed(relative.encode(), content if isinstance(content, bytes) else content.encode())
    return digest.hexdigest()


def _tool_versions() -> tuple[str, ...]:
    """Versions of the test tools the sandboxed run may import (empty if absent)."""
    versions = []
    for name in ("pytest", "hypothesis"):
        try:
            versions.append(metadata.version(name))
        except metadata.PackageNotFoundError:
            versions.append("")
    return tuple(versions)


def _tree_files(root: Path) -> list[tuple[str, bytes]]:
    """Files copied by the sandbox, as ``copytree`` sees them (links are followed).

    The execute bits are hashed with the content: they change what a run can do.
    """
    files: list[tuple[str, bytes]] = []
    for directory, names, filenames in os.walk(root, followlinks=True):
        names[:] = sorted(n for n in names if n not in _ignore(directory, names))
        for name in sorted(set(filenames) - _ignore(directory, filenames)):
            path = Path(directory) / name
            try:
                mode = path.stat().st_mode & 0o111
                data = f"{mode:o}:".encode() + path.read_bytes()
            except OSError:
                data = b"<unreadable>"
            files.append((path.relative_to(root).as_posix(), data))
    return files


def _cacheable(result: SandboxResult) -> bool:
    # A negative code means the child was killed by a signal (often a limit).
    return not result.timed_out and result.returncode >= 0


def _prepare_directory(directory: Path) -> bool:
    """Create the cache directory (0700); False when it is not safely ours."""
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if directory.is_symlink() or not directory.is_dir():
            return False
        if sys.platform != "win32":
            if directory.stat().st_uid != os.getuid():
                return False
            directory.chmod(0o700)
    except OSError:
        return False
    return True


def _seal(payload: Mapping[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _load(entry: Path, key: str) -> SandboxResult | None:
    """The stored result, only if it is well-formed and bound to ``key``."""
    try:
        envelope = json.loads(entry.read_text(encoding="utf-8"))
        payload = envelope["result"]
        if envelope["key"] != key or envelope["sha256"] != _seal(payload):
            return None
        result = _build(payload)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return result if result is not None and _cacheable(result) else None


def _build(payload: object) -> SandboxResult | None:
    if not isinstance(payload, dict) or set(payload) != _FIELDS:
        return None
    code = payload["returncode"]
    texts = (payload["stdout"], payload["stderr"])
    flags = [payload[name] for name in sorted(_FIELDS - {"returncode", "stdout", "stderr"})]
    if type(code) is not int or not all(isinstance(t, str) for t in texts):
        return None
    if not all(type(f) is bool for f in flags):
        return None
    return SandboxResult(**payload)


def _store(entry: Path, key: str, result: SandboxResult) -> None:
    payload = asdict(result)
    text = json.dumps({"key": key, "sha256": _seal(payload), "result": payload}, sort_keys=True)
    staging: str | None = None
    try:
        handle, staging = tempfile.mkstemp(dir=entry.parent, prefix=".entry-", suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        Path(staging).replace(entry)
        staging = None
    except OSError:  # a read-only cache must not break a run
        pass
    finally:
        if staging is not None:
            Path(staging).unlink(missing_ok=True)


def _run_uncached(
    source: Path,
    command: Sequence[str],
    settings: SandboxLimits,
    isolate_network: bool,
    overlay: Mapping[str, str],
) -> SandboxResult:
    with tempfile.TemporaryDirectory(prefix="axiome-sandbox-") as temporary:
        work = Path(temporary) / "tree"
        shutil.copytree(source, work, ignore=_ignore)
        _write_overlay(work, overlay)
        return _execute(work, command, settings, isolate_network)


def run_tests(
    root: str | Path,
    targets: Sequence[str] = (),
    limits: SandboxLimits | None = None,
    *,
    isolate_network: bool = True,
    overlay: Mapping[str, str] | None = None,
    cache: bool = True,
    cache_dir: str | Path | None = None,
) -> SandboxResult:
    """Run the project's tests (pytest) in the sandbox; all of them by default."""
    command = [sys.executable, "-m", "pytest", "-q", *targets]
    return run(
        root,
        command,
        limits,
        isolate_network=isolate_network,
        overlay=overlay,
        cache=cache,
        cache_dir=cache_dir,
    )


def _write_overlay(work: Path, overlay: Mapping[str, str]) -> None:
    root = work.resolve()
    for relative, text in overlay.items():
        target = (work / relative).resolve()
        if not target.is_relative_to(root):
            raise CodeError("code.outside_repository", path=relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


def _execute(
    work: Path, command: Sequence[str], limits: SandboxLimits, isolate_network: bool
) -> SandboxResult:
    isolated = isolate_network and _can_unshare()
    prefix = ["unshare", "-n"] if isolated else []
    process = subprocess.Popen(
        [*prefix, *command],
        cwd=work,
        env=_environment(work),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        # The child immediately execs; no Python thread can exist in it yet.
        preexec_fn=_limiter(limits) if os.name == "posix" else None,  # noqa: PLW1509
    )
    timed_out = False
    try:
        out, err = process.communicate(timeout=limits.timeout_seconds)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        out, err = process.communicate()
    stdout, truncated_out = _decode(out, limits.output_bytes)
    stderr, truncated_err = _decode(err, limits.output_bytes)
    return SandboxResult(
        process.returncode if process.returncode is not None else -1,
        stdout,
        stderr,
        timed_out=timed_out,
        truncated=truncated_out or truncated_err,
        network_isolated=isolated,
        degraded_network=isolate_network and not isolated,
    )


def _decode(data: bytes | None, cap: int) -> tuple[str, bool]:
    raw = data or b""
    truncated = len(raw) > cap
    return raw[:cap].decode("utf-8", errors="replace"), truncated


#: Windows needs these to start a process at all; none of them carries a
#: secret. SystemRoot is required by subprocess (side-by-side assemblies).
_WINDOWS_ESSENTIALS = (
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
)


def _environment(work: Path) -> dict[str, str]:
    """A clean environment: no AXIOME_*, no proxy, no secret, fixed seeds."""
    environment = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        # The copy must shadow an editable install of this very package, otherwise
        # the project's tests would measure the working tree instead of the copy.
        "PYTHONPATH": os.pathsep.join((str(work / "src"), str(work))),
        "HOME": str(work),
        "TMPDIR": str(work),
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "TZ": "UTC",
        "LC_ALL": "C.UTF-8",
        "LANG": "C.UTF-8",
        "SOURCE_DATE_EPOCH": "0",
    }
    if os.name == "nt":
        for name in _WINDOWS_ESSENTIALS:
            value = os.environ.get(name)
            if value:
                environment[name] = value
        environment["TEMP"] = str(work)
        environment["TMP"] = str(work)
    return environment


def _limiter(limits: SandboxLimits) -> Callable[[], None]:
    """Return a ``preexec_fn`` applying POSIX resource limits in the child."""

    def apply() -> None:
        # Imported dynamically: typeshed describes ``resource`` as POSIX-only,
        # so a direct import fails mypy on Windows even inside a guarded call.
        resource: Any = import_module("resource")

        for kind, value in (
            (resource.RLIMIT_CPU, limits.cpu_seconds),
            (resource.RLIMIT_AS, limits.memory_bytes),
            (resource.RLIMIT_FSIZE, limits.file_bytes),
            (resource.RLIMIT_CORE, 0),
        ):
            try:
                _soft, hard = resource.getrlimit(kind)
                ceiling = value if hard == resource.RLIM_INFINITY else min(value, hard)
                resource.setrlimit(kind, (ceiling, ceiling))
            except (OSError, ValueError):
                # Some limits, notably RLIMIT_AS on macOS, are unsupported.
                # Skipping one must not abort a run that is otherwise confined.
                continue

    return apply


def _ignore(directory: str, names: list[str]) -> set[str]:
    """Skip caches, virtual environments and build outputs when copying."""
    scratch = Path(tempfile.gettempdir()).resolve()  # a TMPDIR inside the tree must not recurse
    return {
        name
        for name in names
        if name in IGNORED_DIRECTORIES
        or name.endswith(".egg-info")
        or name == ".coverage"
        or (Path(directory) / name).resolve() == scratch
    }


@cache
def _can_unshare() -> bool:
    """True if ``unshare -n`` actually works on this machine (cached once)."""
    executable = shutil.which("unshare")
    if executable is None:
        return False
    try:
        probe = subprocess.run(
            [executable, "-n", "true"], capture_output=True, timeout=2, check=False
        )
    except (OSError, subprocess.SubprocessError):  # pragma: no cover - platform dependent
        return False
    return probe.returncode == 0
