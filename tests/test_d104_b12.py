"""D-104 B1 (named files are real) and B2 (an honest report). Each test fails without its item."""
import json
import os
import time

from langchain_core.messages import AIMessage

from app.core import chat as C
from app.core import finish_gate as FG
from app.core import grounding
from app.core import loop as L
from app.core import tools as T
from tests.test_chat_core import msgs, tc
from tests.test_s24_finish_gate import _change
from tests.test_s24_finish_gate import _gates as _chat_gates
from tests.test_s25_loop_guard import Invoked

TEST = "from days import span\n\n\ndef test_span():\n    assert span(1, 3) == 2\n"
CODE = "def span(a, b):\n    return b - a\n"
OLD = time.time() - 3600


def _gates(path):
    return [r["check"] for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r["kind"] == "gate"]


def _project(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_days.py").write_text(TEST, encoding="utf-8")
    (tmp_path / "utils.py").write_text("X = 1\n", encoding="utf-8")
    os.utime(tmp_path / "utils.py", (OLD, OLD))
    ws = T.Workspace(tmp_path)
    ws.test_command = "python -m pytest -q tests/test_days.py"
    return ws


def _entry(path):
    return {"kind": "create_file", "path": str(path), "existed": True, "before": "", "after": "x"}


# ── B1 (b): a file the answer says it changed must have changed ───────────────────────────────────────────────

def test_a_claimed_edit_of_an_untouched_file_is_found(tmp_path):
    for name in ("utils.py", "calc.py"):
        (tmp_path / name).write_text("X = 1\n", encoding="utf-8")
    said = "I updated `utils.py` and fixed the rounding bug in calc.py."
    assert FG.named_unchanged(said, [_entry(tmp_path / "calc.py")], tmp_path, since=time.time() + 60) == ["utils.py"]


def test_only_explicit_claims_count(tmp_path):
    (tmp_path / "utils.py").write_text("X = 1\n", encoding="utf-8")
    for said in ("I did not change utils.py.", "I'll update utils.py next.", "Should I update utils.py?",
                 "Earlier I updated utils.py.", "The parser now reads utils.py.", "Updated ghost.py."):
        assert FG.named_unchanged(said, [], tmp_path, since=time.time() + 60) == [], said
    assert FG.named_unchanged("I created report.md.", [], tmp_path) == ["report.md"]  # a claimed new file must exist


def test_a_file_a_script_changed_since_the_start_counts_as_changed(tmp_path):
    (tmp_path / "stock.csv").write_text("a\n", encoding="utf-8")
    assert FG.named_unchanged("Updated stock.csv.", [], tmp_path, since=time.time() - 60) == []
    assert FG.named_unchanged("Updated stock.csv.", [], tmp_path, since=time.time() + 60) == ["stock.csv"]


def test_solve_refuses_once_a_claim_of_a_file_it_did_not_change(tmp_path):
    ws = _project(tmp_path)
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("finish", 1, summary="Wrote days.py and updated utils.py")]),
                AIMessage(content="", tool_calls=[tc("finish", 2, summary="Wrote days.py")]))
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=6)
    assert res.status == "passed" and m.calls == 3
    assert _gates(tmp_path / "r.jsonl") == ["named_unchanged"]


def test_the_chat_refuses_once_a_claim_of_a_file_it_did_not_change(tmp_path):
    (tmp_path / "utils.py").write_text("X = 1\n", encoding="utf-8")
    os.utime(tmp_path / "utils.py", (OLD, OLD))
    s = _change(tmp_path, AIMessage(content="", tool_calls=[tc("write_file", 1, path="calc.py", content="Y = 2\n")]),
                AIMessage(content="Wrote calc.py and updated utils.py."), AIMessage(content="Wrote calc.py."))
    res = s.turn(msgs("add Y to calc.py"))
    assert [g["check"] for g in _chat_gates(s)] == ["named_unchanged"] and res.text == "Wrote calc.py."


# ── B1 (a): a file the task or plan step names must exist ─────────────────────────────────────────────────────

def test_files_a_task_names_to_make_or_change(tmp_path):
    (tmp_path / "data.csv").write_text("a\n", encoding="utf-8")
    task = ("Read data.csv and write report.md with the totals. Do not create temp.txt.\n"
            "- Files: `tests/test_t1.py`, `<package>/<module>.py`, `calc.py`")
    assert FG.task_files(task) == ["tests/test_t1.py", "calc.py", "report.md"]
    assert FG.named_missing(task, tmp_path) == ["tests/test_t1.py", "calc.py", "report.md"]
    (tmp_path / "report.md").write_text("# r\n", encoding="utf-8")
    assert "report.md" not in FG.named_missing(task, tmp_path)


