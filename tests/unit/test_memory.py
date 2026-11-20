"""Versioned memory: whitelist export, verified loading, no personal data."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiome.core.clock import FixedClock
from axiome.core.config import Config
from axiome.core.errors import KnowledgeError, StorageError
from axiome.kernel import Kernel
from axiome.knowledge.memory import (
    DIGEST_KEY,
    FACTS,
    FILES,
    META,
    SOURCES,
    _digest,
    _sha,
    default_directory,
    export_memory,
    load_memory,
    verify_memory,
    write_memory,
)
from axiome.knowledge.store import KnowledgeStore
from axiome.reasoning.syntax import parse_atom
from axiome.verification.epistemic import Reliability, Source, SourceKind, Stance, Status

NOW = "2026-11-21T00:00:00+00:00"
WIKIDATA = Source(
    "wikidata:Q7372", "Wikidata", SourceKind.REFERENCE, Reliability.HIGH, "wikidata.org"
)
WEB = Source(
    "web:https://example.org/p", "Web", SourceKind.REFERENCE, Reliability.MEDIUM, "example.org"
)


def learned_kernel() -> Kernel:
    """A kernel holding both what may leave the database and what must not."""
    kernel = Kernel.in_memory(FixedClock(NOW))
    kernel.record(parse_atom("is_a(shark, fish)"), WIKIDATA)
    kernel.record(parse_atom('defined_as(shark, "un poisson")'), WIKIDATA, "un poisson")
    kernel.record(parse_atom('described_as(shark, "page text")'), WEB, "text under CC BY-SA")
    kernel.tell("is_a(unicorn, horse)")  # told by the user
    kernel.store.add_word("fr", "requin", "shark", WIKIDATA.id, NOW, gender="m")
    kernel.store.add_word("fr", "licorne", "unicorn", "user", NOW, gender="f")
    kernel.store.set_meta("wikidata:Q7372", "shark")
    kernel.store.set_meta("wikidata_concept:shark", "Q7372")
    kernel.store.set_meta("gender:fr:requin", "m")
    kernel.store.set_meta("user:name", "Camille")
    kernel.store.set_meta("level:computing", "2")
    return kernel


def write(kernel: Kernel, directory: Path) -> dict[str, object]:
    return write_memory(
        directory,
        export_memory(kernel.store),
        version="0.0.1",
        trained_at=NOW,
        provenance={"curriculum_sha256": "abc"},
        licenses={"wikidata.org": "CC0-1.0"},
    )


def test_export_keeps_only_the_whitelist() -> None:
    memory = export_memory(learned_kernel().store)
    text = "\n".join("\n".join(lines) for lines in memory.files.values())
    assert "shark" in text and "requin" in text
    for forbidden in ("Camille", "unicorn", "licorne", "page text", "example.org", "level:"):
        assert forbidden not in text
    assert memory.count(SOURCES) == 1  # the user, the web and the seed are not exported


def test_export_refuses_personal_data() -> None:
    kernel = Kernel.in_memory(FixedClock(NOW))
    kernel.record(parse_atom('defined_as(x, "écrire à nom.prenom@example.org")'), WIKIDATA)
    with pytest.raises(KnowledgeError, match="personal data"):
        export_memory(kernel.store)


def test_export_is_sorted_and_deterministic(tmp_path: Path) -> None:
    kernel = learned_kernel()
    first, second = tmp_path / "a", tmp_path / "b"
    write(kernel, first)
    write(kernel, second)
    for name in FILES:
        assert (first / name).read_bytes() == (second / name).read_bytes()
    lines = (first / FACTS).read_text("utf-8").splitlines()
    assert lines == sorted(lines)


def test_round_trip_keeps_facts_words_and_statuses(tmp_path: Path) -> None:
    write(learned_kernel(), tmp_path)
    fresh = Kernel.in_memory(FixedClock(NOW))
    assert load_memory(fresh.store, tmp_path) is True
    state = fresh.state
    assessment = state.assessments[parse_atom("is_a(shark, fish)")]
    assert assessment.status is Status.PLAUSIBLE  # one reliable source, as in the original
    assert [w.form for w in fresh.store.words("fr")] == ["requin"]
    assert fresh.store.get_meta("wikidata_concept:shark") == "Q7372"
    assert fresh.store.get_meta("user:name") is None


def test_loading_is_idempotent_and_keyed_by_digest(tmp_path: Path) -> None:
    manifest = write(learned_kernel(), tmp_path)
    store = KnowledgeStore()
    assert load_memory(store, tmp_path) is True
    assert store.get_meta(DIGEST_KEY) == manifest["digest"]
    assert load_memory(store, tmp_path) is False


def test_loading_never_overwrites_what_the_user_learned(tmp_path: Path) -> None:
    write(learned_kernel(), tmp_path)
    store = KnowledgeStore()
    store.set_meta("wikidata_concept:shark", "Q999")
    load_memory(store, tmp_path)
    assert store.get_meta("wikidata_concept:shark") == "Q999"


def test_no_manifest_means_no_memory(tmp_path: Path) -> None:
    assert verify_memory(tmp_path) is None
    assert load_memory(KnowledgeStore(), tmp_path) is False


def test_a_modified_file_is_refused(tmp_path: Path) -> None:
    write(learned_kernel(), tmp_path)
    path = tmp_path / FACTS
    path.write_text(path.read_text("utf-8").replace("shark", "sharc"), "utf-8")
    with pytest.raises(KnowledgeError, match="digest"):
        load_memory(KnowledgeStore(), tmp_path)


def test_a_missing_file_and_a_broken_manifest_are_refused(tmp_path: Path) -> None:
    write(learned_kernel(), tmp_path)
    (tmp_path / META).unlink()
    with pytest.raises(KnowledgeError, match="unreadable"):
        verify_memory(tmp_path)
    (tmp_path / "manifest.json").write_text("{not json", "utf-8")
    with pytest.raises(KnowledgeError, match="unreadable"):
        verify_memory(tmp_path)


def test_an_unsupported_schema_is_refused(tmp_path: Path) -> None:
    write(learned_kernel(), tmp_path)
    path = tmp_path / "manifest.json"
    manifest = json.loads(path.read_text("utf-8"))
    manifest["schema"] = 99
    path.write_text(json.dumps(manifest), "utf-8")
    with pytest.raises(KnowledgeError, match="version"):
        verify_memory(tmp_path)


def _forge(directory: Path, name: str, extra: dict[str, object]) -> None:
    """Append a row and recompute every hash: the manifest is then consistent."""
    path = directory / name
    path.write_text(path.read_text("utf-8") + json.dumps(extra) + "\n", "utf-8")
    manifest_path = directory / "manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8"))
    hashes = {n: _sha((directory / n).read_bytes()) for n in FILES}
    for n in FILES:
        manifest["files"][n]["sha256"] = hashes[n]
    manifest["digest"] = _digest(hashes)
    manifest_path.write_text(json.dumps(manifest), "utf-8")


def test_a_forged_memory_cannot_inject_personal_keys(tmp_path: Path) -> None:
    write(learned_kernel(), tmp_path)
    _forge(tmp_path, META, {"key": "user:name", "value": "x"})
    with pytest.raises(KnowledgeError, match="disallowed"):
        verify_memory(tmp_path)


def test_a_forged_memory_cannot_cite_a_user_source(tmp_path: Path) -> None:
    write(learned_kernel(), tmp_path)
    forged = {"id": "user", "kind": "user", "name": "u", "organization": "u", "reliability": "LOW"}
    _forge(tmp_path, SOURCES, {**forged, "url": ""})
    _forge(
        tmp_path,
        FACTS,
        {"fact": "is_a(a, b)", "source": "user", "stance": "supports", "excerpt": ""},
    )
    with pytest.raises(KnowledgeError, match="disallowed"):
        verify_memory(tmp_path)


def test_a_fact_citing_an_absent_source_is_refused(tmp_path: Path) -> None:
    write(learned_kernel(), tmp_path)
    row = {"fact": "is_a(a, b)", "source": "wikidata:Q1", "stance": "supports", "excerpt": ""}
    _forge(tmp_path, FACTS, row)
    with pytest.raises(KnowledgeError, match="missing"):
        verify_memory(tmp_path)


def test_kernel_open_loads_the_memory_unless_disabled(tmp_path: Path) -> None:
    memory = tmp_path / "memory"
    write(learned_kernel(), memory)
    on = Config(db_path=":memory:", memory_dir=str(memory))
    assert Kernel.open(on).store.get_meta("wikidata_concept:shark") == "Q7372"
    off = Config(db_path=":memory:", memory_dir=str(memory), use_memory=False)
    assert Kernel.open(off).store.get_meta("wikidata_concept:shark") is None


def test_config_reads_the_memory_settings_from_the_environment() -> None:
    config = Config.from_env({"AXIOME_MEMORY": "off", "AXIOME_MEMORY_DIR": "/data/mem"})
    assert (config.use_memory, config.memory_dir) == (False, "/data/mem")
    assert Config.from_env({}).use_memory is True


def test_the_shipped_memory_is_consistent() -> None:
    """Whatever is in the package must verify (an empty directory is allowed)."""
    verify_memory(default_directory())


def test_batch_commits_once_and_rolls_back_on_error() -> None:
    store = KnowledgeStore()
    store.add_source(WIKIDATA)
    with pytest.raises(RuntimeError), store.batch():
        store.add_evidence(parse_atom("is_a(a, b)"), WIKIDATA.id, Stance.SUPPORTS, NOW)
        raise RuntimeError("boom")
    assert store.evidence() == {}
    with store.batch():
        store.add_evidence(parse_atom("is_a(a, b)"), WIKIDATA.id, Stance.SUPPORTS, NOW)
    assert len(store.evidence()) == 1


def test_batch_reports_a_database_error() -> None:
    store = KnowledgeStore()
    with pytest.raises(StorageError), store.batch():
        store._db.execute("INSERT INTO no_such_table VALUES (1)")
