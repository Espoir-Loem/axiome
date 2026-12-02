"""Training runs: deterministic memory, quality gates, frozen benches, the command line."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from axiome.core.errors import TrainingError
from axiome.knowledge.memory import FACTS, FILES, WORDS, Memory, read_rows, verify_memory
from axiome.training import __main__ as cli
from axiome.training.corpus import Corpus
from axiome.training.run import _drop_colliding, frozen_digests, is_stale, train
from tests.training_support import LION, curriculum
from tests.wikidata_fake import ITEMS, FakeWikidata


def recorded(tmp_path: Path, topics: list[dict[str, object]], **kwargs: object) -> Path:
    """Record a corpus from the fake Wikidata; returns the corpus path."""
    corpus = tmp_path / "corpus.jsonl.gz"
    cur = curriculum(tmp_path / "cur", topics, kwargs.get("teachings"))  # type: ignore[arg-type]
    train(cur, corpus, tmp_path / "rec", record=True, fetcher=FakeWikidata(), sleep=lambda s: None)
    return corpus


class Spy:
    """Keeps what the network answered, untouched."""

    def __init__(self, inner: FakeWikidata) -> None:
        self.inner = inner
        self.raw: dict[str, str] = {}

    def get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
        body = self.inner.get(url, headers)
        self.raw[url] = body.decode("utf-8")
        return body


class Fat(FakeWikidata):
    """The fake with the clutter of real responses: references, identifiers, odd statements."""

    def get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
        data = json.loads(super().get(url, headers))
        for raw in data.get("entities", {}).values():
            claims = raw.get("claims")
            if claims is None:
                continue
            for statements in claims.values():
                for statement in statements:
                    statement["hash"] = "0abc"
                    statement["references"] = [
                        {"snaks": {"P248": [{"datavalue": {"value": {"id": "Q1"}}}]}}
                    ]
                    statement["qualifiers"] = {"P642": [{"datavalue": {"value": {"id": "Q2"}}}]}
            claims["P646"] = [{"mainsnak": {"datavalue": {"value": "/m/0abc"}}, "rank": "normal"}]
            claims["P8000"] = [
                {"mainsnak": {"datavalue": {"value": {"id": "Q9"}}}, "rank": "normal"}
            ]
            claims.setdefault("P279", []).append(
                {"mainsnak": {"snaktype": "somevalue"}, "rank": "normal"}
            )
            raw["sitelinks"] = {"frwiki": {"title": "x"}}
            raw["lastrevid"] = 123
        return json.dumps(data).encode("utf-8")


def test_trimmed_responses_give_the_same_memory_as_full_ones(tmp_path: Path) -> None:
    cur = curriculum(tmp_path / "cur", [LION])
    spy = Spy(Fat())
    kept = tmp_path / "trimmed.gz"
    train(cur, kept, tmp_path / "rec", record=True, fetcher=spy, sleep=lambda s: None)
    Corpus(spy.raw).save(tmp_path / "full.gz")
    full = train(cur, tmp_path / "full.gz", tmp_path / "full")
    small = train(cur, kept, tmp_path / "small")
    for name in FILES:
        assert (tmp_path / "full" / name).read_bytes() == (tmp_path / "small" / name).read_bytes()
    assert full.manifest["digest"] == small.manifest["digest"]
    assert sum(map(len, Corpus.load(kept).entries.values())) < sum(map(len, spy.raw.values())) / 3


# -- training runs -----------------------------------------------------------------------
def test_a_replayed_run_gives_the_same_memory_as_the_recorded_one(tmp_path: Path) -> None:
    corpus = recorded(tmp_path, [LION])
    first = train(tmp_path / "cur", corpus, tmp_path / "one")
    second = train(tmp_path / "cur", corpus, tmp_path / "two")
    assert first.manifest["digest"] == second.manifest["digest"]
    recording = (tmp_path / "rec" / FACTS).read_bytes()
    assert recording == (tmp_path / "one" / FACTS).read_bytes()
    for name in FILES:
        assert (tmp_path / "one" / name).read_bytes() == (tmp_path / "two" / name).read_bytes()
    assert verify_memory(tmp_path / "one") is not None


def test_the_memory_holds_the_class_path_names_and_provenance(tmp_path: Path) -> None:
    corpus = recorded(tmp_path, [LION])
    report = train(tmp_path / "cur", corpus, tmp_path / "out")
    rows = read_rows(tmp_path / "out")
    facts = {row["fact"] for row in rows[FACTS]}
    assert "is_a(lion, panthera)" in facts and "is_a(felidae, mammal)" in facts
    words = {(w["language"], w["form"], w["source"]) for w in rows[WORDS]}
    assert ("fr", "lion d'Afrique", "axiome:curriculum") in words
    assert report.topics[0].reached == ("mammal",) and report.topics[0].missed == ()
    assert "mammal" in report.seed_merges  # shares the name of a curated concept
    provenance = report.manifest["provenance"]
    assert provenance["topics"] == "1" and len(provenance["corpus_sha256"]) == 64
    assert "digest" in json.loads(report.as_json())


def test_a_hand_written_name_is_not_shared_unless_the_recipe_approves(tmp_path: Path) -> None:
    corpus = recorded(tmp_path, [LION])
    recipe = tmp_path / "cur" / "recipe.json"
    recipe.write_text(json.dumps({**json.loads(recipe.read_text("utf-8")), "merges": []}), "utf-8")
    report = train(tmp_path / "cur", corpus, tmp_path / "out")
    assert report.seed_merges == ()  # "mammal" stays the hand-written concept
    rows = read_rows(tmp_path / "out")
    assert any("mammal_q" in row["fact"] for row in rows[FACTS])  # the learned one is apart
    assert not any(row["value"] == "axiome:seed" for row in rows["meta.jsonl"])


def test_a_goal_the_kernel_already_derives_is_reached_without_a_new_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(ITEMS, "Q40", ("animal", "animal", "", [], [], []))
    topic = {**LION, "goals": [{"qid": "Q7", "en": "mammal"}, {"qid": "Q40", "en": "animal"}]}
    cur = curriculum(tmp_path / "cur", [topic])
    recipe = tmp_path / "cur" / "recipe.json"
    recipe.write_text(
        json.dumps({**json.loads(recipe.read_text("utf-8")), "merges": ["animal", "mammal"]}),
        "utf-8",
    )
    corpus = tmp_path / "corpus.jsonl.gz"
    report = train(
        cur, corpus, tmp_path / "out", record=True, fetcher=FakeWikidata(), sleep=lambda s: None
    )
    assert report.topics[0].reached == ("mammal", "animal")  # a mammal is a vertebrate, an animal
    facts = {row["fact"] for row in read_rows(tmp_path / "out")[FACTS]}
    assert not any(f.endswith(", animal)") for f in facts)  # nothing was fetched to say it


def test_goals_are_chained_through_the_item_actually_reached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # "mammal" is two items: the class (Q7) and the taxon (Q6) the lion climbs to; only the
    # taxon points on, to a "creature": the second goal must be linked from there.
    monkeypatch.setitem(ITEMS, "Q6", ("mammifères", "mammal", "", [], ["Q16521"], ["Q41"]))
    monkeypatch.setitem(ITEMS, "Q41", ("créature", "creature", "", [], [], []))
    topic = {**LION, "goals": [{"qid": "Q7", "en": "mammal"}, {"qid": "Q41", "en": "creature"}]}
    cur = curriculum(tmp_path / "cur", [topic])
    corpus = tmp_path / "corpus.jsonl.gz"
    report = train(
        cur, corpus, tmp_path / "out", record=True, fetcher=FakeWikidata(), sleep=lambda s: None
    )
    assert report.topics[0].reached == ("mammal", "creature") and not report.topics[0].missed
    facts = {row["fact"] for row in read_rows(tmp_path / "out")[FACTS]}
    assert "is_a(mammal, creature)" in facts


def test_a_goal_without_a_path_is_reported_not_invented(tmp_path: Path) -> None:
    topic = {**LION, "goals": [{"qid": "Q2", "en": "astronomical object"}]}
    corpus = recorded(tmp_path, [topic])
    report = train(tmp_path / "cur", corpus, tmp_path / "out")
    assert report.topics[0].missed == ("astronomical object",)


@pytest.mark.parametrize(
    ("change", "match"),
    [({"en": "tiger"}, "labels"), ({"qid": "Q404"}, "not found"), ({"fr": "tigre"}, "labels")],
)
def test_an_item_with_the_wrong_labels_stops_the_run(
    tmp_path: Path, change: dict[str, str], match: str
) -> None:
    cur = curriculum(tmp_path / "cur", [{**LION, **change}])
    with pytest.raises(TrainingError, match=match):
        train(cur, tmp_path / "c.gz", tmp_path / "out", record=True, fetcher=FakeWikidata())


def test_a_learned_word_never_hides_a_curated_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(ITEMS, "Q50", ("pile", "battery", "source d'énergie", [], [], []))
    topic = {"qid": "Q50", "fr": "pile", "en": "battery"}
    corpus = recorded(tmp_path, [topic])
    report = train(tmp_path / "cur", corpus, tmp_path / "out")
    assert any(w.startswith("fr:pile") for w in report.dropped_words)
    forms = {w["form"] for w in read_rows(tmp_path / "out")[WORDS] if w["language"] == "fr"}
    assert "pile" not in forms  # "pile" stays the stack


def test_between_two_learned_concepts_the_plainer_name_keeps_the_word() -> None:
    def row(concept: str) -> str:
        return json.dumps({"concept": concept, "form": "poisson", "language": "fr"})

    files = {name: () for name in FILES}
    memory, dropped = _drop_colliding(Memory({**files, WORDS: (row("fish_as_food"), row("fish"))}))
    assert [json.loads(line)["concept"] for line in memory.files[WORDS]] == ["fish"]
    assert dropped == ("fr:poisson (fish_as_food / fish)",)


def test_teachings_are_replayed_as_the_curriculum_not_as_the_user(tmp_path: Path) -> None:
    said = [{"lang": "fr", "turn": "le lion est un animal"}]
    corpus = recorded(tmp_path, [LION], teachings=said)
    report = train(tmp_path / "cur", corpus, tmp_path / "out")
    assert report.teachings[0][1].startswith("Noté")
    rows = read_rows(tmp_path / "out")
    taught = [r for r in rows[FACTS] if r["fact"] == "is_a(lion, animal)"]
    assert [r["source"] for r in taught] == ["axiome:curriculum"]
    assert all(r["source"] != "user" for r in rows[FACTS])


# -- frozen benches ----------------------------------------------------------------------
def freeze(evals: Path, content: bytes, digest: str | None = None) -> None:
    bench = evals / "heldout9"
    bench.mkdir(parents=True)
    (bench / "heldout9.jsonl").write_bytes(content)
    sha = digest or hashlib.sha256(content).hexdigest()
    (bench / "FREEZE").write_text(f"# frozen\nsha256 heldout9.jsonl {sha}\n", "utf-8")


def test_a_bench_changed_after_its_freeze_stops_training(tmp_path: Path) -> None:
    freeze(tmp_path / "evals", b"{}\n")
    assert list(frozen_digests(tmp_path / "evals")) == ["frozen:heldout9/heldout9.jsonl"]
    (tmp_path / "evals" / "heldout9" / "heldout9.jsonl").write_bytes(b'{"edited":1}\n')
    with pytest.raises(TrainingError, match="changed"):
        frozen_digests(tmp_path / "evals")
    assert frozen_digests(None) == {}


def test_a_missing_frozen_file_stops_training(tmp_path: Path) -> None:
    freeze(tmp_path / "evals", b"{}\n")
    (tmp_path / "evals" / "heldout9" / "heldout9.jsonl").unlink()
    with pytest.raises(TrainingError, match="changed"):
        frozen_digests(tmp_path / "evals")


def test_the_frozen_digests_are_part_of_the_provenance(tmp_path: Path) -> None:
    corpus = recorded(tmp_path, [LION])
    freeze(tmp_path / "evals", b"{}\n")
    report = train(tmp_path / "cur", corpus, tmp_path / "out", evals_dir=tmp_path / "evals")
    assert "frozen:heldout9/heldout9.jsonl" in report.manifest["provenance"]


# -- staleness ---------------------------------------------------------------------------
def test_staleness_compares_the_digest_and_the_inputs() -> None:
    base = {"digest": "d", "provenance": {"curriculum_sha256": "c", "corpus_sha256": "k"}}
    assert is_stale(base, base) is None
    assert is_stale(base, {**base, "digest": "x"}) == "digest"
    other = {"digest": "d", "provenance": {"curriculum_sha256": "z", "corpus_sha256": "k"}}
    assert is_stale(base, other) == "curriculum_sha256"
    other = {"digest": "d", "provenance": {"curriculum_sha256": "c", "corpus_sha256": "z"}}
    assert is_stale(base, other) == "corpus_sha256"


# -- command line ------------------------------------------------------------------------
def test_cli_train_then_check_then_stale(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corpus = recorded(tmp_path, [LION])
    common = ["--curriculum", str(tmp_path / "cur"), "--corpus", str(corpus), "--evals", ""]
    out = tmp_path / "memory"
    assert cli.main(["train", *common, "--out", str(out)]) == 0
    assert "digest" in json.loads(capsys.readouterr().out)
    assert cli.main(["check", *common, "--memory", str(out)]) == 0
    assert capsys.readouterr().out.startswith("ok ")
    (tmp_path / "cur" / "topics.jsonl").write_text("", "utf-8")  # the curriculum moved on
    assert cli.main(["check", *common, "--memory", str(out)]) == 1
    assert "digest" in capsys.readouterr().err
    assert cli.main(["check", *common, "--memory", str(tmp_path / "nowhere")]) == 1
