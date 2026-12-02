"""``python -m axiome.training``: train, check, list candidates, export what was taught."""

from __future__ import annotations

import argparse
import sys
import tempfile
from collections.abc import Sequence

from axiome.core.errors import AxiomeError, TrainingError
from axiome.i18n import t
from axiome.knowledge.memory import default_directory, verify_memory
from axiome.knowledge.wikidata import POLITE_INTERVAL_S, Wikidata
from axiome.research.fetch import HttpFetcher
from axiome.training.candidates import candidates
from axiome.training.corpus import PatientFetcher
from axiome.training.run import is_stale, train
from axiome.training.taught import taught_lines

CURRICULUM = "training/curriculum"
CORPUS = "training/corpus/wikidata.jsonl.gz"
EVALS = "evals"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m axiome.training", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("train", "check"):
        p = sub.add_parser(name)
        p.add_argument("--curriculum", default=CURRICULUM)
        p.add_argument("--corpus", default=CORPUS)
        p.add_argument("--evals", default=EVALS, help="directory holding the frozen benches")
        if name == "train":
            p.add_argument("--out", default=str(default_directory()))
            p.add_argument("--record", action="store_true", help="read missing pages from Wikidata")
        else:
            p.add_argument("--memory", default=str(default_directory()))
    found = sub.add_parser("candidates", help="list Wikidata items for 'term/lang[/expected-en]'")
    found.add_argument("specs", nargs="+")
    taught = sub.add_parser("export-taught", help="print what a database was taught, to review")
    taught.add_argument("--db", required=True)
    return parser


def _check(args: argparse.Namespace) -> int:
    shipped = verify_memory(args.memory)
    if shipped is None:
        raise TrainingError("training.stale", detail="no memory")
    with tempfile.TemporaryDirectory() as tmp:
        fresh = train(args.curriculum, args.corpus, tmp, evals_dir=args.evals or None).manifest
    why = is_stale(shipped, fresh)
    if why is not None:
        raise TrainingError("training.stale", detail=why)
    print(f"ok {shipped['digest']}")
    return 0


def run(args: argparse.Namespace) -> int:
    if args.command == "train":
        report = train(
            args.curriculum,
            args.corpus,
            args.out,
            evals_dir=args.evals or None,
            record=args.record,
            progress=lambda line: print(line, file=sys.stderr, flush=True),
        )
        print(report.as_json())
        return 0
    if args.command == "check":
        return _check(args)
    if args.command == "candidates":
        wikidata = Wikidata(PatientFetcher(HttpFetcher()), interval_s=POLITE_INTERVAL_S)
        print("\n".join(candidates(wikidata, args.specs)))
        return 0
    lines = taught_lines(args.db)
    print("\n".join(lines))
    print(t("training.taught_count", count=len(lines)), file=sys.stderr)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except AxiomeError as exc:
        print(t("cli.error", message=exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
