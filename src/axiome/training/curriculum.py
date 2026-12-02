"""The curriculum: what Axiome is trained on, as versioned data.

``topics.jsonl`` pins every topic to a Wikidata item (never to a name: "requin" alone
finds a surname), with the labels the item must carry; training fails on any mismatch.
``teaching.jsonl`` holds sentences said to Axiome as a teacher would, replayed through
a real conversation. ``recipe.json`` fixes the version, the clock and the depth.
Their digest identifies the training input exactly.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axiome.core.errors import TrainingError

RECIPE, TOPICS, TEACHING = "recipe.json", "topics.jsonl", "teaching.jsonl"
DEFAULT_DEPTH = 2
DEFAULT_LINEAGE = 12  # class levels climbed to link a topic to a goal


@dataclass(frozen=True, slots=True)
class Goal:
    """A general class a topic is linked to by a path of classes (an item and its English name)."""

    qid: str
    en: str


@dataclass(frozen=True, slots=True)
class Topic:
    qid: str
    fr: str  # French label the item must carry ("" when it has none: the names add it)
    en: str  # English label the item must carry
    names: tuple[tuple[str, str], ...] = ()  # extra (language, form): "requin" for "requins"
    goals: tuple[Goal, ...] = ()  # most specific first: each is linked from the one before
    depth: int = DEFAULT_DEPTH


@dataclass(frozen=True, slots=True)
class Teaching:
    lang: str
    turn: str


@dataclass(frozen=True, slots=True)
class Curriculum:
    version: str
    trained_at: str
    topics: tuple[Topic, ...]
    teachings: tuple[Teaching, ...]
    digest: str
    lineage: int = DEFAULT_LINEAGE
    merges: tuple[str, ...] = ()  # hand-written concepts a learned item may share its name with


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
    except ValueError as exc:
        raise TrainingError("training.bad_curriculum", detail=f"{path.name}: {exc}") from exc


def _topic(row: dict[str, Any]) -> Topic:
    try:
        return Topic(
            qid=str(row["qid"]),
            fr=str(row.get("fr", "")),
            en=str(row["en"]),
            names=tuple(
                (lang, form)
                for lang, forms in sorted(row.get("names", {}).items())
                for form in forms
            ),
            goals=tuple(Goal(str(g["qid"]), str(g["en"])) for g in row.get("goals", ())),
            depth=int(row.get("depth", DEFAULT_DEPTH)),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise TrainingError("training.bad_curriculum", detail=f"topic {row!r}") from exc


def load_curriculum(directory: str | Path) -> Curriculum:
    base = Path(directory)
    try:
        recipe = json.loads((base / RECIPE).read_text("utf-8"))
        version, trained_at = str(recipe["version"]), str(recipe["trained_at"])
    except (OSError, ValueError, KeyError) as exc:
        raise TrainingError("training.bad_curriculum", detail=RECIPE) from exc
    topics = tuple(_topic(row) for row in _rows(base / TOPICS))
    qids = [t.qid for t in topics]
    if len(set(qids)) != len(qids):
        raise TrainingError("training.bad_curriculum", detail="duplicate qid")
    teachings = tuple(Teaching(str(r["lang"]), str(r["turn"])) for r in _rows(base / TEACHING))
    digest = hashlib.sha256()
    for name in (RECIPE, TOPICS, TEACHING):
        path = base / name
        digest.update(
            name.encode() + b"\0" + (path.read_bytes() if path.is_file() else b"") + b"\0"
        )
    lineage = int(recipe.get("lineage", DEFAULT_LINEAGE))
    merges = tuple(sorted(str(m) for m in recipe.get("merges", ())))
    return Curriculum(version, trained_at, topics, teachings, digest.hexdigest(), lineage, merges)
