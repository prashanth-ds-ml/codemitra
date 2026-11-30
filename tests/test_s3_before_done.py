"""Stage 3 baseline fixes. E-166: a spec task's test tried only the request's example and the run ended the moment it
passed (12 of 37 "done" claims false): one edge-case round before done. E-167: a later task broke an earlier task's
criterion and nothing ran that check again: earlier checks must still pass."""
import json

from langchain_core.messages import AIMessage

from app.core import loop as L
from app.core import tools as T
from tests.test_chat_core import tc
from tests.test_s25_loop_guard import Invoked

TEST = "from days import span\n\n\ndef test_span():\n    assert span(1, 3) == 2\n"
CODE = "def span(a, b):\n    return b - a\n"


def _spy():
    seen, real = [], L.ToolMessage

    def spy(content="", **k):
        seen.append(content)
        return real(content=content, **k)
    return seen, spy, real


def _gates(path):
    return [r["check"] for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r["kind"] == "gate"]


def _task_project(tmp_path):
    (tmp_path / "tests").mkdir()
    ws = T.Workspace(tmp_path, read_only=())  # a spec build writes its own tests (E-162)
    ws.test_command = "python -m pytest -q tests/test_ac1_days.py"
    return ws


def test_a_spec_task_gets_one_edge_case_round_before_done(tmp_path):
    ws = _task_project(tmp_path)
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="tests/test_ac1_days.py", content=TEST)]),
                AIMessage(content="", tool_calls=[tc("write_file", 1, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("run_tests", 2)]),
                AIMessage(content="", tool_calls=[tc("append_file", 3, path="tests/test_ac1_days.py",
                                                     content="\n\ndef test_zero():\n    assert span(5, 5) == 0\n")]),
                AIMessage(content="", tool_calls=[tc("finish", 4, summary="done")]))
    res = L.solve("T1: span", ws, m, record_path=tmp_path / "r.jsonl", record_ctx={"task_id": "T1"},
                  edge_cases=True, max_steps=10)
    assert res.status == "passed" and m.calls == 5, "the first pass is not done: the edge round comes first"
    assert _gates(tmp_path / "r.jsonl") == ["edge_cases"]
    assert "def test_zero" in (tmp_path / "tests" / "test_ac1_days.py").read_text(encoding="utf-8")


def test_the_edge_note_names_the_test_file_and_asks_for_other_inputs(tmp_path):
    ws = _task_project(tmp_path)
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="tests/test_ac1_days.py", content=TEST)]),
                AIMessage(content="", tool_calls=[tc("write_file", 1, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("finish", 2, summary="done")]),
                AIMessage(content="", tool_calls=[tc("finish", 3, summary="already tested")]))
    seen, spy, real = _spy()
    L.ToolMessage = spy
    try:
        res = L.solve("T1: span", ws, m, record_path=tmp_path / "r.jsonl", record_ctx={"task_id": "T1"},
                      edge_cases=True, max_steps=10)
    finally:
        L.ToolMessage = real
    note = next(c for c in seen if "one step is left before done" in c)
    assert "`tests/test_ac1_days.py`" in note and "fix the code, not the test" in note
    assert res.status == "passed" and m.calls == 4, "asked once only"


def test_without_edge_cases_the_first_pass_is_done_as_before(tmp_path):
    ws = _task_project(tmp_path)
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="tests/test_ac1_days.py", content=TEST)]),
                AIMessage(content="", tool_calls=[tc("write_file", 1, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("run_tests", 2)]))
    res = L.solve("T1: span", ws, m, record_path=tmp_path / "r.jsonl", record_ctx={"task_id": "T1"}, max_steps=10)
    assert res.status == "passed" and m.calls == 3


def test_a_change_that_breaks_an_earlier_tasks_check_is_sent_back(tmp_path):
    ws = _task_project(tmp_path)
    (tmp_path / "days.py").write_text(CODE, encoding="utf-8")
    (tmp_path / "tests" / "test_ac1_days.py").write_text(TEST, encoding="utf-8")
    ws.test_command = "python -m pytest -q tests/test_ac2_twice.py"
    t2 = "from days import twice\n\n\ndef test_twice():\n    assert twice(2) == 4\n"
    broke = "def span(a, b):\n    return a - b\n\n\ndef twice(x):\n    return 2 * x\n"
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="tests/test_ac2_twice.py", content=t2),
                                                  tc("read_file", 9, path="days.py")]),
                AIMessage(content="", tool_calls=[tc("write_file", 1, path="days.py", content=broke)]),
                AIMessage(content="", tool_calls=[tc("finish", 2, summary="done")]),
                AIMessage(content="", tool_calls=[tc("write_file", 3, path="days.py",
                                                     content=CODE + "\n\ndef twice(x):\n    return 2 * x\n")]),
                AIMessage(content="", tool_calls=[tc("finish", 4, summary="fixed")]))
    seen, spy, real = _spy()
    L.ToolMessage = spy
    try:
        res = L.solve("T2: twice", ws, m, record_path=tmp_path / "r.jsonl", record_ctx={"task_id": "T2"},
                      keep_checks=[("T1", "python -m pytest -q tests/test_ac1_days.py")], max_steps=10)
    finally:
        L.ToolMessage = real
    assert res.status == "passed" and m.calls == 5
    assert _gates(tmp_path / "r.jsonl") == ["earlier_check"]
    assert any("T1's check `python -m pytest -q tests/test_ac1_days.py` passed before and fails now" in c
               for c in seen)


def test_a_scoped_pass_of_a_planned_task_runs_the_whole_check(tmp_path):
    ws = _task_project(tmp_path)
    (tmp_path / "tests" / "test_ac1_days.py").write_text(TEST + "\n\ndef test_more():\n    assert span(0, 9) == 9\n",
                                                          encoding="utf-8")
    (tmp_path / "tests" / "test_edge.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content="def span(a, b):\n"
                                                                                               "    return 2\n")]),
                AIMessage(content="", tool_calls=[tc("run_tests", 1, path="tests/test_edge.py")]),
                AIMessage(content="", tool_calls=[tc("write_file", 2, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("run_tests", 3)]))
    res = L.solve("T1: span", ws, m, record_path=tmp_path / "r.jsonl", record_ctx={"task_id": "T1"}, max_steps=10)
    assert res.status == "passed" and m.calls == 4, "a passing selection is not the task's check"


def test_run_plan_keeps_each_passed_tasks_check(tmp_path, monkeypatch):
    got = []

    def fake_solve(task, ws, llm, **k):
        got.append((task.split(":")[0], k.get("keep_checks"), k.get("edge_cases")))
        return L.RunResult(status="passed", summary="ok")
    monkeypatch.setattr(L, "solve", fake_solve)
    monkeypatch.setattr(T, "run_tests", lambda ws, *a, **k: T.TestRun(False, "1 failed", ""))
    plan = ("## Tasks\n### T1: a\nDone when: `python -m pytest -q tests/test_a.py`\n"
            "### T2: b\nDone when: `python -m pytest -q tests/test_b.py`\n### T3: c\nDone when: `python -m pytest -q`\n")
    L.run_plan(plan, T.Workspace(tmp_path), None, full_test_command="python -m pytest -q", git=False,
               fail_first=True)
    assert got == [("T1", [], True), ("T2", [("T1", "python -m pytest -q tests/test_a.py")], True),
                   ("T3", [("T1", "python -m pytest -q tests/test_a.py"),
                           ("T2", "python -m pytest -q tests/test_b.py")], True)]
