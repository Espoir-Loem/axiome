"""Axiome text interface (REPL and single-command mode)."""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from pathlib import Path

from axiome import __version__
from axiome.cli import history
from axiome.cli.slash import Slash
from axiome.code import CodeIndex, analyze, load_config, review_diff
from axiome.code.analyze import Diagnostic
from axiome.code.fix import apply as apply_fix
from axiome.code.fix import propose
from axiome.core.clock import FixedClock
from axiome.core.config import IN_MEMORY, Config
from axiome.core.errors import AxiomeError, ResearchError
from axiome.dialogue import layout
from axiome.dialogue.session import Session
from axiome.i18n import SUPPORTED, get_locale, set_locale, t
from axiome.kernel import Kernel
from axiome.knowledge.wikidata import Librarian
from axiome.perception.normalize import strip_escapes
from axiome.research.setup import build_librarian, build_researcher
from axiome.response import render

QUIT = (":quit", ":q")
# A logic statement starts with "?-" or with "predicate(" (fact or rule).
_LOGIC = re.compile(r"^\s*(?:\?-|[a-z_][A-Za-z0-9_]*\()")


def is_logic(line: str) -> bool:
    return bool(_LOGIC.match(line))


def converse(session: Session, line: str, *, color: bool = False) -> Iterator[str]:
    """Render the event stream of one turn as text chunks, as soon as they come."""
    return layout.chunks(session.respond(line), color=color)


def _rules(k: Kernel) -> str:
    program = k.program()
    suffix = f"   % {t('cli.hypothesis')}"
    lines = [str(r) + ("" if r.axiomatic else suffix) for r in program.rules]
    lines += [str(c) for c in program.constraints]
    return "\n".join(lines)


COMMANDS: dict[str, Callable[[Kernel, str], str]] = {
    ":help": lambda k, a: t("cli.help"),
    ":proof": lambda k, a: render.render_explanation(k.explain(a)),
    ":conflicts": lambda k, a: render.render_conflicts(k.state),
    ":sources": lambda k, a: render.render_sources(k.store.sources()),
    ":rules": lambda k, a: _rules(k),
}


def execute(kernel: Kernel, line: str) -> str:
    """Run one line and return the output (pure with respect to I/O)."""
    line = line.strip()
    if not line:
        return ""
    if line.startswith(":"):
        name, _, arg = line.partition(" ")
        handler = COMMANDS.get(name)
        if handler is None:
            return t("cli.unknown_command", name=name)
        return handler(kernel, arg.strip())
    if line.startswith("?-"):
        return render.render_query(kernel.ask(line))
    return str(kernel.tell(line))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="axiome", description=t("cli.description"))
    p.add_argument("--version", action="version", version=f"axiome {__version__}")
    p.add_argument("--db", help=t("cli.opt_db"))
    p.add_argument("--memory", action="store_true", help=t("cli.opt_memory"))
    p.add_argument("--offline", action="store_true", help=t("cli.opt_offline"))
    p.add_argument("--lang", choices=SUPPORTED, default=None, help=t("cli.opt_lang"))
    p.add_argument("-c", "--command", action="append", default=[], help=t("cli.opt_command"))
    p.add_argument("--learn", action="append", default=[], help=t("cli.opt_learn"))
    p.add_argument("--analyze", metavar="PATH", help=t("cli.opt_analyze"))
    p.add_argument("--review", metavar="DIFF", help=t("cli.opt_review"))
    p.add_argument("--fix", metavar="PATH", help=t("cli.opt_fix"))
    p.add_argument(
        "--fix-tests", metavar="TESTS", action="append", default=[], help=t("cli.opt_fix_tests")
    )
    p.add_argument("--fix-file", metavar="FILE", help=t("cli.opt_fix_file"))
    p.add_argument("--budget", type=int, default=16, help=t("cli.opt_budget"))
    p.add_argument("--apply", action="store_true", help=t("cli.opt_apply"))
    p.add_argument("--tools", action="store_true", help=t("cli.opt_tools"))
    p.add_argument("--prepare-commit", action="store_true", help=t("cli.opt_prepare_commit"))
    p.add_argument("--interpret", metavar="PHRASE", help=t("cli.opt_interpret"))
    p.add_argument("--repo", default=".", help=t("cli.opt_repo"))
    p.add_argument("--commit", action="store_true", help=t("cli.opt_commit"))
    return p


def _safe_execute(kernel: Kernel, line: str) -> tuple[str, bool]:
    """Run a line; return (output, success). Bugs are not swallowed."""
    try:
        return execute(kernel, line), True
    except AxiomeError as exc:
        return t("cli.error", message=exc), False


def _config(args: argparse.Namespace) -> Config:
    config = Config.from_env()
    if args.memory:
        config = replace(config, db_path=IN_MEMORY)
    elif args.db:
        config = replace(config, db_path=args.db)
    if args.offline:
        config = replace(config, offline=True)
    return config


def _handle(session: Session, line: str, color: bool, slash: Slash | None = None) -> bool:
    """Process one line, streaming its output; return False on an expected error."""
    stripped = strip_escapes(line).strip()  # an arrow key is never text
    if not stripped:
        return True
    if stripped.startswith("/"):  # a /command is never sent to the web search
        print((slash or Slash()).run(stripped))
        return True
    if stripped.startswith(":") or is_logic(stripped):
        out, ok = _safe_execute(session.kernel, stripped)
        if out:
            print(out)
        return ok
    try:
        for chunk in converse(session, stripped, color=color):
            print(chunk, end="", flush=True)
    except AxiomeError as exc:
        print(t("cli.error", message=exc))
        return False
    return True


