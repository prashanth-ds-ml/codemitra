"""D-102: the partly built reference items finished (ROADMAP P1-P17). Each test fails without its item."""
import json

from langchain_core.messages import AIMessage

from app.core import loop as L
from app.core import tools as T
from tests.test_chat_core import tc
from tests.test_s25_loop_guard import Invoked

TEST = "from days import span\n\n\ndef test_span():\n    assert span(1, 3) == 2\n"
CODE = "def span(a, b):\n    return b - a\n"


def _rows(path, kind):
    return [r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r["kind"] == kind]


def _gates(path):
    return [r["check"] for r in _rows(path, "gate")]


def _project(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_days.py").write_text(TEST, encoding="utf-8")
    ws = T.Workspace(tmp_path)
    ws.test_command = "python -m pytest -q tests/test_days.py"
    return ws


# ── P1: solve's finish gate gets the chat's checks ─────────────────────────────────────────────────────────────

def test_p1_solve_refuses_done_once_when_the_answer_names_a_file_that_does_not_exist(tmp_path):
    ws = _project(tmp_path)
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("finish", 1, summary="Done; the report is in report.csv")]),
                AIMessage(content="", tool_calls=[tc("finish", 2, summary="Done")]))
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=6)
    assert res.status == "passed" and m.calls == 3
    assert _gates(tmp_path / "r.jsonl") == ["missing_output"]


def test_p1_solve_refuses_done_once_when_a_json_file_it_wrote_does_not_parse(tmp_path):
    ws = _project(tmp_path)
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("write_file", 1, path="cfg.json", content="{'a': 1,}")]),
                AIMessage(content="", tool_calls=[tc("finish", 2, summary="Done")]),
                AIMessage(content="", tool_calls=[tc("finish", 3, summary="Done")]))
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=6)
    assert res.status == "passed" and m.calls == 4
    assert _gates(tmp_path / "r.jsonl") == ["broken_json"]


def test_p1_a_long_task_is_shown_again_once_before_done_with_the_extras_on(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEMITRA_LOOP_EXTRAS", "1")  # measured first, as the diff review is (ROADMAP rule)
    ws = _project(tmp_path)
    task = "Write span(a, b).\n- it returns b minus a\n- it is in days.py\n- the test in tests/test_days.py passes"
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("finish", 1, summary="Done")]),
                AIMessage(content="", tool_calls=[tc("finish", 2, summary="Done, all checked")]))
    res = L.solve(task, ws, m, record_path=tmp_path / "r.jsonl", max_steps=6)
    assert res.status == "passed" and m.calls == 4   # the re-read, then the diff review (both extras)
    assert _gates(tmp_path / "r.jsonl") == ["recheck", "review_diff"]


def test_p1_without_the_extras_a_long_task_is_not_shown_again(tmp_path, monkeypatch):
    monkeypatch.delenv("CODEMITRA_LOOP_EXTRAS", raising=False)
    ws = _project(tmp_path)
    task = "Write span(a, b).\n- it returns b minus a\n- it is in days.py\n- the test in tests/test_days.py passes"
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("finish", 1, summary="Done")]))
    res = L.solve(task, ws, m, record_path=tmp_path / "r.jsonl", max_steps=6)
    assert res.status == "passed" and m.calls == 2 and _gates(tmp_path / "r.jsonl") == []


def test_p1_a_short_task_with_no_files_named_finishes_at_once(tmp_path):
    ws = _project(tmp_path)
    m = Invoked(AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
                AIMessage(content="", tool_calls=[tc("finish", 1, summary="Done")]))
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=6)
    assert res.status == "passed" and m.calls == 2 and _gates(tmp_path / "r.jsonl") == []


# ── P2: "tests pass" counts only from a run after the last change ──────────────────────────────────────────────

def test_p2_a_change_after_the_last_passing_run_makes_it_stale():
    from app.core import grounding as G
    passed = ("run_tests", True, "3 passed in 0.1s")
    edit = ("edit_file", True, "Edited calc.py.")
    assert not G.stale_tests([edit, passed])
    assert G.stale_tests([passed, edit])
    assert not G.stale_tests([passed, ("edit_file", False, "✗ Could not find the old text")])  # a refused edit
    said = G.claims("Done, all tests pass.", [passed, edit], changed=True)
    assert {c["verdict"] for c in said} == {"false"}
    assert {c["verdict"] for c in G.claims("Done, all tests pass.", [edit, passed], changed=True)} == {"true"}
    assert G.unbacked("All tests pass.", [passed, edit], changed=True)


