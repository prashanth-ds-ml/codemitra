"""E-323 / E-324 (live 2026-12-23): the calculator's parser never moved past "[". The model was told only "Tests timed
out after 120s." eight times, guessed at imports and test setup, and the turn went on for 38 minutes."""
import json

from langchain_core.messages import AIMessage

from app.core import chat as C
from app.core import evidence as EV
from app.core import tools as T
from tests.test_chat_core import fake_hooks, tc
from tests.test_phased import _msgs
from tests.test_trust_d077 import Spy

ENGINE = '''def parse(text):
    i, out = 0, []
    while i < len(text):
        if text[i].isdigit():
            out.append(text[i])
            i += 1
    return out
'''
TESTS = '''from engine import parse


def test_digits():
    assert parse("12") == ["1", "2"]


def test_wrong():
    assert parse("1") == ["2"]


def test_matrix():
    assert parse("[1]")
'''


def _hanging(tmp_path):
    (tmp_path / "engine.py").write_text(ENGINE, encoding="utf-8")
    (tmp_path / "test_engine.py").write_text(TESTS, encoding="utf-8")
    return T.Workspace(tmp_path, test_timeout_s=6)


def test_a_hang_names_the_test_the_line_and_the_first_failure(tmp_path):
    run = T.run_tests(_hanging(tmp_path))
    assert not run.passed
    assert "test_matrix never ended" in run.summary and "engine.py:" in run.summary and "in parse" in run.summary
    assert "Before it: 1 passed, 1 failed" in run.output
    assert "The first failing test:" in run.output and "test_wrong" in run.output
    assert "called from: test_engine.py:" in run.output
    assert T.test_summary("FAILED (in x/): " + run.output).startswith("Tests timed out after 6s: test_matrix")


def test_a_slow_test_that_ends_leaves_no_stack_in_the_output(tmp_path):
    (tmp_path / "test_slow.py").write_text("import time\n\n\ndef test_slow():\n    time.sleep(2.5)\n", encoding="utf-8")
    run = T.run_tests(T.Workspace(tmp_path, test_timeout_s=7))  # pytest prints the stack after 1 s
    assert run.passed and "Timeout (" not in run.raw and "Thread 0x" not in run.raw


def test_the_place_is_the_projects_own_code_not_the_library(tmp_path):
    lib = tmp_path / ".venv" / "Lib" / "site-packages" / "pytest.py"
    printed = (f'Timeout (0:00:30)!\nThread 0x01 (most recent call first):\n  File "{lib}", line 3 in run\n'
               f'  File "{tmp_path / "a.py"}", line 9 in wait\n  File "{tmp_path / "test_a.py"}", line 4 in test_a\n')
    assert T.hang_place(tmp_path, printed) == ("test_a", [("a.py", 9, "wait"), ("test_a.py", 4, "test_a")])
    assert T.hang_place(tmp_path, "nothing") == ("", [])


def test_a_hang_is_worse_than_any_failure():
    assert T.fail_count("3 failed, 2 passed in 1s") == 3 < T.fail_count("INTERNALERROR") < T.fail_count(
        "Tests timed out after 120s: test_a never ended")


# ── E-324: code stops a turn whose fixes make no progress ──────────────────────────────────────────────────────

def _rounds(tmp_path, outs):
    s = C.ChatSession(workspace=tmp_path, llm=Spy(), hooks=fake_hooks()[0])
    (tmp_path / "test_a.py").write_text("def test_a():\n    assert 0\n", encoding="utf-8")
    it = iter(outs)
    s._run = lambda name, args, plan: (next(it), False)
    res, stops = C.TurnResult(), []
    for _ in outs:
        s._test_after_change(res, 1)
        stops.append(bool(res.give_up))
    return stops


def test_three_tries_without_progress_stop_the_turn(tmp_path):
    assert _rounds(tmp_path, ["4 failed in 1s"] * 3) == [False, False, True]
    assert _rounds(tmp_path, ["Tests timed out after 120s"] * 3) == [False, False, True]


def test_it_goes_on_while_each_try_leaves_fewer_failures_but_not_for_ever(tmp_path):
    assert _rounds(tmp_path, [f"{n} failed in 1s" for n in (9, 7, 5, 3)]) == [False] * 4
    assert _rounds(tmp_path, [f"{n} failed in 1s" for n in (9, 8, 7, 6, 5, 4)])[-1] is True
    assert _rounds(tmp_path, [f"{n} failed in 1s" for n in (9, 7, 5, 5)]) == [False, False, False, True]


def test_the_model_cannot_go_on_after_the_stop(tmp_path):
    (tmp_path / "calc.py").write_text("V = 0\n", encoding="utf-8")
    (tmp_path / "test_calc.py").write_text("from calc import V\n\n\ndef test_v():\n    assert V == 99\n", encoding="utf-8")
    edits = [AIMessage(content="", tool_calls=[tc("edit_file", 10 + n, path="calc.py", old=f"V = {n}", new=f"V = {n + 1}")])
             for n in range(8)]
    m = Spy(AIMessage(content="", tool_calls=[tc("make_change", 1, what="fix v")]),
            AIMessage(content="", tool_calls=[tc("read_file", 2, path="calc.py")]), *edits)
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=fake_hooks()[0])
    res = s.phased(_msgs("fix V in calc.py"))
    assert (tmp_path / "calc.py").read_text(encoding="utf-8") == "V = 3\n"  # three tries, not eight
    assert res.stopped and res.give_up and C.STUCK_STOP in res.stop_reason and "1 failed" in res.stop_reason
    rows = [json.loads(x) for x in s.rec.path.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert [r["check"] for r in rows if r["kind"] == "loop_guard"][-1] == "no_progress"


# ── E-328: the evidence stays readable ─────────────────────────────────────────────────────────────────────────

def test_many_commands_are_counted_and_say_why_they_failed():
    out = "Command: x\nCWD: y\nExit code: 1  [FAILED]\nOutput:\nboom"
    tools = [("run_command", n % 2 == 0, out) for n in range(5)] + [("run_tests", False, "FAILED: 2 failed in 1s")]
    line = EV.ran_line(tools, [{"command": f"cmd {n}"} for n in range(5)] + [{}])
    assert "5 commands: 2 failed, the last `cmd 4`: ok" in line and "tests: 2 failed" in line and "Command:" not in line
    assert EV.ran_line(tools[1:2], [{"command": "c"}]) == "`c`: failed (exit 1)"


def test_a_file_changed_and_put_back_says_so():
    assert EV.changed_line([{"rel": "t.py", "via": "tool", "diff": ""}]) == "`t.py` (changed and put back)"
