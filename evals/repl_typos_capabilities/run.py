"""One-shot bench of typos in social words and capability questions.

python evals/repl_typos_capabilities/run.py. Cases were written before any fix
and are not tuned afterwards. The session is offline: what is measured is the
understanding, not the web.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from axiome.core.clock import FixedClock
from axiome.dialogue.session import Session
from axiome.kernel import Kernel

SOCIAL = {
    "greeting": ("Bonjour", "Hello"),
    "thanks": ("Avec plaisir", "You're welcome"),
    "farewell": ("À bientôt", "Goodbye"),
}
CHAT = ("pas encore bien répondre", "can't really answer")
SUGGEST = ("voulais dire", "did you mean")


def right(kind: str, answer: str) -> bool:
    if kind in SOCIAL:
        return answer.startswith(SOCIAL[kind])
    if kind == "capability":
        return "Python" in answer and not any(c in answer for c in CHAT)
    # a real concept is never turned into a social word or a suggestion of one
    social = [s for group in SOCIAL.values() for s in group]
    return not any(answer.startswith(s) for s in social) and not any(
        s in answer.lower() for s in SUGGEST
    )


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("cases.jsonl")
    cases = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    passed = 0
    for case in cases:
        session = Session(Kernel.in_memory(FixedClock("2026-11-11T09:30:00+00:00")), case["lang"])
        answer = session.answer_text(case["turn"])
        ok = right(case["expect"], answer)
        passed += ok
        print(
            ("PASS" if ok else "FAIL"), case["id"], case["turn"], "->", answer.splitlines()[0][:80]
        )
    print(f"{passed}/{len(cases)}")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
