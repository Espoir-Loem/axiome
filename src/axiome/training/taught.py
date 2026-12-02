"""What a person taught Axiome in conversation, as curriculum lines to review.

Nothing here is automatic: the lines are printed, the maintainer reads them and adds
the ones worth keeping to ``teaching.jsonl``. The database is opened read-only, and
only ``is_a`` facts whose source is the user come out: never the user's name, the
searches, the web pages or the level profile.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from axiome.core.errors import TrainingError
from axiome.kernel import USER_SOURCE
from axiome.reasoning.syntax import parse_atom

ARTICLES = {"fr": ("un", "une"), "en": ("a", "a")}
COPULA = {"fr": "est", "en": "is"}


def _name(db: sqlite3.Connection, concept: str) -> tuple[str, str, str]:
    """(language, form, gender) of a concept: the user's own word first, French first."""
    row = db.execute(
        "SELECT language, form, gender FROM lexicon WHERE concept = ?"
        " ORDER BY source_id = ? DESC, language = 'fr' DESC, form LIMIT 1",
        (concept, USER_SOURCE),
    ).fetchone()
    return (row[0], row[1], row[2]) if row else ("fr", concept.replace("_", " "), "m")


def taught_lines(db_path: str | Path) -> list[str]:
    path = Path(db_path)
    if not path.is_file():
        raise TrainingError("training.bad_curriculum", detail=f"no database at {path}")
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        facts = db.execute(
            "SELECT f.text FROM evidence e JOIN facts f ON f.id = e.fact_id"
            " WHERE e.source_id = ? AND e.stance = 'supports' AND f.text LIKE 'is_a(%'"
            " ORDER BY f.text",
            (USER_SOURCE,),
        ).fetchall()
        lines: list[str] = []
        for (text,) in facts:
            child, parent = (str(arg) for arg in parse_atom(text).args)
            lang, child_form, _ = _name(db, child)
            _, parent_form, gender = _name(db, parent)
            article = ARTICLES.get(lang, ARTICLES["fr"])[gender == "f"]
            turn = f"{child_form} {COPULA.get(lang, 'est')} {article} {parent_form}"
            lines.append(json.dumps({"lang": lang, "turn": turn}, ensure_ascii=False))
        return lines
    except sqlite3.Error as exc:
        raise TrainingError("training.bad_curriculum", detail=str(exc)) from exc
    finally:
        db.close()