def test_p2_the_gate_order_has_the_stale_check_after_failed_tests():
    from app.core import finish_gate as FG
    assert FG.ORDER.index("stale_tests") == FG.ORDER.index("tests_failed") + 1
    assert "run_tests again" in FG.STALE_NOTE


# ── P3: a cut-off tool call in solve gets its cause, not a blind retry ─────────────────────────────────────────

class ResponseError(Exception):
    """Named like ollama.ResponseError, which is what Ollama raises for a tool call it cannot read."""


class Seen(Invoked):
    """The scripted model; an Exception in the script is raised; every call's last message is kept."""

    def __init__(self, *replies):
        super().__init__(*replies)
        self.last_msgs = []

    def invoke(self, messages):
        self.last_msgs.append(str(messages[-1].content))
        reply = self.replies[0] if self.replies else None
        if isinstance(reply, Exception):
            self.replies.pop(0)
            self.calls += 1
            raise reply
        return super().invoke(messages)


def _cut_run(tmp_path, first):
    ws = _project(tmp_path)
    m = Seen(first,
             AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
             AIMessage(content="", tool_calls=[tc("finish", 1, summary="Done")]))
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=6)
    return res, m, _rows(tmp_path / "r.jsonl", "cut_call")


def test_p3_an_unreadable_call_is_answered_with_its_cause_once_not_retried(tmp_path):
    res, m, cuts = _cut_run(tmp_path, ResponseError("XML syntax error on line 3: unexpected EOF"))
    assert res.status == "passed" and m.calls == 3, "one note, then the next call; no blind retry of the same call"
    assert len(cuts) == 1 and cuts[0]["at_cap"] is False
    assert "same call will fail again" in m.last_msgs[1]


def test_p3_invalid_tool_call_arguments_get_the_malformed_note(tmp_path):
    bad = AIMessage(content="", invalid_tool_calls=[{"name": "write_file", "args": "{\"path\": ", "id": "x1",
                                                      "error": "unterminated JSON", "type": "invalid_tool_call"}])
    res, m, cuts = _cut_run(tmp_path, bad)
    assert res.status == "passed" and len(cuts) == 1 and "unterminated JSON" in m.last_msgs[1]


def test_p3_a_call_cut_at_the_output_cap_is_told_to_write_in_parts(tmp_path):
    cut = AIMessage(content="<function=write_file><parameter=path>days.py</parameter><parameter=content>def span(",
                    response_metadata={"done_reason": "length"})
    res, m, cuts = _cut_run(tmp_path, cut)
    assert res.status == "passed" and cuts[0]["at_cap"] is True
    assert "append_file" in m.last_msgs[1] and "output limit" in m.last_msgs[1]


# ── P4: the chat shows calls left only near the end of the turn ─────────────────────────────────────────────────

def test_p4_the_chat_says_calls_left_only_in_the_last_five(tmp_path):
    from app.core import chat as C
    from tests.test_chat_core import Model, fake_hooks, msgs
    for i in range(8):
        (tmp_path / f"d{i}").mkdir()
        (tmp_path / f"d{i}" / "a.py").write_text("x = 1\n", encoding="utf-8")
    reads = [AIMessage(content="", tool_calls=[tc("list_files", i, path=f"d{i}")]) for i in range(8)]
    s = C.ChatSession(workspace=tmp_path, llm=Model(*reads, AIMessage(content="Here it is.")), hooks=fake_hooks()[0],
                      mode="auto-edit")
    s.turn(msgs("look around"), max_steps=9)
    left = [r["left"] for r in map(json.loads, s.rec.path.read_text(encoding="utf-8").splitlines())
            if r["kind"] == "calls_left"]
    assert left == [5, 4, 3, 2]


# ── P5, P6, P7, P9: the ladder ──────────────────────────────────────────────────────────────────────────────────

MISS = "✗ Could not find the old text in 'a.py'. Check spaces and indentation."


