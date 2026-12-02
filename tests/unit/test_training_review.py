"""Review tools: candidate items for a topic, and what a person taught Axiome."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from axiome.core.clock import FixedClock
from axiome.core.config import Config
from axiome.dialogue.session import Session
from axiome.kernel import Kernel
from axiome.knowledge.wikidata import Wikidata
from axiome.training import __main__ as cli
from axiome.training.candidates import candidates
from axiome.training.taught import taught_lines
from tests.wikidata_fake import FakeWikidata


def test_cli_candidates_and_export_taught(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    lines = candidates(Wikidata(FakeWikidata(), interval_s=0), ["lion/fr/lion", "inconnu/fr"])
    assert any(line.startswith(" *Q3") for line in lines) and lines[-1].startswith("== inconnu")
    monkeypatch.setattr(cli, "HttpFetcher", FakeWikidata)
    monkeypatch.setattr(cli, "POLITE_INTERVAL_S", 0.0)
    assert cli.main(["candidates", "lion/fr"]) == 0
    assert "== lion (fr)" in capsys.readouterr().out
    assert cli.main(["export-taught", "--db", str(tmp_path / "none.db")]) == 1


def test_taught_lines_come_only_from_the_user(tmp_path: Path) -> None:
    db = tmp_path / "personal.db"
    kernel = Kernel.open(Config(db_path=str(db), use_memory=False), FixedClock())
    session = Session(kernel, "fr")
    list(session.respond("le requin est un poisson"))
    list(session.respond("je m'appelle Camille"))
    kernel.store.close()
    lines = taught_lines(db)
    assert [json.loads(line)["turn"] for line in lines] == ["requin est un poisson"]
    assert "Camille" not in "".join(lines)
