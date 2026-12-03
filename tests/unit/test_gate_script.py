from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "gate.py"


def _load():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("gate_script", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_offline_gate_is_incomplete_not_passed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    gate = _load()
    monkeypatch.setattr(gate, "_make", lambda target: lambda: (0, ""))
    monkeypatch.setattr(gate, "_sandbox", lambda: (0, ""))
    monkeypatch.setattr(sys, "argv", ["gate.py", "--offline"])
    assert gate.main() == 3
    output = capsys.readouterr().out
    assert "GATE INCOMPLETE" in output
    assert "GATE PASSED" not in output