def _run_commands(session: Session, lines: Sequence[str]) -> int:
    status = 0
    slash = Slash()
    for line in lines:
        status = status if _handle(session, line, color=False, slash=slash) else 1
    return status


def _repl(session: Session) -> int:
    print(t("cli.banner", version=__version__))
    color = sys.stdout.isatty()
    history.enable(os.environ, interactive=sys.stdin.isatty())
    slash = Slash()
    while True:
        try:
            line = input("axiome> ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if line.strip() in QUIT:
            return 0
        _handle(session, line, color, slash)


def _learn(librarian: Librarian | None, topics: Sequence[str], language: str) -> int:
    """``--learn``: import topics from Wikidata ahead of time, then answer offline."""
    if librarian is None:
        print(t("cli.learn_offline"))
        return 1
    failed = 0
    for topic in topics:
        try:
            done = librarian.learn(topic, language)
        except ResearchError as exc:
            print(t("cli.learn_failed", topic=topic, detail=exc))
            failed += 1
            continue
        if done.concept is None:
            print(t("cli.learn_unknown", topic=topic))
            failed += 1
            continue
        counts = {"concepts": len(done.concepts), "facts": done.facts, "words": done.words}
        print(t("cli.learned", topic=topic, concept=done.concept, **counts))
    return 1 if failed else 0


def _print_findings(findings: Sequence[Diagnostic]) -> None:
    if not findings:
        print(t("code.cli.no_findings"))
        return
    for diagnostic in findings:
        print(
            t(
                "code.cli.finding",
                severity=t(f"code.severity.{diagnostic.severity}"),
                position=diagnostic.position,
                message=diagnostic.message,
                line=diagnostic.line,
            )
        )


def _code_report(root: str, diff_path: str | None) -> int:
    """``--analyze`` / ``--review``: report findings; exit 1 when there are any."""
    if diff_path is not None:
        diff = sys.stdin.read() if diff_path == "-" else Path(diff_path).read_text("utf-8")
        findings = review_diff(root, diff, load_config(Path(root) / "pyproject.toml"))
        _print_findings(findings)
        return 1 if findings else 0
    index = CodeIndex.from_repository(root)
    problems = index.problems
    for problem in problems:
        print(
            t("code.cli.problem", path=problem.path, line=problem.line, message=problem.message),
            file=sys.stderr,
        )
    findings = analyze(index, load_config(Path(root) / "pyproject.toml"))
    _print_findings(findings)
    return 1 if findings or problems else 0


def _fix(args: argparse.Namespace) -> int:
    """``--fix``: run the tests, search a patch they verify, print it; write on --apply."""
    outcome = propose(args.fix, tuple(args.fix_tests), target=args.fix_file, budget=args.budget)
    if outcome.passing:
        print(t("code.fix.nothing_to_repair"))
        return 0
    result = outcome.result
    if result is None or not result.accepted:
        status = result.status if result else "no_candidates"
        count = len(result.attempts) if result else 0
        print(t("code.fix.none", status=status, attempts=count, budget=args.budget))
        return 1
    print(t("code.fix.found", attempts=len(result.attempts)))
    print(result.patch.rstrip("\n"))
    if args.apply:
        print(t("code.fix.applied", path=apply_fix(args.fix, outcome)))
    else:
        print(t("code.fix.dry_run"))
    return 0


def _interpret(phrase: str) -> int:
    """Probe the interpreter: send one sentence, print the validated directive."""
    from axiome.interpret.claude import ClaudeInterpreter  # noqa: PLC0415
    from axiome.language.pack import load_pack  # noqa: PLC0415

    intents = sorted({name for name, _ in load_pack(get_locale()).intents})
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    model = os.environ.get("AXIOME_INTERPRETER_MODEL", "").strip()
    try:
        interpreter = (
            ClaudeInterpreter(intents, api_key=key, model=model)
            if model
            else ClaudeInterpreter(intents, api_key=key)
        )
        directive = interpreter.interpret(phrase)
    except AxiomeError as exc:
        print(t("cli.error", message=exc))
        return 1
    print(
        json.dumps(
            {
                "provider": interpreter.name,
                "intent": directive.intent,
                "params": dict(directive.params),
                "language": directive.language,
                "confidence": directive.confidence,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    previous = get_locale()
    if args.lang:
        set_locale(args.lang)
    if isinstance(sys.stdout, io.TextIOWrapper):  # Windows consoles (cp1252): force UTF-8
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if args.tools or args.prepare_commit:
            from axiome.agent import cli as agent_cli  # noqa: PLC0415 - loaded on demand

            if args.tools:
                return agent_cli.list_tools()
            return agent_cli.prepare_commit(args.repo, commit=args.commit)
        if args.interpret:
            return _interpret(args.interpret)
        if args.analyze or args.review or args.fix:
            try:
                if args.fix:
                    return _fix(args)
                return _code_report(args.analyze or ".", args.review)
            except AxiomeError as exc:
                print(t("cli.error", message=exc))
                return 1
        # In command mode the clock is frozen, so output is byte-for-byte reproducible.
        config = _config(args)
        kernel = Kernel.open(config, FixedClock() if args.command else None)
        librarian = build_librarian(config, kernel)
        if args.learn:
            return _learn(librarian, args.learn, get_locale())
        session = Session(kernel, researcher=build_researcher(config), librarian=librarian)
        return _run_commands(session, args.command) if args.command else _repl(session)
    finally:
        set_locale(previous)


if __name__ == "__main__":
    sys.exit(main())
