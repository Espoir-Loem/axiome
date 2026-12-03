"""Slash commands of the REPL: ``/connect``, ``/model``, ``/interprète``, ``/aide``…

The REPL never guesses a ``/word``: it is either a command or refused as unknown, and is
never sent to the web search. Connecting reads the key from the environment only.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

from axiome.core.errors import AxiomeError
from axiome.i18n import get_locale, t
from axiome.interpret.claude import (
    DEFAULT_MODEL,
    KEY_VARIABLE,
    MODEL_VARIABLE,
    ClaudeInterpreter,
    Transport,
)
from axiome.language.pack import load_pack
from axiome.tui.commands import COMMANDS, parse_command

PROBE = "hello"  # the only sentence /connect sends, to prove the connection works


@dataclass
class Slash:
    """Interpreter state of one REPL session (nothing is stored on disk)."""

    environment: Mapping[str, str] = field(default_factory=lambda: os.environ)
    transport: Transport | None = None
    interpreter: ClaudeInterpreter | None = None

    def handles(self, line: str) -> bool:
        return line.startswith("/")

    def run(self, line: str) -> str:
        command = parse_command(line)
        if command.kind != "command":
            return t("slash.unknown", name=line.split(maxsplit=1)[0])
        name, argument = command.name, command.argument
        if name == "connect":
            return self._connect(argument)
        if name == "déconnecter":
            self.interpreter = None
            return t("slash.disconnected")
        if name == "model":
            return self._model(argument)
        if name == "interprète":
            return self._status()
        if name == "aide":
            return t("slash.help", commands=" ".join(f"/{c}" for c in sorted(COMMANDS)))
        return t("slash.not_yet", name=f"/{name}")

    def _intents(self) -> list[str]:
        return sorted({name for name, _ in load_pack(get_locale()).intents})

    def _build(self, model: str) -> ClaudeInterpreter:
        key = self.environment.get(KEY_VARIABLE, "")
        return ClaudeInterpreter(
            self._intents(), api_key=key, model=model, transport=self.transport
        )

    def _connect(self, model: str) -> str:
        chosen = model or self.environment.get(MODEL_VARIABLE, "").strip() or DEFAULT_MODEL
        if not self.environment.get(KEY_VARIABLE, "").strip():
            return t("slash.no_key", variable=KEY_VARIABLE)
        try:
            candidate = self._build(chosen)
            candidate.interpret(PROBE)
        except AxiomeError as exc:
            self.interpreter = None
            return t("slash.connect_failed", detail=exc)
        self.interpreter = candidate
        return t("slash.connected", name=candidate.name)

    def _model(self, name: str) -> str:
        if not name:
            return self._status()
        if self.interpreter is None:
            return t("slash.model_needs_connect")
        return self._connect(name)

    def _status(self) -> str:
        if self.interpreter is None:
            return t("slash.local")
        return t("slash.active", name=self.interpreter.name)
