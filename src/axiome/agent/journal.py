"""Append-only, deterministic, replayable call journal (JSONL).

An entry holds a sequence number, never a timestamp, and the digest of the
output rather than the output itself: two identical sessions produce
byte-identical files, and a replay compares digests.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Protocol

Entry = dict[str, object]
Executor = Callable[[Mapping[str, object]], Entry]


class Journal:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self.entries: list[Entry] = self.load(self.path) if self.path else []

    @staticmethod
    def load(path: str | Path) -> list[Entry]:
        file = Path(path)
        if not file.exists():
            return []
        lines = file.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def record(self, entry: Mapping[str, object]) -> int:
        """Append ``entry`` with the next sequence number and return it."""
        seq = len(self.entries) + 1
        full: Entry = {"seq": seq, **entry}
        self.entries.append(full)
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(full, sort_keys=True, ensure_ascii=False) + "\n")
        return seq


REPLAYABLE = ("allowed_read", "allowed_whitelist")


def replay(entries: Sequence[Entry], agent: _Replayer) -> list[Entry]:
    """Re-run the read-only calls of ``entries`` and return their new outcomes."""
    outcomes: list[Entry] = []
    for entry in entries:
        if entry.get("event") == "call" and entry.get("decision") in REPLAYABLE:
            outcome = agent.replay_call(str(entry["tool"]), entry["args"])  # type: ignore[arg-type]
            outcomes.append({"seq": entry["seq"], **outcome})
    return outcomes


def replay_mismatches(entries: Sequence[Entry], outcomes: Sequence[Entry]) -> list[int]:
    """Sequence numbers whose replayed outcome differs from the journaled one."""
    by_seq = {entry["seq"]: entry for entry in entries}
    bad: list[int] = []
    for outcome in outcomes:
        original = by_seq[outcome["seq"]]
        if any(original.get(key) != outcome.get(key) for key in ("ok", "code", "digest")):
            bad.append(int(str(outcome["seq"])))
    return bad


class _Replayer(Protocol):
    """Anything able to re-execute a journaled call."""

    def replay_call(self, tool: str, args: Mapping[str, object]) -> Entry: ...
