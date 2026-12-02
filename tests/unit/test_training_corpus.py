"""Training inputs: the curriculum, and the corpus of recorded Wikidata responses."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from axiome.core.errors import ResearchError, TrainingError
from axiome.knowledge.wikidata import _claim_ids
from axiome.training.corpus import Corpus, PatientFetcher, RecordingFetcher, ReplayFetcher, trim
from axiome.training.curriculum import load_curriculum
from tests.training_support import LION, curriculum


# -- curriculum --------------------------------------------------------------------------
def test_curriculum_is_read_and_its_digest_follows_its_content(tmp_path: Path) -> None:
    cur = curriculum(tmp_path, [LION], [{"lang": "fr", "turn": "le lion est un animal"}])
    loaded = load_curriculum(cur)
    assert loaded.version == "0.0.1" and loaded.topics[0].qid == "Q3"
    assert loaded.topics[0].names == (("fr", "lion d'Afrique"),)
    assert loaded.topics[0].goals[0].en == "mammal" and loaded.teachings[0].lang == "fr"
    (cur / "topics.jsonl").write_text("", "utf-8")
    assert load_curriculum(cur).digest != loaded.digest


@pytest.mark.parametrize("broken", ["duplicate", "recipe", "json", "topic"])
def test_a_broken_curriculum_is_refused(tmp_path: Path, broken: str) -> None:
    cur = curriculum(tmp_path, [LION, LION] if broken == "duplicate" else [LION])
    if broken == "recipe":
        (cur / "recipe.json").write_text("{}", "utf-8")
    if broken == "json":
        (cur / "topics.jsonl").write_text("{oops\n", "utf-8")
    if broken == "topic":
        (cur / "topics.jsonl").write_text('{"fr": "sans identifiant"}\n', "utf-8")
    with pytest.raises(TrainingError, match="curriculum"):
        load_curriculum(cur)


# -- corpus ------------------------------------------------------------------------------
def test_corpus_round_trip_is_reproducible_and_order_independent(tmp_path: Path) -> None:
    a = Corpus({"https://x/1": '{"a":1}', "https://x/2": '{"b":2}'})
    b = Corpus({"https://x/2": '{"b":2}', "https://x/1": '{"a":1}'})
    assert a.digest == b.digest
    a.save(tmp_path / "a.gz")
    b.save(tmp_path / "b.gz")
    assert (tmp_path / "a.gz").read_bytes() == (tmp_path / "b.gz").read_bytes()
    assert Corpus.load(tmp_path / "a.gz").entries == a.entries
    assert Corpus.load(tmp_path / "missing.gz").entries == {}


def test_replay_fails_on_a_page_the_corpus_lacks() -> None:
    with pytest.raises(TrainingError, match="corpus"):
        ReplayFetcher(Corpus()).get("https://x/none")


def test_recording_reads_the_network_once_and_compacts_the_json() -> None:
    corpus, seen = Corpus(), []

    class Inner:
        def get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
            seen.append(url)
            return b'{ "b": 1,\n "a": 2 }'

    recorder = RecordingFetcher(Inner(), corpus, on_new=lambda: seen.append("new"))
    assert recorder.get("https://x/1") == b'{"a":2,"b":1}'
    assert recorder.get("https://x/1") == b'{"a":2,"b":1}'
    assert seen == ["https://x/1", "new"]


def test_patient_fetcher_spaces_what_it_requests() -> None:
    now, waits = [0.0], []

    class Fast:
        def get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
            return b"{}"

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        now[0] += seconds

    fetcher = PatientFetcher(Fast(), sleep, interval_s=0.5, clock=lambda: now[0])
    for url in "abc":
        fetcher.get(url)
    assert waits == [0.5, 0.5]  # the first request goes at once


def test_patient_fetcher_waits_then_gives_up() -> None:
    waits: list[float] = []
    calls = {"n": 0}

    class Flaky:
        def get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
            calls["n"] += 1
            if calls["n"] < 3:
                raise ResearchError("research.fetch_failed", url=url, detail="429")
            return b"{}"

    assert PatientFetcher(Flaky(), waits.append, wait_s=7, attempts=5).get("u") == b"{}"
    assert waits == [7, 7]

    class Down:
        def get(self, url: str, headers: Mapping[str, str] | None = None) -> bytes:
            raise ResearchError("research.fetch_failed", url=url, detail="down")

    with pytest.raises(ResearchError):
        PatientFetcher(Down(), lambda s: None, attempts=2).get("u")


def test_trim_keeps_what_is_read_in_the_order_it_is_read() -> None:
    url = "https://www.wikidata.org/w/api.php?action=wbgetentities&ids=Q1"
    statement = {
        "mainsnak": {"datavalue": {"value": {"id": "Q5", "numeric-id": 5}}},
        "rank": "preferred",
    }
    text = json.dumps(
        {
            "success": 1,
            "entities": {
                "Q1": {
                    "labels": {"fr": {"language": "fr", "value": "x"}},
                    "claims": {
                        "P279": [
                            {"mainsnak": {"datavalue": {"value": {"id": "Q4"}}}, "rank": "normal"},
                            statement,
                            {"mainsnak": {"snaktype": "novalue"}},
                        ],
                        "P18": [statement],
                    },
                },
                "Q2": {"missing": ""},
            },
        }
    )
    kept = json.loads(trim(url, text))
    assert set(kept) == {"entities"} and kept["entities"]["Q2"] == {"missing": ""}
    claims = kept["entities"]["Q1"]["claims"]
    assert set(claims) == {"P279"}  # P18 is never read
    assert [s["mainsnak"]["datavalue"]["value"] for s in claims["P279"]] == [
        {"id": "Q4"},
        {"id": "Q5"},
    ]
    assert [s["rank"] for s in claims["P279"]] == ["normal", "preferred"]
    assert kept["entities"]["Q1"]["labels"] == {"fr": {"value": "x"}}
    search = '{"search": [{"id": "Q1", "extra": [1, 2]}]}'
    assert json.loads(trim("https://x/w/api.php?action=wbsearchentities", search)) == json.loads(
        search
    )


def test_reading_a_property_the_corpus_does_not_keep_is_a_bug() -> None:
    with pytest.raises(AssertionError, match="P18"):
        _claim_ids({}, "P18")
