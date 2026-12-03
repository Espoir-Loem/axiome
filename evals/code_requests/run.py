"""One-shot bench of code-request phrasings: python evals/code_requests/run.py.

Cases were written before looking at any answer and are not tuned afterwards.
An answer is right when it matches the expectation of its case: the named
function in a code block, an honest refusal (language, unknown task), or no code
at all for a question that is not a request.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from axiome.code.library import BY_ID
from axiome.core.clock import FixedClock
from axiome.dialogue.session import Session
from axiome.kernel import Kernel

REFUSAL = {"fr": ("pas du ", "ne sais pas écrire"), "en": ("not ", "can't write that")}


def right(lang: str, expect: dict[str, str], answer: str) -> bool:
    if "entry" in expect:
        return f"def {BY_ID[expect['entry']].function}(" in answer
    if expect["kind"] == "language":
        return REFUSAL[lang][0] in answer and "```" not in answer
    if expect["kind"] == "unknown":
        return REFUSAL[lang][1] in answer and "```" not in answer
    return (
        "```" not in answer and "ne sais pas écrire" not in answer and "can't write" not in answer
    )


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("cases.jsonl")
    cases = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    passed = 0
    for case in cases:
        session = Session(Kernel.in_memory(FixedClock("2026-11-11T09:30:00+00:00")), case["lang"])
        answer = session.answer_text(case["turn"])
        ok = right(case["lang"], case["expect"], answer)
        passed += ok
        print(
            ("PASS" if ok else "FAIL"), case["id"], case["turn"], "->", answer.splitlines()[0][:90]
        )
    print(f"{passed}/{len(cases)}")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
