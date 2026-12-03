"""The maintainer's REPL session: a mistyped greeting, arrow keys, a capability question."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from axiome.cli import history
from axiome.cli import main as cli
from axiome.core.clock import FixedClock
from axiome.dialogue.session import Session
from axiome.kernel import Kernel
from axiome.perception.normalize import strip_escapes
from axiome.research.providers.wikipedia import Wikipedia
from axiome.team.analyst import Analyst, Context, Intent
from axiome.team.researcher import Researcher
from tests.fakes import FakeFetcher, wikipedia_routes


def fresh(lang: str = "fr", *, web: bool = False) -> Session:
    researcher = Researcher([Wikipedia(FakeFetcher(wikipedia_routes(lang)))]) if web else None
    return Session(Kernel.in_memory(FixedClock()), lang, researcher)


def test_maintainer_session_heloo_is_a_greeting_and_never_searched() -> None:
    fetcher = FakeFetcher(wikipedia_routes("en"))
    session = Session(Kernel.in_memory(FixedClock()), "en", Researcher([Wikipedia(fetcher)]))
    session.answer_text("my name is Ada")
    assert session.answer_text("heloo") == "Hello, Ada."
    assert fetcher.calls == []


@pytest.mark.parametrize(
    ("lang", "text", "answer"),
    [
        ("fr", "bonjuor", "Bonjour. Je t'écoute."),
        ("fr", "mrci", "Avec plaisir."),
        ("en", "hellp", "Hello. I'm listening."),
        ("en", "thankss", "You're welcome."),
        ("en", "byee", "Goodbye."),
        ("en", "hello", "Hello. I'm listening."),
    ],
)
def test_typos_of_social_words_are_corrected(lang: str, text: str, answer: str) -> None:
    assert fresh(lang).answer_text(text) == answer


@pytest.mark.parametrize("text", ["holo", "héros", "hélium", "Hegel", "mercure", "byte"])
def test_real_words_are_not_corrected_into_a_greeting(text: str) -> None:
    out = fresh("fr").answer_text(text)
    assert "Bonjour" not in out and "plaisir" not in out and "bientôt" not in out


def test_unknown_short_word_asks_before_searching() -> None:
    fetcher = FakeFetcher(wikipedia_routes("fr"))
    session = Session(Kernel.in_memory(FixedClock()), "fr", Researcher([Wikipedia(fetcher)]))
    assert session.answer_text("zorp") == (
        "Je ne connais pas « zorp ». Tu veux que je le cherche sur le web ?"
    )
    assert fetcher.calls == []
    session.answer_text("oui")
    assert fetcher.calls  # confirmed: now it searches


def test_unknown_short_word_close_to_a_known_one_is_suggested() -> None:
    session = fresh("fr", web=True)
    assert session.answer_text("caz") == "Tu voulais dire « chat » ?"
    assert "chat" in session.answer_text("oui").lower()
    assert session.answer_text("non") == "D'accord."


def test_long_or_capitalised_words_still_go_to_the_web() -> None:
    session = fresh("fr", web=True)
    assert "Photon" in session.answer_text("photon")
    assert "voulais dire" not in session.answer_text("Hegel")


def test_capability_question_about_code_lists_the_library() -> None:
    out = fresh("fr").answer_text("est-ce que tu sais coder")
    assert "Python" in out and "PGCD" in out and "écris une fonction" in out
    assert "pas encore bien répondre" not in out
    assert "Yes, in Python" in fresh("en").answer_text("can you code?")


def test_capability_question_lists_what_is_and_is_not_known() -> None:
    out = fresh("fr").answer_text("tu fais quoi ?")
    assert "calculer exactement" in out and "images ou des sons" in out
    out = fresh("en").answer_text("what are you able to do?")
    assert "write a complete program" in out and "I am Axiome" not in out


def test_capabilities_come_from_the_language_pack() -> None:
    session = fresh("fr")
    session.pack = replace(session.pack, capability_can=("voler",))
    assert "voler" in session.answer_text("que sais-tu faire ?")


def test_write_requests_are_not_taken_for_capability_questions() -> None:
    intent = Analyst(fresh("fr").pack).analyze("écris-moi un tri en python", Context()).intent
    assert intent is Intent.WRITE_CODE


def test_escape_sequences_are_removed_before_analysis() -> None:
    assert strip_escapes("\x1b[A") == ""
    assert strip_escapes("a\x1b[1;5Db\x1b]0;t\x07c\x1bOAd\x00") == "abcd"
    assert fresh("fr").answer_text("\x1b[A\x1b[Abonjour") == "Bonjour. Je t'écoute."


def test_a_bare_arrow_key_is_ignored_by_the_repl(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--memory", "-c", "\x1b[A"]) == 0
    assert capsys.readouterr().out == ""


class FakeReadline:
    def __init__(self, existing: bool = True) -> None:
        self.length = 0
        self.read: list[str] = []
        self.written: list[str] = []
        self.existing = existing

    def set_history_length(self, n: int) -> None:
        self.length = n

    def read_history_file(self, path: str) -> None:
        if not self.existing:
            raise FileNotFoundError(path)
        self.read.append(path)

    def write_history_file(self, path: str) -> None:
        self.written.append(path)


def test_history_is_enabled_on_a_terminal_in_the_data_directory(tmp_path: Path) -> None:
    rl, saves = FakeReadline(), []
    env = {"XDG_DATA_HOME": str(tmp_path)}
    path = history.enable(env, interactive=True, backend=lambda: rl, register=saves.append)
    assert path == tmp_path / "axiome" / "history"
    assert rl.length == history.HISTORY_LENGTH == 1000 and rl.read == [str(path)]
    saves[0]()
    assert rl.written == [str(path)] and path.parent.is_dir()


def test_history_default_location_and_missing_file(tmp_path: Path) -> None:
    rl = FakeReadline(existing=False)
    path = history.enable(
        {}, interactive=True, home=tmp_path, backend=lambda: rl, register=lambda f: None
    )
    assert path == tmp_path / ".local" / "share" / "axiome" / "history"
    assert rl.read == []


def test_history_is_off_without_a_terminal_a_module_or_on_request(tmp_path: Path) -> None:
    rl = FakeReadline()
    env = {"XDG_DATA_HOME": str(tmp_path)}
    assert history.enable(env, interactive=False, backend=lambda: rl) is None
    assert history.enable({**env, "AXIOME_NO_HISTORY": "1"}, interactive=True) is None
    assert history.enable(env, interactive=True, backend=lambda: None) is None
    assert rl.length == 0


def test_history_save_survives_a_read_only_home(tmp_path: Path) -> None:
    class Broken(FakeReadline):
        def write_history_file(self, path: str) -> None:
            raise OSError(path)

    saves: list[object] = []
    history.enable(
        {"XDG_DATA_HOME": str(tmp_path)},
        interactive=True,
        backend=Broken,
        register=saves.append,
    )
    saves[0]()  # type: ignore[operator]


def test_the_real_readline_backend_is_optional() -> None:
    backend = history._backend()
    assert backend is None or hasattr(backend, "set_history_length")
