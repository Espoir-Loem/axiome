"""The training corpus: every Wikidata response a training run read, kept in the repository.

Wikidata is CC0, so its responses can be redistributed. With the corpus a training run
needs no network and gives the same memory every time (the same commit gives the same
memory, whatever Wikidata says today). ``--record`` extends the corpus from the network;
a replay that asks for a response the corpus lacks fails instead of guessing.

A response is kept reduced to what the Librarian reads (labels, descriptions, and the
statements in ``CLAIMS_READ``): the full answer for a class like "animal" is 160 KB of
identifiers and references, and the reduced one a few hundred bytes. A test checks that
a run on reduced responses gives the same memory as one on the full responses.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from axiome.core.errors import ResearchError, TrainingError
from axiome.knowledge.wikidata import CLAIMS_READ
from axiome.research.fetch import Fetcher

PATIENCE_S = 45.0
ATTEMPTS = 8


def _compact(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _statement(raw: Mapping[str, Any]) -> dict[str, Any] | None:
    """What is read of a statement: its rank, and the item it points to (else nothing)."""
    value = raw.get("mainsnak", {}).get("datavalue", {}).get("value", {})
    if not isinstance(value, dict) or not isinstance(value.get("id"), str):
        return None  # "no value", "unknown value", a string or a date: never read
    kept: dict[str, Any] = {"mainsnak": {"datavalue": {"value": {"id": value["id"]}}}}
    if "rank" in raw:
        kept["rank"] = raw["rank"]
    return kept


def _entity(raw: Mapping[str, Any]) -> dict[str, Any]:
    if "missing" in raw:
        return {"missing": ""}
    claims = raw.get("claims", {})
    kept: dict[str, list[dict[str, Any]]] = {}
    for prop in CLAIMS_READ:
        statements = [s for s in map(_statement, claims.get(prop, [])) if s is not None]
        if statements:
            kept[prop] = statements  # the order is kept: it decides which class is "main"
    return {
        "labels": {k: {"value": v["value"]} for k, v in raw.get("labels", {}).items()},
        "descriptions": {k: {"value": v["value"]} for k, v in raw.get("descriptions", {}).items()},
        "claims": kept,
    }


def trim(url: str, text: str) -> str:
    """A response reduced to what the Librarian reads, in a stable form.

    Entities carry thousands of statements (identifiers, references, images); reading
    a class path needs three properties. Searches are small and are only compacted.
    """
    data = json.loads(text)
    action = parse_qs(urlparse(url).query).get("action", [""])[0]
    if action == "wbgetentities":
        data = {"entities": {qid: _entity(raw) for qid, raw in data.get("entities", {}).items()}}
    return _compact(data)


class Corpus:
    """URL to response text, kept sorted so that the file is reproducible."""

    def __init__(self, entries: Mapping[str, str] | None = None) -> None:
        self.entries: dict[str, str] = dict(entries or {})

    @classmethod
    def load(cls, path: str | Path) -> Corpus:
        file = Path(path)
        if not file.is_file():
            return cls()
        with gzip.open(file, "rt", encoding="utf-8") as handle:
            rows = [json.loads(line) for line in handle if line.strip()]
        return cls({row["url"]: row["text"] for row in rows})

    def lines(self) -> list[str]:
        return [
            json.dumps({"url": u, "text": self.entries[u]}, ensure_ascii=False, sort_keys=True)
            for u in sorted(self.entries)
        ]

    def save(self, path: str | Path) -> None:
        file = Path(path)
        file.parent.mkdir(parents=True, exist_ok=True)
        body = "".join(f"{line}\n" for line in self.lines()).encode("utf-8")
        with (
            file.open("wb") as raw,
            gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as handle,
        ):
            handle.write(body)

    @property
    def digest(self) -> str:
        """Of the content, not of the compressed bytes: stable across zlib versions."""
        return hashlib.sha256("\n".join(self.lines()).encode("utf-8")).hexdigest()


class ReplayFetcher:
    """Serves only what the corpus holds."""

    def __init__(self, corpus: Corpus) -> None:
        self.corpus = corpus

    def get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
        text = self.corpus.entries.get(url)
        if text is None:
            raise TrainingError("training.corpus_miss", url=url)
        return text.encode("utf-8")


class RecordingFetcher:
    """Reads the corpus first, then the network, and records what it learned."""

    def __init__(
        self, inner: Fetcher, corpus: Corpus, on_new: Callable[[], None] | None = None
    ) -> None:
        self.inner, self.corpus, self.on_new = inner, corpus, on_new

    def get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
        text = self.corpus.entries.get(url)
        if text is None:
            text = trim(url, self.inner.get(url, headers).decode("utf-8"))
            self.corpus.entries[url] = text
            if self.on_new is not None:
                self.on_new()
        return text.encode("utf-8")


class PatientFetcher:
    """Spaces its requests, and waits then retries when the service limits the rate.

    The spacing applies to the requests it makes, not to the pages the corpus already holds:
    adding a topic to a big curriculum must not make every recorded page wait its turn.
    """

    def __init__(
        self,
        inner: Fetcher,
        sleep: Callable[[float], None] = time.sleep,
        *,
        wait_s: float = PATIENCE_S,
        attempts: int = ATTEMPTS,
        interval_s: float = 0.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.inner, self.sleep, self.wait_s, self.attempts = inner, sleep, wait_s, attempts
        self.interval_s, self.clock = interval_s, clock
        self._last = float("-inf")

    def get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
        for attempt in range(self.attempts):
            self._pace()
            try:
                return self.inner.get(url, headers)
            except ResearchError:
                if attempt == self.attempts - 1:
                    raise
                self.sleep(self.wait_s)
        raise AssertionError("unreachable")  # pragma: no cover

    def _pace(self) -> None:
        wait = self._last + self.interval_s - self.clock()
        if wait > 0:
            self.sleep(wait)
        self._last = self.clock()
