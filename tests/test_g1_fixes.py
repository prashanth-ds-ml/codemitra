"""Bugs found by reading the D-109 G1 benchmark (2026-12-17): E-278, E-279, E-280. Each test fails on the old code."""
from langchain_core.messages import AIMessage

from app.core import finish_gate as FG
from app.core import loop as L
from app.core import tools as T
from tests.test_chat_core import tc
from tests.test_s25_loop_guard import Invoked

TEST = "from days import span\n\n\ndef test_span():\n    assert span(1, 3) == 2\n"
CODE = "def span(a, b):\n    return b - a\n"


def test_e278_a_module_the_task_will_create_is_not_a_missing_library(tmp_path):
    """brick-stats B r2: pytest's traceback goes through Python's own importlib (outside the project), which was
    read as the project's code importing a library, so the task stopped as needs_env."""
    out = ("Traceback:\n"
           "..\\..\\..\\..\\AppData\\Roaming\\uv\\python\\cpython-3.11-windows-x86_64-none\\Lib\\importlib\\"
           "__init__.py:126: in import_module\n    return _bootstrap._gcd_import(name[level:], package, level)\n"
           "tests\\test_ac1_stats_score.py:10: in <module>\n    from stats import GameStats\n"
           "E   ModuleNotFoundError: No module named 'stats'")
    assert FG.missing_module(out, tmp_path) == ""
    venv = ".venv\\Lib\\pkg\\mod.py:3: in <module>\n    import fpdf\nE   ModuleNotFoundError: No module named 'fpdf'"
    assert FG.missing_module(venv, tmp_path) == ""
    own = "app/report.py:2: in <module>\n    import fpdf\nE   ModuleNotFoundError: No module named 'fpdf'"
    assert FG.missing_module(own, tmp_path) == "fpdf", "the project's own code importing a library still counts"


def test_e279_a_run_that_selects_no_test_is_not_a_failing_run(tmp_path):
    """skill-add-rows A r2: "1 deselected" (nothing ran) counted toward the failing runs that start a fresh round."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_days.py").write_text(
        "def test_span():\n    from days import span\n    assert span(1, 3) == 2\n", encoding="utf-8")
    m = Invoked(AIMessage(content="", tool_calls=[tc("run_tests", 0, keyword="nomatch_one")]),
                AIMessage(content="", tool_calls=[tc("run_tests", 1, keyword="nomatch_two")]),
                AIMessage(content="", tool_calls=[tc("write_file", 2, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("run_tests", 3)]))
    notes = []
    res = L.solve("make span work", T.Workspace(tmp_path), m, fresh_round_after=2, max_steps=10,
                  on_event=lambda e: notes.append(str(e.data.get("text", ""))) if e.kind == "note" else None)
    assert res.status == "passed"
    assert not [n for n in notes if n.startswith("fresh round")], notes


def test_e280_the_project_suite_is_kept_when_it_passes_before_the_plan(tmp_path, monkeypatch):
    """trip-shares B r3: each task checked only its own tests, so an older project test broke unseen."""
    got = []

    def fake_solve(task, ws, llm, **k):
        got.append((task.split(":")[0], k.get("keep_checks")))
        return L.RunResult(status="passed", summary="ok")
    monkeypatch.setattr(L, "solve", fake_solve)
    monkeypatch.setattr(T, "run_tests", lambda ws, *a, **k: T.TestRun(True, "5 passed", ""))
    plan = "## Tasks\n### T1: a\nDone when: `python -m pytest -q tests/test_a.py`\n"
    L.run_plan(plan, T.Workspace(tmp_path), None, full_test_command="python -m pytest -q", git=False)
    assert got == [("T1", [("the project", "python -m pytest -q")])]


def test_e280_a_suite_failing_before_the_plan_is_not_kept(tmp_path, monkeypatch):
    got = []
    monkeypatch.setattr(L, "solve", lambda task, ws, llm, **k: got.append(k.get("keep_checks"))
                        or L.RunResult(status="passed", summary="ok"))
    monkeypatch.setattr(T, "run_tests", lambda ws, *a, **k: T.TestRun(False, "1 failed", ""))
    plan = "## Tasks\n### T1: a\nDone when: `python -m pytest -q tests/test_a.py`\n"
    L.run_plan(plan, T.Workspace(tmp_path), None, full_test_command="python -m pytest -q", git=False)
    assert got == [[]]
