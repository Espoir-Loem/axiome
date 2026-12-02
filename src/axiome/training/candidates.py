"""Candidate Wikidata items for a topic, to pick the right one by reading.

A name alone is ambiguous ("requin" finds a surname before the animal), so a curriculum
pins items by identifier. This lists what the search finds, with the French and English
labels and the description, and marks the items whose labels match the names given.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from axiome.knowledge.wikidata import Wikidata
from axiome.perception.normalize import fold

SHOWN = 6
LIMIT = 20
# Descriptions of items that are almost never a common concept.
_NOISE = re.compile(
    r"nom de famille|prénom|commune|film|chanson|album|constellation|ville|groupe|personnage"
    r"|revue|jeu vidéo|musicien|village|rivière|station|navire|bateau|roman|série",
    re.IGNORECASE,
)


def candidates(wikidata: Wikidata, specs: Sequence[str]) -> list[str]:
    """``spec`` is ``term/lang`` (or ``term/lang/expected-en`` to mark an exact match)."""
    lines: list[str] = []
    for spec in specs:
        term, _, rest = spec.partition("/")
        lang, _, expected = rest.partition("/")
        lang = lang or "fr"
        data = wikidata._get(
            {
                "action": "wbsearchentities",
                "search": term,
                "language": lang,
                "uselang": "fr",
                "type": "item",
                "limit": LIMIT,
            }
        )
        ids = [str(hit["id"]) for hit in data.get("search", [])]
        items = wikidata.entities(ids)
        lines.append(f"== {term} ({lang})")
        shown = 0
        for qid in ids:
            item = items.get(qid)
            description = item.descriptions.get("fr", "-") if item else ""
            if item is None or _NOISE.search(description):
                continue
            mark = "*" if expected and fold(item.labels.get("en", "")) == fold(expected) else " "
            fr, en = item.labels.get("fr", "-"), item.labels.get("en", "-")
            lines.append(f" {mark}{qid:<12}|{fr[:24]:<24}|{en[:24]:<24}|{description[:60]}")
            shown += 1
            if shown >= SHOWN:
                break
    return lines