def test_solve_refuses_once_when_a_file_the_task_names_is_missing(tmp_path):
    ws = _project(tmp_path)
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("finish", 1, summary="Done")]),
                AIMessage(content="", tool_calls=[tc("write_file", 2, path="notes.md", content="span(a, b)\n")]),
                AIMessage(content="", tool_calls=[tc("finish", 3, summary="Done")]))
    res = L.solve("Write span(a, b) in days.py and write notes.md about it", ws, m, record_path=tmp_path / "r.jsonl",
                  max_steps=8)
    assert res.status == "passed" and m.calls == 4 and (tmp_path / "notes.md").is_file()
    assert _gates(tmp_path / "r.jsonl") == ["task_files"]


def test_a_plan_task_with_a_listed_file_missing_is_sent_back(tmp_path):
    ws = _project(tmp_path)
    task = "T1: span\n- Files: `days.py`, `helpers.py`\n- Done when: `python -m pytest -q tests/test_days.py` passes"
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("finish", 1, summary="Done")]),
                AIMessage(content="", tool_calls=[tc("finish", 2, summary="Done")]))
    L.solve(task, ws, m, record_path=tmp_path / "r.jsonl", max_steps=6, record_ctx={"task_id": "T1"})
    assert "task_files" in _gates(tmp_path / "r.jsonl")


# ── B2: Verified / Not verified from the records ──────────────────────────────────────────────────────────────

def test_honest_report_lines():
    assert grounding.honest_report((True, "3 passed", False), []) == ("tests: 3 passed (run after the last edit)", "")
    v, n = grounding.honest_report((True, "3 passed", True), ["a.py"])
    assert v.startswith("nothing after the last edit") and n == "a.py: no test run after the last change"
    v, n = grounding.honest_report(None, ["a.py", "b.py"])
    assert v == "nothing: no test run" and n == "a.py, b.py: no test run after the last change"
    v, n = grounding.honest_report((False, "1 failed", False), ["a.py"])
    assert "failed" in v and n == "a.py: the last test run failed"


def test_a_passing_solve_says_what_was_verified(tmp_path):
    ws = _project(tmp_path)
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("finish", 1, summary="Done")]))
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=6)
    assert res.status == "passed" and res.not_verified == ""
    assert res.verified.startswith("tests: ") and res.verified.endswith("(run after the last edit)")
    assert res.to_json()["verified"] == res.verified


def test_a_change_after_the_last_test_run_is_not_verified(tmp_path):
    ws = _project(tmp_path)
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content="def span(a, b):\n"
                                                                                             "    return 0\n")]),
                AIMessage(content="", tool_calls=[tc("run_tests", 1)]),
                AIMessage(content="", tool_calls=[tc("write_file", 2, path="extra.py", content="Z = 1\n")]),
                AIMessage(content="I am stuck."), AIMessage(content="Still stuck."), AIMessage(content="Stop."))
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=8)
    assert res.status != "passed"
    assert res.verified.startswith("nothing")
    assert res.not_verified == "days.py, extra.py: no test run after the last change"


def test_the_cli_end_line_prints_both_lists():
    from rich.console import Console

    from app.core.cli import EventPrinter
    console = Console(record=True, width=200)
    EventPrinter(console)(L.Event("done", {"status": "stopped", "summary": "s", "steps": 1, "seconds": 1.0,
                                           "verified": "nothing: no test run", "not_verified": "a.py: why"}))
    out = console.export_text()
    assert "Checked: nothing: no test run" in out and "✗ Not done" in out and "a.py: why" in out


def test_the_prompts_ask_for_honest_outcomes_and_the_about_text_is_true():
    for prompt in (L.SYSTEM_PROMPT, C.CHAT_PROMPT, C.PHASED_PROMPT, C.ONE_PROMPT):
        assert "Report outcomes faithfully" in prompt and "did not verify" in " ".join(prompt.split())
    assert "no tests written before code" not in " ".join(C.ABOUT_CODEMITRA.split())


def test_the_prompts_ask_to_tell_checked_from_assumed():
    """Qwen Code Q6 (2026-12-09): the verified-vs-assumed sentence, next to the Verified / Not verified lines."""
    for prompt in (L.SYSTEM_PROMPT, C.CHAT_PROMPT, C.PHASED_PROMPT, C.ONE_PROMPT):
        flat = " ".join(prompt.split())
        assert "which parts you checked" in flat and "which you only assumed" in flat