def test_p5_edit_file_is_turned_off_after_3_failures_in_a_row_and_points_to_write_file():
    from app.agents.limits import LoopGuard
    g = LoopGuard(max_failures=4)
    notes = [g.hint("edit_file", {"path": "a.py", "old": f"x{i}"}, MISS, False) for i in range(3)]
    assert "turned off" in notes[2] and "write_file" in notes[2] and g.last == "tool_off"
    refused = g.before("edit_file", {"path": "a.py", "old": "x9"})
    assert refused.startswith("✗ Not run:") and "write the whole file" in refused
    assert g.before("write_file", {"path": "a.py", "content": "x = 1\n"}) is None


def test_p6_the_same_error_three_times_with_other_calls_between_gets_one_directive():
    from app.agents.limits import LoopGuard
    g = LoopGuard()
    err = "✗ Exit code 1: ModuleNotFoundError: No module named 'calc' (line 12)"
    seen = []
    for i in range(3):
        seen.append(g.hint("run_command", {"command": f"python run{i}.py"}, err.replace("12", str(10 + i)), False))
        g.hint("run_command", {"command": f"ls {i}"}, "a.py", True)  # a success between: not "in a row"
    assert "Stop retrying the same approach" in seen[2] and "No module named" in seen[2]
    assert not any("Stop retrying" in n for n in seen[:2])


def test_p7_the_same_search_in_other_words_turns_web_search_off_until_a_file_is_written():
    from app.agents.limits import LoopGuard
    g = LoopGuard()
    qs = ["python dataclass default list", "default list python dataclass", "dataclass python default list"]
    notes = [g.hint("web_search", {"query": q}, "# results", True) for q in qs]
    assert "turned off" in notes[2] and g.last == "search_off"
    assert "the same search was made 3 times" in g.before("web_search", {"query": "something else"})
    assert g.before("fetch_url", {"url": "https://example.org"}) is None  # reading what was found stays


def test_p7_a_write_between_searches_resets_the_count():
    from app.agents.limits import LoopGuard
    g = LoopGuard()
    g.hint("web_search", {"query": "a b c words here"}, "# r", True)
    g.hint("web_search", {"query": "here words a b c"}, "# r", True)
    g.hint("write_file", {"path": "a.py"}, "Wrote a.py", True)
    assert "turned off" not in g.hint("web_search", {"query": "words here a b c"}, "# r", True)


def test_p9_a_turned_off_tool_says_where_the_task_stands():
    from app.agents.limits import LoopGuard, progress_snapshot
    g = LoopGuard(max_failures=4)
    g.snapshot = lambda: progress_snapshot(["a.py"], "1 failed, 2 passed")
    for i in range(3):
        g.hint("edit_file", {"path": "a.py", "old": f"x{i}"}, MISS, False)
    refused = g.before("edit_file", {"path": "a.py", "old": "y"})
    assert "files changed: a.py; last test run: 1 failed, 2 passed." in refused
    assert progress_snapshot([], "") == "files changed: none; last test run: none yet."


# ── P8: empty replies: a reminder, then a fresh round, then stop ────────────────────────────────────────────────

def test_p8_the_second_empty_reply_starts_a_fresh_round_and_the_task_can_still_pass(tmp_path):
    ws = _project(tmp_path)
    m = Seen(AIMessage(content=""), AIMessage(content="<think>I should write days.py but"),
             AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
             AIMessage(content="", tool_calls=[tc("finish", 1, summary="Done")]))
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=8)
    assert res.status == "passed"
    assert len(_rows(tmp_path / "r.jsonl", "empty_reset")) == 1
    assert len(_rows(tmp_path / "r.jsonl", "unclosed_think")) == 1
    assert "Round 2" in m.last_msgs[2] or "round 2" in m.last_msgs[2].lower()


KNOWN = {"read_file", "run_tests", "write_file"}


