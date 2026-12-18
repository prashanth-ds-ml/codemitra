"""D-111 W4: Change on the step runner: task kinds, retries by progress, the done check, the report, run_script."""
from app.core import change as CH
from app.core import loop as L
from app.core import tools as T

PLAN = """# Plan

## Tasks
### T1: export
- Files: `m.py`
- Kind: behaviour
- Do: add export().
- Done when: `python -m pytest -q tests/test_m.py`
"""


def _ws(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_m.py").write_text("def test_a():\n    assert True\n", encoding="utf-8")
    (tmp_path / "m.py").write_text("x = 0\n", encoding="utf-8")
    return T.Workspace(tmp_path, test_command="python -m pytest -q", journal=[])


def _try(ws, path, text, status, summary):
    """A fake solve: write a file through the journal, return its result and a test run summary."""
    _write(ws, path, text)
    return L.RunResult(status=status, summary=summary, tests=T.TestRun(status == "passed", summary, ""))


def _write(ws, path, text):
    if ws.path(path).exists():
        T.read_file(ws, path)
    T.write_file(ws, path, text)


# ── the parts ─────────────────────────────────────────────────────────────────

def test_kind_files_and_check_file_come_from_the_plan():
    _, tasks = L.parse_plan(PLAN)
    assert CH.task_kind(tasks[0].body) == "behaviour" and CH.task_files(tasks[0].body) == ["m.py"]
    assert CH.task_kind("- Kind: cosmetic") == "cosmetic" and CH.task_kind("nothing") == "behaviour"
    assert CH.check_file(tasks[0].test_command) == "tests/test_m.py"


def test_logic_change_is_told_apart_from_text_change():
    assert not CH.logic_changed("a.py", "def f():\n    return 'Hi'\n", "def f():\n    # hello\n    return 'Hello'\n")
    assert CH.logic_changed("a.py", "def f():\n    return 1\n", "def f():\n    return 2\n")
    assert not CH.logic_changed("a.css", "a{}", "b{}")


def test_outside_and_score_and_better():
    assert CH.outside(["m.py", "other.py", ".codemitra/x"], ["m.py"]) == ["other.py"]
    assert CH.outside(["anything.py"], []) == []
    assert CH.score(T.TestRun(False, "1 failed, 2 passed in 0.1s", "")) == (2, 1)
    assert CH.better((2, 1), (1, 2)) and not CH.better((1, 2), (2, 1)) and CH.better((0, 1), None)


# ── retries by progress, through the step runner ───────────────────────────────

def test_a_worse_try_is_undone_and_two_without_progress_stop(tmp_path, monkeypatch):
    ws = _ws(tmp_path)
    tries = iter([
        lambda: _try(ws, "m.py", "x = 1\n", "failed", "1 failed, 1 passed"),   # best so far: kept
        lambda: _try(ws, "m.py", "x = 2\n", "failed", "2 failed"),             # worse: undone
        lambda: _try(ws, "m.py", "x = 3\n", "failed", "2 failed"),             # worse again: stop
        lambda: _try(ws, "m.py", "x = 4\n", "passed", "2 passed"),             # never reached
    ])
    seen = []

    def solve(task, *a, **k):
        seen.append(task)
        out = next(tries)()
        return out
    monkeypatch.setattr(L, "solve", solve)
    out = L.run_plan(PLAN, ws, None, full_test_command="python -m pytest -q", git=False,
                     record_dir=tmp_path / "runs")
    assert len(seen) == 3 and out["passed_tasks"] == 0
    assert "do not start over" in seen[1] and "was undone" in seen[2]
    assert (tmp_path / "m.py").read_text() == "x = 0\n"  # a task that failed is undone, as before
    reports = list((tmp_path / ".codemitra" / "reports").glob("change-T1-*.md"))
    text = reports[0].read_text()
    assert "Is this test right?" in text and "Try 1:" in text and "kept as the best" in text
    assert "4. Drop the task" in text and "x = 1" in text  # the best try's change is shown


def test_progress_keeps_going_until_it_passes(tmp_path, monkeypatch):
    ws = _ws(tmp_path)
    tries = iter([
        lambda: _try(ws, "m.py", "x = 1\n", "failed", "2 failed"),
        lambda: _try(ws, "m.py", "x = 2\n", "failed", "1 failed, 1 passed"),
        lambda: _try(ws, "m.py", "x = 3\n", "passed", "2 passed"),
    ])
    monkeypatch.setattr(L, "solve", lambda *a, **k: next(tries)())
    out = L.run_plan(PLAN, ws, None, full_test_command="python -m pytest -q", git=False)
    assert out["passed_tasks"] == 1 and out["tasks"]["T1"]["tries"] == 3
    assert (tmp_path / "m.py").read_text() == "x = 3\n"


def test_a_change_outside_the_task_is_put_back(tmp_path, monkeypatch):
    ws = _ws(tmp_path)
    (tmp_path / "other.py").write_text("y = 0\n", encoding="utf-8")

    def solve(*a, **k):
        _write(ws, "other.py", "y = 99\n")
        return _try(ws, "m.py", "x = 1\n", "passed", "1 passed")
    monkeypatch.setattr(L, "solve", solve)
    out = L.run_plan(PLAN, ws, None, full_test_command="python -m pytest -q", git=False)
    assert out["passed_tasks"] == 1
    assert (tmp_path / "other.py").read_text() == "y = 0\n" and (tmp_path / "m.py").read_text() == "x = 1\n"


def test_a_cosmetic_task_that_changes_logic_is_not_done(tmp_path, monkeypatch):
    ws = _ws(tmp_path)
    plan = PLAN.replace("- Kind: behaviour", "- Kind: cosmetic")
    monkeypatch.setattr(L, "solve", lambda *a, **k: _try(ws, "m.py", "x = 5\n", "passed", "1 passed"))
    out = L.run_plan(plan, ws, None, full_test_command="python -m pytest -q", git=False)
    assert out["passed_tasks"] == 0 and "cosmetic task changed the logic" in out["tasks"]["T1"]["summary"]
    monkeypatch.setattr(L, "solve", lambda *a, **k: _try(ws, "m.py", "x = 0  # the count\n", "passed", "1 passed"))
    out = L.run_plan(plan, ws, None, full_test_command="python -m pytest -q", git=False)
    assert out["passed_tasks"] == 1


# ── the "run a script" tool (E-284) ───────────────────────────────────────────

def test_run_script_runs_a_project_file_and_backs_up_its_changes(tmp_path):
    ws = T.Workspace(tmp_path, journal=[])
    (tmp_path / "data.txt").write_text("old\n", encoding="utf-8")
    (tmp_path / "fix.py").write_text("open('data.txt', 'w').write('new\\n')\nprint('done')\n", encoding="utf-8")
    out, _ = L.run_tool(ws, "run_script", {"path": "fix.py"})
    assert out.startswith("✓ fix.py exit 0") and "done" in out
    assert (tmp_path / "data.txt").read_text() == "new\n"
    T.rollback(ws.journal)
    assert (tmp_path / "data.txt").read_text() == "old\n"
    bad, _ = L.run_tool(ws, "run_script", {"path": "nope.txt"})
    assert bad.startswith("✗")


def test_run_script_is_a_solve_tool():
    assert any(s["name"] == "run_script" for s in T.TOOL_SPECS)
