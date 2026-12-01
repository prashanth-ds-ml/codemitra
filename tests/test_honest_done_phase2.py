"""Phase 2 of the 2026-12-01 review: honest "done" in solve (E-195). Each test fails without its fix."""
from __future__ import annotations

from langchain_core.messages import AIMessage

from app.core import loop as L
from app.core import tools as T
from tests.test_engine_langgraph import Chat, _rows, tc


def _two_tests(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("from a import f\n\n\ndef test_f():\n    assert f() == 2\n",
                                                  encoding="utf-8")
    (tmp_path / "tests" / "test_b.py").write_text("from a import g\n\n\ndef test_g():\n    assert g() == 3\n",
                                                  encoding="utf-8")
    (tmp_path / "a.py").write_text("def f():\n    return 1\n\n\ndef g():\n    return 1\n", encoding="utf-8")
    return T.Workspace(tmp_path, test_command="python -m pytest -q tests")


def test_a_passing_selection_is_not_done_while_the_full_check_fails(tmp_path):
    ws = _two_tests(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("read_file", 0, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("edit_file", 1, path="a.py", old="def f():\n    return 1",
                                                          new="def f():\n    return 2")]),
                     AIMessage(content="", tool_calls=[tc("run_tests", 2, path="tests/test_a.py")])], seen=[])
    res = L.solve("make f return 2", ws, m, max_steps=4)
    assert res.status != "passed", "a passing selection ended the task while tests/test_b.py fails"


def test_tests_that_pass_with_nothing_changed_are_sent_back_once(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    ws = T.Workspace(tmp_path, test_command="python -m pytest -q tests")
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("run_tests", 1)])], seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("add a function h that returns 4", ws, m, record_path=rec, max_steps=3)
    assert res.status != "passed"
    assert any(r["kind"] == "gate" and r.get("check") == "no_work" for r in _rows(rec))