def test_p10_a_call_written_as_an_expression_runs_only_through_the_three_gates():
    from app.core.parse import text_tool_calls
    calls, err = text_tool_calls('read_file(path="a.py", start=3)', KNOWN)
    assert err == "" and calls[0]["name"] == "read_file" and calls[0]["args"] == {"path": "a.py", "start": 3}
    assert text_tool_calls("```python\nrun_tests()\n```", KNOWN)[0][0]["name"] == "run_tests"
    assert text_tool_calls('I will now call read_file(path="a.py").', KNOWN)[0] == []      # not the whole text
    assert text_tool_calls('delete_all(path="/")', KNOWN)[0] == []                          # not a known tool
    assert text_tool_calls('read_file(path=open("x").read())', KNOWN)[0] == []              # not a plain value
    assert text_tool_calls('read_file("a.py")', KNOWN)[0] == []                             # positional


def test_p11_a_call_inside_a_code_fence_is_an_example_not_a_call():
    from app.core.parse import text_tool_calls
    shown = ("To write a file, the call looks like this:\n```\n<function=write_file><parameter=path>x.py"
             "</parameter><parameter=content>x = 1</parameter></function>\n```")
    assert text_tool_calls(shown, KNOWN)[0] == []
    real = "<function=write_file><parameter=path>x.py</parameter><parameter=content>x = 1</parameter></function>"
    assert text_tool_calls(real, KNOWN)[0][0]["args"]["path"] == "x.py"


def test_p11_entities_are_decoded_only_when_the_value_has_no_raw_tags():
    from app.core.parse import text_tool_calls

    def content(value):
        call = f"<function=write_file><parameter=path>a</parameter><parameter=content>{value}</parameter></function>"
        return text_tool_calls(call, KNOWN)[0][0]["args"]["content"]
    assert content("if a &lt; b &amp;&amp; c:") == "if a < b && c:"
    assert content("<p>Tom &amp; Jerry</p>") == "<p>Tom &amp; Jerry</p>"   # HTML: its &amp; is meant


def test_p12_a_miss_that_differs_only_in_spaces_inside_lines_says_so(tmp_path):
    import pytest
    (tmp_path / "a.py").write_text("def f(a, b):\n    total = a+b\n    return total\n", encoding="utf-8")
    ws = T.Workspace(tmp_path)
    T.read_file(ws, "a.py")
    with pytest.raises(T.ToolError) as e:
        T.edit_file(ws, "a.py", "total = a + b", "total = a - b")
    assert "spaces inside the lines differ" in str(e.value) and "2|     total = a+b" in str(e.value)
    with pytest.raises(T.ToolError) as e:
        T.edit_file(ws, "a.py", "total = a * c", "x")
    assert "spaces inside the lines" not in str(e.value)  # a real difference is not called a spacing one


def test_p13_long_command_output_keeps_head_and_tail_and_spills_the_rest(tmp_path):
    from app.agents.shell import SHOWN_LINES, ShellResult
    lines = [f"line {i}" for i in range(100)]
    r = ShellResult(command="python big.py", cwd=str(tmp_path), exit_code=1, output_lines=lines)
    out = r.to_llm_summary(spill_dir=tmp_path / ".codemitra" / "output")
    assert "line 0" in out and "line 5" in out and "line 6\n" not in out      # head: 1/5 of 30
    assert "line 99" in out and "line 76" in out and "line 75\n" not in out   # tail: 4/5 of 30
    assert "70 lines cut; the full output is in" in out
    spilled = next((tmp_path / ".codemitra" / "output").glob("command-*.txt"))
    assert spilled.read_text(encoding="utf-8").splitlines() == lines
    ws = T.Workspace(tmp_path)
    assert "line 50" in T.read_file(ws, ".codemitra/output/" + spilled.name)  # the model can read it
    short = ShellResult(command="echo", cwd=str(tmp_path), exit_code=0, output_lines=["hi"])
    assert "Output:\nhi" in short.to_llm_summary() and SHOWN_LINES == 30


class Prefix(Invoked):
    """Keeps what every call starts with: its first two messages and the tools bound."""

    def __init__(self, *replies):
        super().__init__(*replies)
        self.starts, self.tools = [], []

    def bind_tools(self, specs):
        self.tools.append(json.dumps(specs, sort_keys=True, default=str))
        return super().bind_tools(specs)

    def stream(self, messages):  # invoke() goes through stream() too
        self.starts.append([(type(m).__name__, str(m.content)) for m in messages[:2]])
        return super().stream(messages)


