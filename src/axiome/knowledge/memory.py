"""Versioned memory: what Axiome has learned, kept in the repository as sorted text.

The memory is to Axiome what weights are to a model: an artifact built by a
reproducible training run (``axiome.training``), shipped with the package and
verified by SHA-256 before it is used. It is plain sorted JSONL, so every change
is a readable diff in a review.

The repository is public, so what may enter the memory is limited by a whitelist:

* evidence, words and sources coming from Wikidata (CC0) or from the maintainer's
  curriculum, never from the user or from web pages (their text is under other
  licences and records what someone searched for);
* the meta keys that name concepts (``wikidata:``, ``wikidata_concept:``,
  ``gender:``), never the user's name, level profile or digests.

Loading is add-only and idempotent (keyed by the memory digest, like the seed): a
fact dropped by a later memory version stays in databases that already loaded the
older one.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from axiome.core.errors import KnowledgeError
from axiome.knowledge.store import KnowledgeStore
from axiome.reasoning.syntax import parse_atom
from axiome.verification.epistemic import Reliability, Source, SourceKind, Stance

MEMORY_PACKAGE = "axiome.data.memory"
MANIFEST = "manifest.json"
SCHEMA = 1
SOURCES, FACTS, WORDS, META = "sources.jsonl", "facts.jsonl", "words.jsonl", "meta.jsonl"
FILES = (SOURCES, FACTS, WORDS, META)
CURRICULUM_SOURCE = "axiome:curriculum"
SOURCE_PREFIXES = ("wikidata:", CURRICULUM_SOURCE)
META_PREFIXES = ("wikidata:", "wikidata_concept:", "gender:")
DIGEST_KEY = "memory_sha256"
_PERSONAL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|\b\d{9,}\b")


@dataclass(frozen=True, slots=True)
class Memory:
    """The four files of a memory, as sorted JSON lines."""

    files: Mapping[str, tuple[str, ...]]

    def count(self, name: str) -> int:
        return len(self.files[name])


def _line(row: Mapping[str, Any]) -> str:
    return json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _allowed(source_id: str) -> bool:
    return source_id.startswith(SOURCE_PREFIXES)


def export_memory(store: KnowledgeStore) -> Memory:
    """The whitelisted part of a database, sorted and free of personal data."""
    kept: set[str] = set()
    facts: list[str] = []
    for atom, evidence in store.evidence().items():
        for e in evidence:
            if _allowed(e.source.id):
                kept.add(e.source.id)
                facts.append(
                    _line(
                        {
                            "excerpt": e.excerpt,
                            "fact": str(atom),
                            "source": e.source.id,
                            "stance": e.stance.value,
                        }
                    )
                )
    words: list[str] = []
    for language, form, concept, source, gender, proper in store.word_rows():
        if _allowed(source):
            kept.add(source)
            words.append(
                _line(
                    {
                        "concept": concept,
                        "form": form,
                        "gender": gender,
                        "language": language,
                        "proper": proper,
                        "source": source,
                    }
                )
            )
    sources = [
        _line(
            {
                "id": s.id,
                "kind": s.kind.value,
                "name": s.name,
                "organization": s.organization,
                "reliability": s.reliability.name,
                "url": s.url,
            }
        )
        for s in store.sources()
        if s.id in kept
    ]
    meta = [
        _line({"key": key, "value": value})
        for prefix in META_PREFIXES
        for key, value in store.meta_items(prefix)
    ]
    files = {
        SOURCES: tuple(sorted(sources)),
        FACTS: tuple(sorted(facts)),
        WORDS: tuple(sorted(words)),
        META: tuple(sorted(meta)),
    }
    for lines in files.values():
        for line in lines:
            if _PERSONAL.search(line):
                raise KnowledgeError("memory.personal_data", item=line[:80])
    return Memory(files)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _body(lines: Iterable[str]) -> bytes:
    return "".join(f"{line}\n" for line in lines).encode("utf-8")


def _digest(files: Mapping[str, str]) -> str:
    return _sha("".join(f"{name} {files[name]}\n" for name in sorted(files)).encode())


def write_memory(
    directory: str | Path,
    memory: Memory,
    *,
    version: str,
    trained_at: str,
    provenance: Mapping[str, str],
    licenses: Mapping[str, str],
) -> dict[str, Any]:
    """Write the files and their manifest; return the manifest."""
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    hashes: dict[str, str] = {}
    for name in FILES:
        body = _body(memory.files[name])
        (target / name).write_bytes(body)
        hashes[name] = _sha(body)
    manifest: dict[str, Any] = {
        "name": "axiome-memory",
        "schema": SCHEMA,
        "version": version,
        "trained_at": trained_at,
        "digest": _digest(hashes),
        "files": {n: {"sha256": hashes[n], "lines": memory.count(n)} for n in FILES},
        "provenance": dict(sorted(provenance.items())),
        "licenses": dict(sorted(licenses.items())),
    }
    (target / MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", "utf-8"
    )
    return manifest


def default_directory() -> Path:
    return Path(str(resources.files(MEMORY_PACKAGE)))


def _manifest(base: Path) -> dict[str, Any] | None:
    path = base / MANIFEST
    if not path.is_file():
        return None
    try:
        manifest: dict[str, Any] = json.loads(path.read_text("utf-8"))
        if not isinstance(manifest["files"], dict):
            raise KeyError("files")
    except (OSError, ValueError, KeyError) as exc:
        raise KnowledgeError("memory.unreadable", path=str(path)) from exc
    if manifest.get("schema") != SCHEMA:
        raise KnowledgeError(
            "memory.unsupported_schema", found=manifest.get("schema"), expected=SCHEMA
        )
    return manifest


def _check_files(base: Path, manifest: Mapping[str, Any]) -> None:
    hashes: dict[str, str] = {}
    for name in FILES:
        try:
            body = (base / name).read_bytes()
        except OSError as exc:
            raise KnowledgeError("memory.unreadable", path=str(base / name)) from exc
        if _sha(body) != manifest["files"].get(name, {}).get("sha256"):
            raise KnowledgeError("memory.digest_mismatch", file=name)
        hashes[name] = _sha(body)
    if _digest(hashes) != manifest.get("digest"):
        raise KnowledgeError("memory.digest_mismatch", file=MANIFEST)


def _check_rows(rows: Mapping[str, list[dict[str, Any]]]) -> None:
    known = {row["id"] for row in rows[SOURCES]}
    for row in (*rows[FACTS], *rows[WORDS]):
        if row["source"] not in known:
            raise KnowledgeError("memory.unknown_source", source=row["source"])
        if not _allowed(row["source"]):
            raise KnowledgeError("memory.not_allowed", item=row["source"])
    for row in rows[META]:
        if not row["key"].startswith(META_PREFIXES):
            raise KnowledgeError("memory.not_allowed", item=row["key"])


def verify_memory(directory: str | Path) -> dict[str, Any] | None:
    """Check a memory against its manifest; ``None`` when there is no manifest.

    Nothing is loaded without this check: every file hash, the digest, the schema,
    the sources cited and the whitelists are verified.
    """
    base = Path(directory)
    manifest = _manifest(base)
    if manifest is None:
        return None
    _check_files(base, manifest)
    _check_rows(read_rows(base))
    return manifest


def read_rows(directory: str | Path) -> dict[str, list[dict[str, Any]]]:
    base = Path(directory)
    return {
        name: [json.loads(line) for line in (base / name).read_text("utf-8").splitlines() if line]
        for name in FILES
    }


def load_memory(store: KnowledgeStore, directory: str | Path | None = None) -> bool:
    """Import a verified memory into ``store``; ``False`` if absent or already loaded."""
    manifest = verify_memory(directory if directory is not None else default_directory())
    if manifest is None or store.get_meta(DIGEST_KEY) == manifest["digest"]:
        return False
    base = Path(directory) if directory is not None else default_directory()
    rows = read_rows(base)
    at = str(manifest["trained_at"])
    with store.batch():
        for s in rows[SOURCES]:
            store.add_source(
                Source(
                    s["id"],
                    s["name"],
                    SourceKind(s["kind"]),
                    Reliability[s["reliability"]],
                    s["organization"],
                    s["url"],
                )
            )
        for f in rows[FACTS]:
            store.add_evidence(
                parse_atom(f["fact"]), f["source"], Stance(f["stance"]), at, f["excerpt"]
            )
        for w in rows[WORDS]:
            store.add_word(
                w["language"],
                w["form"],
                w["concept"],
                w["source"],
                at,
                gender=w["gender"],
                proper=bool(w["proper"]),
            )
        for m in rows[META]:
            if store.get_meta(m["key"]) is None:  # never overwrite what the user learned
                store.set_meta(m["key"], m["value"])
        store.set_meta(DIGEST_KEY, str(manifest["digest"]))
    return True
