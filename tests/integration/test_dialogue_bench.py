"""The conversation bench harness: grading, ordering checks and reports."""

from __future__ import annotations

import json
from pathlib import Path

from axiome.evaluation import dialogue
from axiome.evaluation.__main__ import main


def _write(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), "utf-8")


def test_conversation_is_graded_turn_by_turn(tmp_path: Path) -> None:
    good: dict[str, object] = {
        "id": "t-1",
        "category": "x",
        "lang": "fr",
        "turns": [
            ["qu'est-ce qu'une pile ?", {"contains": ["pile"], "no_search": True}],
            ["quels sont les mammifères ?", {"in_order": ["chat", "chien", "baleine"]}],
        ],
    }
    bad: dict[str, object] = {
        "id": "t-2",
        "category": "y",
        "lang": "fr",
        "turns": [["bonjour", {"in_order": ["zzz"]}]],
    }
    _write(tmp_path / "dialogue_x" / "c.jsonl", [good, bad])
    report = dialogue.run(tmp_path / "dialogue_x")
    assert report.score == (1, 2)
    assert report.turn_score == (2, 3)
    assert report.by_category() == {"x": (1, 1), "y": (0, 1)}
    text = report.markdown()
    assert "1/2" in text and "t-2" in text and "hors de l'ordre" in text


def test_main_runs_a_dialogue_suite_and_writes_the_report(tmp_path: Path) -> None:
    row: dict[str, object] = {
        "id": "t-1",
        "category": "x",
        "lang": "en",
        "turns": [["hello", {"contains": ["Hi"]}]],
    }
    _write(tmp_path / "dialogue_x" / "c.jsonl", [row])
    assert main([str(tmp_path), "dialogue_x"]) == 1  # French locale: "Bonjour" is not "Hi"
    assert (tmp_path / "reports" / "dialogue_x.md").exists()


def test_duplicate_conversation_ids_are_rejected(tmp_path: Path) -> None:
    row: dict[str, object] = {
        "id": "t-1",
        "category": "x",
        "lang": "fr",
        "turns": [["bonjour", {}]],
    }
    _write(tmp_path / "a.jsonl", [row, row])
    try:
        dialogue.load_conversations([tmp_path / "a.jsonl"])
    except ValueError as exc:
        assert "t-1" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("duplicates must be rejected")
