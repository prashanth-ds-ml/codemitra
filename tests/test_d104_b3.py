"""D-104 B3 (Qwen Code Q14): wrong-type tool arguments are fixed from the tool's schema before the call runs."""
import json

import pytest
from langchain_core.messages import AIMessage

from app.core import chat as C
from app.core import loop as L
from app.core.argfix import coerce
from tests.test_chat_core import Model, call, fake_hooks, msgs, project
from tests.test_chat_core import tc as chat_tc
from tests.test_engine_langgraph import Chat, _rows, _ws, tc

SCHEMA = {"type": "object", "properties": {
    "n": {"type": "integer"}, "x": {"type": "number"}, "flag": {"type": "boolean"}, "name": {"type": "string"},
    "names": {"type": "array", "items": {"type": "string"}}, "nums": {"type": "array", "items": {"type": "integer"}},
    "opts": {"type": "object"}, "maybe": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
    "either": {"type": ["integer", "null"]}}}


@pytest.mark.parametrize("key,value,want", [
    ("n", "5", 5), ("n", " 5 ", 5), ("n", "5.0", 5), ("n", "-3", -3),
    ("x", "2.5", 2.5), ("x", "7", 7),
    ("flag", "true", True), ("flag", "False", False), ("flag", "YES", True), ("flag", "no", False),
    ("flag", "1", True), ("flag", "0", False),
    ("names", '["a", "b"]', ["a", "b"]), ("names", "a.py", ["a.py"]), ("nums", "[1, 2]", [1, 2]),
    ("opts", '{"k": 1}', {"k": 1}),
    ("name", 5, "5"), ("name", 2.5, "2.5"),
    ("maybe", "4", 4), ("either", "4", 4),
])
def test_each_clean_conversion_is_made_and_noted(key, value, want):
    fixed, notes = coerce({key: value}, SCHEMA)
    assert fixed == {key: want}
    assert notes == [f"{key}: {value!r} -> {want!r}"]


@pytest.mark.parametrize("key,value", [
    ("n", "abc"), ("n", "5.5"), ("n", ""), ("n", "nan"), ("x", "inf"), ("x", "1_000"),
    ("flag", "maybe"), ("flag", 1),
    ("names", '{"a": 1}'), ("nums", "1"), ("nums", "[1, 2"), ("opts", "[1]"), ("opts", "k=1"),
    ("name", True), ("name", None), ("n", 2.0),
])
def test_unclean_conversions_are_refused_and_left_unchanged(key, value):
    args = {key: value}
    assert coerce(args, SCHEMA) == (args, [])


def test_right_types_unknown_keys_and_null_are_left_alone():
    args = {"n": 5, "x": 1.5, "flag": True, "name": "5", "names": ["a"], "maybe": None, "either": None,
            "other": "5"}
    fixed, notes = coerce(args, SCHEMA)
    assert fixed is args and notes == []
    assert coerce({"n": "5"}, {}) == ({"n": "5"}, [])  # no schema: nothing to go by
    assert coerce({"n": "5"}, {"properties": {"n": {}}}) == ({"n": "5"}, [])  # an untyped parameter


def test_the_input_is_not_changed_in_place():
    args = {"n": "5", "name": "a"}
    fixed, _ = coerce(args, SCHEMA)
    assert args == {"n": "5", "name": "a"} and fixed == {"n": 5, "name": "a"}


def test_solve_fixes_string_numbers_for_read_file_and_records_it(tmp_path):
    ws = _ws(tmp_path, code="def f():\n    return 1\n# three\n")
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("read_file", 0, path="a.py", start="1", end="2")]),
                     AIMessage(content="", tool_calls=[tc("finish", 1, summary="looked")])], seen=[])
    rec = tmp_path / "r.jsonl"
    L.solve("look at f", ws, m, record_path=rec)
    rows = _rows(rec)
    fix = [r for r in rows if r["kind"] == "arg_fix"]
    assert fix and fix[0]["tool"] == "read_file" and fix[0]["notes"] == ["start: '1' -> 1", "end: '2' -> 2"]
    tool = next(r for r in rows if r["kind"] == "tool" and r["name"] == "read_file")
    assert tool["ok"] and tool["args"] == {"path": "a.py", "start": 1, "end": 2}
    assert "def f():" in tool["output"] and "# three" not in tool["output"]


def test_solve_fixes_a_call_written_as_text_too(tmp_path):
    ws = _ws(tmp_path)
    text = '{"name": "read_file", "arguments": {"path": "a.py", "start": "2"}}'
    m = Chat(script=[AIMessage(content=text), AIMessage(content="", tool_calls=[tc("finish", 1, summary="x")])],
             seen=[])
    rec = tmp_path / "r.jsonl"
    L.solve("look at f", ws, m, record_path=rec)
    rows = _rows(rec)
    assert any(r["kind"] == "text_tool_calls" for r in rows)
    assert any(r["kind"] == "arg_fix" and r["notes"] == ["start: '2' -> 2"] for r in rows)


def test_chat_fixes_string_numbers_and_records_it(tmp_path):
    project(tmp_path)
    hooks, _ = fake_hooks()
    s = C.ChatSession(workspace=tmp_path, llm=Model(call(chat_tc("read_file", 1, path="tests/test_calc.py",
                                                                 start="1", end="1")),
                                                    AIMessage(content="It imports add.")), hooks=hooks)
    s.turn(msgs("what does the test check?"))
    rows = [json.loads(x) for x in s.rec.path.read_text(encoding="utf-8").splitlines()]
    fix = [r for r in rows if r["kind"] == "arg_fix"]
    assert fix and fix[0]["tool"] == "read_file" and fix[0]["notes"] == ["start: '1' -> 1", "end: '1' -> 1"]


def test_e223_an_xml_number_keeps_its_written_form_for_a_string_parameter():
    from app.core.parse import xml_tool_calls
    known = {"set_price"}
    calls = xml_tool_calls("<function=set_price><parameter=price>1.50</parameter><parameter=code>007</parameter>"
                           "<parameter=qty>3</parameter><parameter=rate>1.5</parameter></function>", known)
    args = calls[0]["args"]
    assert args == {"price": "1.50", "code": "007", "qty": 3, "rate": 1.5}
    schema = {"type": "object", "properties": {"price": {"type": "string"}, "code": {"type": "string"},
                                               "qty": {"type": "integer"}, "rate": {"type": "number"}}}
    assert coerce(args, schema) == (args, [])  # nothing to fix: the text kept its form
    fixed, notes = coerce({"price": "1.50"}, {"type": "object", "properties": {"price": {"type": "number"}}})
    assert fixed == {"price": 1.5} and notes == ["price: '1.50' -> 1.5"]
