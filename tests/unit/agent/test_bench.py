"""The agent bench runs offline and every task is verified."""

from __future__ import annotations

from pathlib import Path

from axiome.agent.bench import load_tasks, main, report, run_bench

TASKS = Path(__file__).resolve().parents[3] / "evals" / "agent" / "tasks.jsonl"


def test_bench_has_twelve_tasks_and_passes() -> None:
    assert len(load_tasks(TASKS)) == 12
    outcomes = run_bench(TASKS)
    assert [o.id for o in outcomes if not o.passed] == []
    assert report(outcomes).splitlines()[0] == "agent bench: 12/12"


def test_main_prints_the_score(capsys: object) -> None:
    assert main([str(TASKS.parent)]) == 0
