"""``prepare_commit``: a Conventional Commit proposal from the git diff.

The proposal is read-only. Committing happens only with ``commit=True``, which
the permission policy turns into an explicit confirmation, and never when a
secret-like file is part of the change. The message is built from a fixed
template: it carries no attribution line of any kind.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from axiome.agent import gitops
from axiome.agent.tools import Effect, Tool, ToolResult
from axiome.i18n import t

LARGE_DIFF_LINES = 400
SUBJECT_LIMIT = 72
#: Most specific first: the first type present in the diff names the commit.
TYPE_ORDER = ("feat", "fix", "build", "ci", "test", "docs", "chore")
CODE_TYPES = ("feat", "fix", "build", "ci", "chore")
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx")
SECRET_PREFIXES = ("id_rsa", "id_ed25519", "id_ecdsa")
ENV_EXEMPT = (".env.example", ".env.sample", ".env.template")


class NotARepositoryError(Exception):
    """The directory is not inside a git work tree."""


@dataclass(frozen=True, slots=True)
class Alert:
    code: str
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Proposal:
    message: str
    files: tuple[str, ...]
    groups: Mapping[str, tuple[str, ...]]
    lines: int
    alerts: tuple[Alert, ...]

    @property
    def empty(self) -> bool:
        return not self.files


def is_secret(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    if name in ENV_EXEMPT:
        return False
    return (
        name == ".env"
        or name.startswith(".env.")
        or name.endswith(SECRET_SUFFIXES)
        or name.startswith(SECRET_PREFIXES)
        or "credential" in name
        or "secret" in name
    )


def classify(path: str, *, new: bool, deleted: int = 0) -> tuple[str, str]:
    """(type, scope) of a path: its place, and for source whether lines were replaced."""
    parts = PurePosixPath(path).parts
    name = parts[-1]
    stem = PurePosixPath(name).stem
    if parts[0] == "tests" or name.startswith("test_"):
        return "test", stem.removeprefix("test_")
    if (
        parts[0] == "docs"
        or name.endswith(".md")
        or name.upper().startswith(("CHANGELOG", "LICENSE"))
    ):
        return "docs", ""
    if parts[0] == "src":
        rest = parts[1:]
        scope = stem if len(rest) == 1 else (rest[0] if len(rest) == 2 else rest[1])
        return ("fix" if deleted and not new else "feat"), scope
    if parts[0] == ".github":
        return "ci", ""
    if name in ("pyproject.toml", "Makefile") or name.startswith(("requirements", "setup.")):
        return "build", ""
    return "chore", ""


def _lines(root: Path, args: list[str]) -> list[str]:
    done = gitops.run_git(root, ["-c", "core.quotepath=off", *args])
    return [line for line in done.out.splitlines() if line]


def _count(root: Path, path: str) -> int:
    try:
        text = (root / path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return 0
    return len(text.splitlines())


def prepare(root: str | Path) -> Proposal:
    base = Path(root)
    if gitops.run_git(base, ["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        raise NotARepositoryError(str(base))
    changed: dict[str, int] = {}
    removed: dict[str, int] = {}
    added: set[str] = set()
    for flag in (["--cached"], []):  # staged first, then unstaged
        for row in _lines(base, ["diff", *flag, "--numstat", "--no-renames"]):
            plus, minus, path = row.split("\t", 2)
            weight = (int(plus) + int(minus)) if plus.isdigit() and minus.isdigit() else 0
            changed[path] = changed.get(path, 0) + weight
            removed[path] = removed.get(path, 0) + (int(minus) if minus.isdigit() else 0)
        added.update(_lines(base, ["diff", *flag, "--diff-filter=A", "--name-only"]))
    for path in _lines(base, ["ls-files", "--others", "--exclude-standard"]):
        changed[path] = changed.get(path, 0) + _count(base, path)
        added.add(path)
    files = tuple(sorted(changed))
    kinds = {
        path: classify(path, new=path in added, deleted=removed.get(path, 0)) for path in files
    }
    groups: dict[str, list[str]] = {}
    scopes: dict[str, set[str]] = {}
    for path in files:
        kind, scope = kinds[path]
        groups.setdefault(kind, []).append(path)
        scopes.setdefault(kind, set()).add(scope)
    lines = sum(changed.values())
    ordered = {kind: tuple(groups[kind]) for kind in TYPE_ORDER if kind in groups}
    message = _message(ordered, scopes, added) if files else ""
    return Proposal(message, files, ordered, lines, _alerts(files, ordered, lines))


def _message(
    groups: Mapping[str, tuple[str, ...]], scopes: Mapping[str, set[str]], added: set[str]
) -> str:
    kind = next(iter(groups))
    members = groups[kind]
    scope = scopes[kind]
    label = f"({next(iter(scope))})" if len(scope) == 1 and "" not in scope else ""
    verb = "add" if all(path in added for path in members) else "update"
    names = sorted({PurePosixPath(path).stem for path in members})
    subject = f"{kind}{label}: {verb} {', '.join(names[:3])}"
    if len(names) > 3 or len(subject) > SUBJECT_LIMIT or not subject.isascii():
        subject = f"{kind}{label}: {verb} {len(members)} files"
    return subject


def _alerts(
    files: tuple[str, ...], groups: Mapping[str, tuple[str, ...]], lines: int
) -> tuple[Alert, ...]:
    alerts = [Alert("secret", path) for path in files if is_secret(path)]
    if lines > LARGE_DIFF_LINES:
        alerts.append(Alert("diff_large", str(lines)))
    code_kinds = [kind for kind in groups if kind in CODE_TYPES]
    if len(code_kinds) > 1:
        alerts.append(Alert("mixed", ", ".join(code_kinds)))
    return tuple(alerts)


def render(proposal: Proposal) -> str:
    out = [t("agent.pc.message", message=proposal.message)]
    out.append(t("agent.pc.files", count=len(proposal.files), lines=proposal.lines))
    out += [f"  {kind}: {', '.join(paths)}" for kind, paths in proposal.groups.items()]
    for alert in proposal.alerts:
        out.append(t(f"agent.pc.alert.{alert.code}", detail=alert.detail, limit=LARGE_DIFF_LINES))
    return "\n".join(out)


def _prepare_commit(root: Path, args: Mapping[str, object]) -> ToolResult:
    try:
        proposal = prepare(root)
    except NotARepositoryError:
        return ToolResult(False, "not_a_repository", t("agent.pc.not_repo"))
    if proposal.empty:
        return ToolResult(True, "empty", t("agent.pc.nothing"))
    text = render(proposal)
    if not args.get("commit"):
        return ToolResult(True, "proposal", text)
    if any(alert.code == "secret" for alert in proposal.alerts):
        return ToolResult(False, "secret", text)
    staged = gitops.run_git(root, ["add", "--", *proposal.files])
    done = (
        gitops.run_git(root, ["commit", "-q", "-m", proposal.message])
        if staged.returncode == 0
        else staged
    )
    if done.returncode != 0:
        return ToolResult(False, "failed", done.out)
    return ToolResult(True, "committed", t("agent.pc.committed", message=proposal.message))


PREPARE_COMMIT = Tool("prepare_commit", Effect.WRITE, {"commit": "bool?"}, _prepare_commit)
