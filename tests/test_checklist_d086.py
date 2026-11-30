"""D-086 #10: the tricky-inputs checklist before a spec task is done (off unless CODEMITRA_CHECKLIST=1)."""
import json

import pytest
from langchain_core.messages import AIMessage

from app.core import finish_gate as FG
from app.core import loop as L
from app.core import tools as T
from tests.test_engine_langgraph import Chat, tc

CODE = "def parse_price(text):\n    return float(text.replace(',', ''))\n"
TEST1 = "from p import parse_price\n\n\ndef test_plain():\n    assert parse_price('1,250.50') == 1250.5\n"
MORE1 = "\n\ndef test_spaces():\n    assert parse_price(' 99 ') == 99.0\n"
MORE2 = ("\n\ndef test_big():\n    assert parse_price('1,00,000') == 100000.0\n\n\n"
         "def test_zero():\n    assert parse_price('0') == 0.0\n")


@pytest.fixture(autouse=True)
def engine(monkeypatch):
    monkeypatch.setenv("CODEMITRA_ENGINE", "langgraph")


def _rows(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]


def test_the_checklist_comes_from_the_tasks_own_words():
    price = FG.input_checklist("Make parse_price read prices like ₹1,234.50")
    assert any("₹, Rs., INR" in x for x in price) and price[-1].startswith("one input the task does not show")
    dates = FG.input_checklist("days_between two dates")
    assert any("leap year" in x for x in dates)
    sheet = FG.input_checklist("Add two rows to stock.xlsx and keep the Total right")
    assert any("Total row that stays last" in x for x in sheet)
    assert FG.input_checklist("rename the module") == ["one input the task does not show at all, chosen by you"]


def test_tests_are_counted_in_the_files(tmp_path):
    (tmp_path / "test_a.py").write_text("def test_a():\n    pass\n\n\nasync def test_b():\n    pass\n", encoding="utf-8")
    assert FG.count_tests(tmp_path, ["test_a.py", "missing.py"]) == 2


def _run(tmp_path, monkeypatch, on: bool, script):
    if on:
        monkeypatch.setenv("CODEMITRA_CHECKLIST", "1")
    (tmp_path / "tests").mkdir()
    ws = T.Workspace(tmp_path, test_command="python -m pytest -q tests", read_only=())
    m = Chat(script=script, seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("T1: Make parse_price read prices", ws, m, record_path=rec, record_ctx={"task_id": "T1"},
                  edge_cases=True, max_steps=12)
    notes = [str(x.content) for s in m.seen if "messages" in s for x in s["messages"]]
    return res, _rows(rec), notes


def test_a_spec_task_tests_each_checklist_item_before_done(tmp_path, monkeypatch):
    script = [AIMessage(content="", tool_calls=[tc("write_file", 0, path="tests/test_p.py", content=TEST1),
                                                tc("write_file", 1, path="p.py", content=CODE), tc("run_tests", 2)]),
              AIMessage(content="", tool_calls=[tc("append_file", 3, path="tests/test_p.py", content=MORE1),
                                                tc("run_tests", 4)]),
              AIMessage(content="", tool_calls=[tc("append_file", 5, path="tests/test_p.py", content=MORE2),
                                                tc("run_tests", 6)])]
    res, rows, notes = _run(tmp_path, monkeypatch, True, script)
    assert res.status == "passed"
    gate = [r for r in rows if r["kind"] == "gate"]
    first = next(r for r in gate if r["check"] == "edge_checklist")
    assert first["tests_before"] == 1 and len(first["items"]) == 3  # currency, text, one of its own
    assert any(r["check"] == "edge_checklist_short" and r["added"] == 1 for r in gate), "1 of 3: sent back once"
    assert any("1. amounts written other ways" in n for n in notes)


def test_a_task_that_adds_too_few_tests_is_sent_back_only_once(tmp_path, monkeypatch):
    script = [AIMessage(content="", tool_calls=[tc("write_file", 0, path="tests/test_p.py", content=TEST1),
                                                tc("write_file", 1, path="p.py", content=CODE), tc("run_tests", 2)]),
              AIMessage(content="", tool_calls=[tc("run_tests", 3)]),
              AIMessage(content="", tool_calls=[tc("run_tests", 4)])]
    res, rows, _ = _run(tmp_path, monkeypatch, True, script)
    assert res.status == "passed", "the gate asks, it never deadlocks"
    assert sum(1 for r in rows if r.get("check") == "edge_checklist_short") == 1


def test_without_the_switch_the_edge_round_is_as_before(tmp_path, monkeypatch):
    script = [AIMessage(content="", tool_calls=[tc("write_file", 0, path="tests/test_p.py", content=TEST1),
                                                tc("write_file", 1, path="p.py", content=CODE), tc("run_tests", 2)]),
              AIMessage(content="", tool_calls=[tc("run_tests", 3)])]
    res, rows, _ = _run(tmp_path, monkeypatch, False, script)
    assert res.status == "passed"
    checks = [r["check"] for r in rows if r["kind"] == "gate"]
    assert "edge_cases" in checks and "edge_checklist" not in checks