def test_p14_every_solve_call_starts_with_the_same_prefix(tmp_path):
    """dsh: a stable prefix lets Ollama reuse its KV cache; a per-call note at the start would re-read everything."""
    ws = _project(tmp_path)
    (tmp_path / "days.py").write_text("def span(a, b):\n    return 0\n", encoding="utf-8")
    m = Prefix(AIMessage(content="", tool_calls=[tc("read_file", 0, path="days.py")]),
               AIMessage(content="", tool_calls=[tc("run_tests", 1)]),
               AIMessage(content="", tool_calls=[tc("edit_file", 2, path="days.py", old="return 0",
                                                    new="return b - a")]),
               AIMessage(content="", tool_calls=[tc("finish", 3, summary="Done")]))
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=8)
    assert res.status == "passed" and len(m.starts) == 4
    assert m.starts[0][0][0] == "SystemMessage"
    assert all(s == m.starts[0] for s in m.starts), "the system message and the task message never change"
    assert len(set(m.tools)) == 1, "the same tools, in the same order, on every call"


def test_p14_the_chat_keeps_its_system_message_across_turns(tmp_path):
    from app.core import chat as C
    from tests.test_chat_core import fake_hooks, msgs
    m = Prefix(AIMessage(content="One."), AIMessage(content="Two."))
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=fake_hooks()[0], mode="auto-edit")
    history = msgs("hello")
    s.turn(history)
    history += msgs("and again")[1:]
    s.turn(history)
    assert len(m.starts) == 2 and m.starts[0][0] == m.starts[1][0] and m.starts[0][0][0] == "SystemMessage"


def _fault_run(tmp_path, faults):
    from app.core.replay import FaultModel
    ws = _project(tmp_path)
    m = FaultModel([AIMessage(content="", tool_calls=[tc("write_file", 0, path="days.py", content=CODE)]),
                    AIMessage(content="", tool_calls=[tc("finish", 1, summary="Done")])], faults)
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=8, call_timeout=30)
    return res, m


def test_p15_each_fault_alone_is_survived(tmp_path):
    for fault in ("error", "timeout", "empty", "cut", "think"):
        (tmp_path / fault).mkdir()
        res, m = _fault_run(tmp_path / fault, {1: fault})
        assert res.status == "passed", (fault, res.status, res.summary)
        assert m.calls == 3, fault  # the fault, then the two scripted replies


def test_p15_a_model_that_fails_twice_in_a_row_ends_the_run_as_an_error_never_a_pass(tmp_path):
    res, _ = _fault_run(tmp_path, {1: "error", 2: "error"})
    assert res.status == "error" and "failed twice" in res.summary


def test_p15_unknown_faults_are_refused():
    import pytest
    from app.core.replay import FaultModel
    with pytest.raises(ValueError):
        FaultModel([], {1: "meteor"})


def test_p16_specbench_scores_milestones_weighted_and_pass_at_k():
    from bench import specbench as S

    def row(item, n, passed, ms):
        return {"item": item, "repeat": n, "passed": passed, "claimed": passed, "split": "learn", "kind": "project",
                "process": 1.0, "seconds": 1, "tokens": 1, "milestones": ms}
    rows = [row("a", n, True, 1.0) for n in (1, 2, 3)] + [row("b", 1, True, 1.0), row("b", 2, False, 2 / 3),
                                                          row("b", 3, False, 0.0)]
    s = S.summarize(rows)
    assert s["score"] == round(4 / 6, 3) and s["milestones"] == round((4 + 2 / 3) / 6, 3)
    assert s["weighted"] == round(4 / 7 * s["milestones"] + 3 / 7 * s["score"], 3)
    assert (s["pass_at_k"], s["pass_all_k"], s["k"]) == (1.0, 0.5, 3)
    assert "pass@3 1.0 · pass^3 0.5" in S.report(rows)
    assert S.milestones({"passed_tasks": 2, "total_tasks": 3}, False) == round(2 / 3, 3)
    assert S.milestones({}, True) == 1.0 and S.milestones({}, False) == 0.0


def test_p8_three_empty_replies_still_stop(tmp_path):
    ws = _project(tmp_path)
    m = Seen(AIMessage(content=""), AIMessage(content=""), AIMessage(content=""))
    res = L.solve("span", ws, m, record_path=tmp_path / "r.jsonl", max_steps=8)
    assert res.status == "stopped" and m.calls == 3
