"""E-214 (live 2026-12-05, mitra-try turns 15, 17, 20): three approved specs built nothing. Free RAM was ~1 GB (mostly
the chat model itself), the RAM guard paused each plan before its first step, and the chat never read `paused`: it
counted every step skipped, re-planned smaller (paused again) and recorded tests_failed. Now a pause in the chat is
your call: go on anyway, make room first, or stop; a stop is "paused", never a failure, and nothing is re-planned."""
import pytest

from app import main
from app.core import loop as L
from app.core import planner as planner_mod
from app.core import plan_lc as P
from tests.test_backend_chat import Inputs, _planning_llm, harness  # noqa: F401 - the driven chat fixture
from tests.test_plan_langgraph import ONE, PLAN, Chat, _project

PAUSE = "only 1.1 GB RAM is free on this machine (at least 3 GB while a model runs here); paused before T1"
DONE = {"tasks": {"T1": {"status": "passed", "tests": "2 passed", "summary": "done"}}, "passed_tasks": 1,
        "total_tasks": 1, "final_tests": "2 passed", "final_tests_passed": True}


def _runner(monkeypatch, calls):
    def run_plan(text, ws, llm, **kw):
        calls.append(kw)
        if kw.get("min_ram_gb") == 0.0:
            return dict(DONE)
        return {"tasks": {}, "passed_tasks": 0, "total_tasks": 1, "final_tests": "", "final_tests_passed": False,
                "paused": PAUSE}
    monkeypatch.setattr(L, "run_plan", run_plan)


def _choose(monkeypatch, pause_answer):
    asked = []

    def choose(console, q, opts, default=None):
        asked.append(q)
        return pause_answer if q.startswith("Paused") else "go"
    monkeypatch.setattr(main.ui.menu, "choose", choose)
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)
    return asked


def _turns(capsys):
    return " ".join(capsys.readouterr().out.split())


def test_stop_on_a_pause_is_paused_not_failed_and_not_replanned(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    (ws / "codemitra.toml").write_text('architecture = "router"\n', encoding="utf-8")
    _planning_llm(state, monkeypatch)
    calls = []
    _runner(monkeypatch, calls)
    asked = _choose(monkeypatch, "stop")
    monkeypatch.setattr(planner_mod, "replan_failed", lambda *a, **k: pytest.fail("a pause was re-planned"))
    Inputs.script = ["build a score system for the game with a high score file and a menu", "exit"]
    main._chat()
    out = _turns(capsys)
    assert any(q.startswith("Paused before the next step") for q in asked)
    assert len(calls) == 1 and "re-planning" not in out and "nothing is half-done" in out
    note = (ws / ".codemitra" / "resume.md").read_text(encoding="utf-8")
    assert "Paused before the next step" in note


def test_go_on_anyway_resumes_the_same_plan_without_the_floor(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    (ws / "codemitra.toml").write_text('architecture = "router"\n', encoding="utf-8")
    _planning_llm(state, monkeypatch)
    calls = []
    _runner(monkeypatch, calls)
    _choose(monkeypatch, "anyway")
    Inputs.script = ["build a score system for the game with a high score file and a menu", "exit"]
    main._chat()
    assert len(calls) == 2 and calls[1]["resume"] is True and calls[1]["min_ram_gb"] == 0.0
    note = (ws / ".codemitra" / "resume.md").read_text(encoding="utf-8")
    assert "T1 ✓" in note and "Paused" not in note


def test_the_plan_runner_takes_a_lower_floor(tmp_path, monkeypatch):
    from app.core import runinfo
    monkeypatch.setattr(P, "MIN_RUN_RAM_GB", 3.0)
    monkeypatch.setattr(runinfo, "ram_free_gb", lambda: 1.0)
    ws = _project(tmp_path)
    out = L.run_plan(PLAN, ws, Chat(script=[ONE], seen=[]), full_test_command="python -m pytest -q", git=False)
    assert "paused before T1" in out["paused"]
    (tmp_path / "b").mkdir()
    out = L.run_plan(PLAN, _project(tmp_path / "b"), Chat(script=[ONE], seen=[]),
                     full_test_command="python -m pytest -q", git=False, min_ram_gb=0.0)
    assert "paused" not in out and out["passed_tasks"] >= 1
