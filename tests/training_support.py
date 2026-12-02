"""Shared pieces of the training tests: a small recipe, one topic, a curriculum writer."""

from __future__ import annotations

import json
from pathlib import Path

RECIPE = {
    "version": "0.0.1",
    "trained_at": "2026-11-20T00:00:00+00:00",
    "merges": ["mammal"],  # the lion's goal takes the name of a hand-written concept
}
LION = {
    "qid": "Q3",
    "fr": "lion",
    "en": "lion",
    "names": {"fr": ["lion d'Afrique"]},
    "goals": [{"qid": "Q7", "en": "mammal"}],
}


def curriculum(
    directory: Path, topics: list[dict[str, object]], teachings: list[dict[str, str]] | None = None
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "recipe.json").write_text(json.dumps(RECIPE), "utf-8")
    (directory / "topics.jsonl").write_text("".join(json.dumps(t) + "\n" for t in topics), "utf-8")
    if teachings is not None:
        (directory / "teaching.jsonl").write_text(
            "".join(json.dumps(t) + "\n" for t in teachings), "utf-8"
        )
    return directory
