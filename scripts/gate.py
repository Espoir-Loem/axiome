"""Delivery gate: nothing is delivered until every check below passes.

Runs, in order: the project's quality gate, the determinism tests, the test suite
inside Axiome's own sandbox (a copy of the tree, so the checkout is never touched),
a static security scan (semgrep) and a known-vulnerability audit of the installed
packages (pip-audit). A check that cannot run is a failure, not a pass, unless
``--offline`` says the network is unavailable: then the two network checks are
reported as SKIPPED, never as OK.

Usage: python scripts/gate.py [--offline] [--root PATH]
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import sysconfig
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # replaced by --root in main()
SEMGREP_RULES = ("p/python", "p/security-audit", "p/secrets")


def _run(command: list[str]) -> tuple[int, str]:
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    return done.returncode, (done.stdout + done.stderr).strip()


def _make(target: str) -> Callable[[], tuple[int, str]]:
    return lambda: _run(["make", target])


def _sandbox() -> tuple[int, str]:
    sys.path.insert(0, str(ROOT / "src"))
    from axiome.code.sandbox import SandboxLimits, run_tests  # noqa: PLC0415 (path above)

    # The whole suite takes minutes: the default limits (30 s) are for single candidates.
    limits = SandboxLimits(
        timeout_seconds=900.0,
        cpu_seconds=900,
        memory_bytes=1024 * 1024 * 1024,
        output_bytes=1024 * 1024,
    )
    result = run_tests(ROOT, limits=limits, isolate_network=False)
    ok = result.returncode == 0 and not result.timed_out
    tail = "\n".join((result.stdout + "\n" + result.stderr).splitlines()[-4:])
    if result.timed_out:
        tail = "timed out after 900 s\n" + tail
    return (0 if ok else 1), tail


def _semgrep() -> tuple[int, str]:
    if shutil.which("semgrep") is None:
        return 2, "semgrep is not installed (uv tool install semgrep)"
    rules = [arg for rule in SEMGREP_RULES for arg in ("--config", rule)]
    return _run(["semgrep", *rules, "--metrics=off", "--quiet", "--error", "src"])


def _audit() -> tuple[int, str]:
    if shutil.which("pip-audit") is None:
        return 2, "pip-audit is not installed (uv tool install pip-audit)"
    purelib = sysconfig.get_paths()["purelib"]
    return _run(["pip-audit", "--path", purelib, "--skip-editable"])


def main() -> int:
    parser = argparse.ArgumentParser(description="Delivery gate")
    parser.add_argument("--offline", action="store_true", help="skip the network checks")
    parser.add_argument("--root", type=Path, help="tree to verify (default: this checkout)")
    args = parser.parse_args()
    if args.root is not None:
        global ROOT  # noqa: PLW0603 (single-use script setting)
        ROOT = args.root.resolve()
    steps: list[tuple[str, Callable[[], tuple[int, str]], bool]] = [
        ("quality gate (ruff, mypy, tests, coverage)", _make("check"), False),
        ("determinism", _make("determinism"), False),
        ("tests inside the Axiome sandbox", _sandbox, False),
        ("security scan (semgrep)", _semgrep, True),
        ("known vulnerabilities (pip-audit)", _audit, True),
    ]
    failed = False
    skipped: list[str] = []
    for name, step, needs_network in steps:
        if needs_network and args.offline:
            print(f"SKIPPED  {name} (offline: not verified)")
            skipped.append(name)
            continue
        try:
            code, output = step()
        except Exception as exc:  # a crashing check is a failed check
            code, output = 1, f"{type(exc).__name__}: {str(exc)[:300]}"
        print(f"{'OK     ' if code == 0 else 'FAILED '}  {name}")
        if code != 0:
            failed = True
            print("\n".join("    " + line for line in output.splitlines()[-15:]))
    if failed:
        print("\nGATE FAILED")
        return 1
    if skipped:
        # A pass that skipped the security checks must not look like a full pass.
        print(f"\nGATE INCOMPLETE: {len(skipped)} check(s) not verified: {', '.join(skipped)}")
        return 3
    print("\nGATE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
