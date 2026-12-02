"""``python -m axiome.evaluation [evals_dir [suite]] [--memory shipped|DIR]``.

Runs a suite, prints and saves the report. ``suite`` is a sub-directory of
``evals_dir`` (default ``suites``). The held-out suites (``heldout``, ``heldout2``,
``heldout3``) are never used while fixing failures: they measure whether a fix
generalizes instead of fitting the cases it was written for.

By default nothing but the seed is loaded, so the benches measure the code alone.
``--memory shipped`` (or a directory) loads the versioned memory first, and the report
is saved as ``<suite>-memory.md``: the same bench, measured with what Axiome learned.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from axiome.evaluation.runner import run
from axiome.i18n import set_locale
from axiome.knowledge.memory import default_directory


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m axiome.evaluation")
    parser.add_argument("evals", nargs="?", default="evals")
    parser.add_argument("suite", nargs="?", default="suites")
    parser.add_argument("--memory", metavar="shipped|DIR", help="load a versioned memory first")
    args = parser.parse_args(argv)
    root, suite = Path(args.evals), args.suite
    memory = None
    if args.memory:
        memory = default_directory() if args.memory == "shipped" else Path(args.memory)
    set_locale("fr")
    report = run(root / suite, root / "fixtures" / "web.json", memory)
    text = report.markdown()
    (root / "reports").mkdir(exist_ok=True)
    name = "latest" if suite == "suites" else suite
    if memory is not None:
        name = f"{suite}-memory"
    (root / "reports" / f"{name}.md").write_text(text, "utf-8")
    passed, total = report.score
    for cat, (ok, n) in report.by_category().items():
        print(f"{cat:<14} {ok:>3}/{n:<3}")
    print(f"{'TOTAL':<14} {passed:>3}/{total:<3}")
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
