"""One training run: a curriculum and a corpus in, a verified memory out.

The run is deterministic: a fixed clock, a corpus replayed instead of the network, the
same curriculum, the same memory. It fails closed: an item that does not carry the
expected labels, a frozen bench that changed, a missing response all stop the run
rather than put something unchecked into the memory.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axiome import __version__
from axiome.core.clock import FixedClock
from axiome.core.errors import TrainingError
from axiome.dialogue.events import Thinking
from axiome.dialogue.layout import render
from axiome.dialogue.session import Session
from axiome.i18n import t
from axiome.kernel import Kernel
from axiome.knowledge.memory import (
    CURRICULUM_SOURCE,
    META,
    WORDS,
    Memory,
    export_memory,
    write_memory,
)
from axiome.knowledge.wikidata import (
    META_CONCEPT,
    POLITE_INTERVAL_S,
    Entity,
    Librarian,
    Wikidata,
)
from axiome.language.pack import load_pack
from axiome.perception.normalize import fold
from axiome.reasoning.terms import Atom, Literal
from axiome.research.fetch import Fetcher, HttpFetcher
from axiome.training.corpus import Corpus, PatientFetcher, RecordingFetcher, ReplayFetcher
from axiome.training.curriculum import Curriculum, Topic, load_curriculum
from axiome.verification.epistemic import Reliability, Source, SourceKind

FREEZE = "FREEZE"
SEED_OWNER = "axiome:seed"  # meta value that reserves a hand-written name; never exported
SAVE_EVERY = 10  # new pages between two saves of the corpus while recording
LANGUAGES = ("fr", "en")
LICENSES = {"axiome-curriculum": "Apache-2.0", "wikidata.org": "CC0-1.0"}
TEACHER = Source(
    CURRICULUM_SOURCE,
    "Axiome maintainer curriculum",
    SourceKind.USER,
    Reliability.LOW,
    "axiome-curriculum",
)
_FROZEN = re.compile(r"^sha256 (\S+) ([0-9a-f]{64})$", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class TopicReport:
    qid: str
    concept: str
    concepts: int
    facts: int
    words: int
    reached: tuple[str, ...]  # goals linked by a path of classes
    missed: tuple[str, ...]  # goals with no path found


@dataclass(frozen=True, slots=True)
class TrainingReport:
    manifest: Mapping[str, Any]
    topics: tuple[TopicReport, ...]
    dropped_words: tuple[str, ...]  # learned words that would hide a curated word
    seed_merges: tuple[str, ...]  # learned concepts that are also seed concepts
    teachings: tuple[tuple[str, str], ...]  # (what was said, what Axiome answered)

    def as_json(self) -> str:
        data = {
            "digest": self.manifest["digest"],
            "files": self.manifest["files"],
            "topics": [_plain(t) for t in self.topics],
            "dropped_words": list(self.dropped_words),
            "seed_merges": list(self.seed_merges),
            "teachings": [list(t) for t in self.teachings],
        }
        return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)


def _plain(topic: TopicReport) -> dict[str, Any]:
    return {
        "qid": topic.qid,
        "concept": topic.concept,
        "concepts": topic.concepts,
        "facts": topic.facts,
        "words": topic.words,
        "reached": list(topic.reached),
        "missed": list(topic.missed),
    }


def frozen_digests(evals_dir: str | Path | None) -> dict[str, str]:
    """Verify every ``FREEZE`` file under ``evals_dir``; the digests of the benches they pin."""
    found: dict[str, str] = {}
    if evals_dir is None:
        return found
    for freeze in sorted(Path(evals_dir).glob(f"*/{FREEZE}")):
        for name, digest in _FROZEN.findall(freeze.read_text("utf-8")):
            path = freeze.parent / name
            actual = _file_sha(path)
            if actual != digest:
                raise TrainingError("training.frozen_changed", file=str(path))
            found[f"frozen:{freeze.parent.name}/{name}"] = digest
    return found


def _file_sha(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise TrainingError("training.frozen_changed", file=str(path)) from exc


def _expect(wikidata: Wikidata, qid: str, labels: Mapping[str, str]) -> Entity:
    """The item, which must exist and carry the labels the curriculum was written against."""
    item = wikidata.entities([qid]).get(qid)
    if item is None:
        raise TrainingError("training.missing_item", qid=qid)
    for lang, wanted in labels.items():
        if wanted and fold(item.labels.get(lang, "")).strip() != fold(wanted).strip():
            raise TrainingError(
                "training.label_mismatch",
                qid=qid,
                expected=f"{lang}={wanted}",
                found=item.labels.get(lang, "-"),
            )
    return item


def _entails(librarian: Librarian, child: str, parent: str) -> bool:
    """Can the kernel derive ``is_a(child, parent)``, with what it learned and what it was given?"""
    query = (Literal(Atom("is_a", (child, parent))),)
    return bool(librarian.kernel.state.model.query(query))


def _learn(librarian: Librarian, wikidata: Wikidata, topic: Topic, lineage: int) -> TopicReport:
    _expect(wikidata, topic.qid, {"fr": topic.fr, "en": topic.en})
    result = librarian.learn_item(topic.qid, "fr", topic.depth)
    if result.concept is None:
        raise TrainingError("training.missing_item", qid=topic.qid)
    concepts, facts, words = len(result.concepts), result.facts, result.words
    for lang, form in topic.names:
        words += librarian.add_name(result.concept, form, lang, CURRICULUM_SOURCE)
    reached: list[str] = []
    missed: list[str] = []
    here = topic.qid
    for goal in topic.goals:  # most specific first: each one is linked from the last one reached
        target = _expect(wikidata, goal.qid, {"en": goal.en})
        wanted = librarian.concept_for(target)
        if wanted is not None and not _entails(librarian, result.concept, wanted):
            linked = librarian.connect(here, goal.qid, "fr", lineage)
            if linked.concept is not None:
                here = linked.end  # the item reached, which may be another one of the same name
            concepts += len(linked.concepts)
            facts += linked.facts
            words += linked.words
        elif wanted is not None:
            here = goal.qid  # already known (by what Axiome was given, or by an earlier goal)
        reached_it = wanted is not None and _entails(librarian, result.concept, wanted)
        (reached if reached_it else missed).append(goal.en)
    return TopicReport(
        topic.qid, result.concept, concepts, facts, words, tuple(reached), tuple(missed)
    )


def _drop_colliding(memory: Memory) -> tuple[Memory, tuple[str, ...]]:
    """Drop learned words that would hide another word, so that no spoken form is ambiguous.

    A hand-written word wins ("pile" stays the stack); between two learned concepts the
    plainer name wins ("poisson" is `fish`, not `fish_as_food`).
    """
    packs = {code: load_pack(code) for code in LANGUAGES}
    rows = [json.loads(line) for line in memory.files[WORDS]]
    owner: dict[tuple[str, str], str] = {}
    for row in sorted(rows, key=lambda r: (len(r["concept"]), r["concept"])):
        owner.setdefault((row["language"], fold(row["form"])), row["concept"])
    kept: list[str] = []
    dropped: list[str] = []
    for line, row in zip(memory.files[WORDS], rows, strict=True):
        pack = packs.get(row["language"])
        curated = pack.lexicon.lookup(row["form"]) if pack else ()
        rival = owner[(row["language"], fold(row["form"]))]
        if (curated and row["concept"] not in curated) or rival != row["concept"]:
            by = ", ".join(curated) if curated and row["concept"] not in curated else rival
            dropped.append(f"{row['language']}:{row['form']} ({row['concept']} / {by})")
        else:
            kept.append(line)
    meta = tuple(
        line for line in memory.files[META] if json.loads(line)["value"] != SEED_OWNER
    )  # the reservations are the run's own bookkeeping
    files = {**memory.files, WORDS: tuple(kept), META: meta}
    return Memory(files), tuple(sorted(dropped))


def _seed_names(kernel: Kernel) -> frozenset[str]:
    """Every name the hand-written knowledge uses (concepts, but also its other arguments)."""
    seed: set[str] = set()
    for atom, evidence in kernel.store.evidence().items():
        if any(
            e.source.id.startswith("axiome:") and e.source.id != CURRICULUM_SOURCE for e in evidence
        ):
            seed.update(str(arg) for arg in atom.args)
    return frozenset(seed)


def _reserve(kernel: Kernel, approved: Iterable[str]) -> None:
    """Hand-written names stay theirs: a learned item with the same name gets a suffixed one.

    "tree" is a data structure for the hand-written knowledge; the oak's class must not
    become that concept. Only the names the curriculum approves are shared.
    """
    for name in sorted(_seed_names(kernel) - set(approved)):
        kernel.store.set_meta(META_CONCEPT + name, SEED_OWNER)


def _seed_merges(kernel: Kernel) -> tuple[str, ...]:
    """Learned concepts that carry the name of a hand-written one: they share its facts."""
    learned = {
        key.split(":", 1)[1]
        for key, owner in kernel.store.meta_items(META_CONCEPT)
        if owner != SEED_OWNER
    }
    return tuple(sorted(_seed_names(kernel) & learned))


def _teach(kernel: Kernel, curriculum: Curriculum) -> tuple[tuple[str, str], ...]:
    sessions: dict[str, Session] = {}
    said: list[tuple[str, str]] = []
    for item in curriculum.teachings:
        session = sessions.setdefault(
            item.lang, Session(kernel, item.lang, None, teacher=CURRICULUM_SOURCE)
        )
        events = [e for e in session.respond(item.turn) if not isinstance(e, Thinking)]
        said.append((item.turn, render(events)))
    return tuple(said)


def _source(
    corpus: Corpus, path: str | Path, fetcher: Fetcher | None, sleep: Callable[[float], None]
) -> Fetcher:
    """The network, patiently, writing every few new pages to the corpus."""
    fresh = 0

    def noted() -> None:
        nonlocal fresh
        fresh += 1
        if fresh % SAVE_EVERY == 0:
            corpus.save(path)

    patient = PatientFetcher(fetcher or HttpFetcher(), sleep, interval_s=POLITE_INTERVAL_S)
    return RecordingFetcher(patient, corpus, noted)


def train(
    curriculum_dir: str | Path,
    corpus_path: str | Path,
    out_dir: str | Path,
    *,
    evals_dir: str | Path | None = None,
    record: bool = False,
    fetcher: Fetcher | None = None,
    sleep: Callable[[float], None] = time.sleep,
    progress: Callable[[str], None] | None = None,
) -> TrainingReport:
    """Train on the curriculum and write the memory to ``out_dir``."""
    curriculum = load_curriculum(curriculum_dir)
    frozen = frozen_digests(evals_dir)
    corpus = Corpus.load(corpus_path)
    source = _source(corpus, corpus_path, fetcher, sleep) if record else ReplayFetcher(corpus)
    wikidata = Wikidata(source, LANGUAGES, interval_s=0.0, sleep=sleep)  # pacing: see _source
    kernel = Kernel.in_memory(FixedClock(curriculum.trained_at))
    kernel.store.add_source(TEACHER)
    _reserve(kernel, curriculum.merges)
    librarian = Librarian(kernel, wikidata)
    topics: list[TopicReport] = []
    try:
        for done, topic in enumerate(curriculum.topics, 1):
            topics.append(_learn(librarian, wikidata, topic, curriculum.lineage))
            if progress is not None:
                progress(
                    t(
                        "training.progress",
                        done=done,
                        total=len(curriculum.topics),
                        qid=topic.qid,
                        label=topic.en,
                        facts=topics[-1].facts,
                        words=topics[-1].words,
                        pages=len(corpus.entries),
                    )
                )
    finally:
        if record:
            corpus.save(corpus_path)  # an interrupted run keeps what it already fetched
    teachings = _teach(kernel, curriculum)
    merges = _seed_merges(kernel)
    unapproved = sorted(set(merges) - set(curriculum.merges))
    if unapproved:  # a learned item that takes the name of a hand-written concept shares its facts
        raise TrainingError("training.unapproved_merge", names=", ".join(unapproved))
    memory, dropped = _drop_colliding(export_memory(kernel.store))
    manifest = write_memory(
        out_dir,
        memory,
        version=curriculum.version,
        trained_at=curriculum.trained_at,
        provenance={
            "axiome_version": __version__,
            "corpus_sha256": corpus.digest,
            "curriculum_sha256": curriculum.digest,
            "topics": str(len(curriculum.topics)),
            **frozen,
        },
        licenses=LICENSES,
    )
    return TrainingReport(manifest, tuple(topics), dropped, merges, teachings)


def is_stale(manifest: Mapping[str, Any], fresh: Mapping[str, Any]) -> str | None:
    """Why the shipped memory differs from what training produces now, or ``None``."""
    if manifest["digest"] != fresh["digest"]:
        return "digest"
    for key in ("curriculum_sha256", "corpus_sha256"):
        if manifest["provenance"].get(key) != fresh["provenance"].get(key):
            return key
    return None
