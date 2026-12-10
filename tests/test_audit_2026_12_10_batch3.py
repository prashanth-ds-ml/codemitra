"""Audit 2026-12-10, batch 3: one regression test per item."""
import json

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.core import chat as C
from tests.test_chat_core import Model, fake_hooks, tc


def _rows(s):
    return [json.loads(x) for x in s.rec.path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _phased_msgs(text):
    return [SystemMessage(content=C.PHASED_PROMPT), HumanMessage(content=text)]


# ── #1: an empty decide reply is nudged once; a second empty reply is an error, not "answered" ─────────────────────

def test_empty_decide_reply_is_nudged_then_recorded_empty(tmp_path):
    """Item 1 (chat_lc.py): the decide call (one step) never nudged an empty reply and recorded it "answered"."""
    m = Model(AIMessage(content=""), AIMessage(content=""))
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=fake_hooks()[0])
    s.phased(_phased_msgs("hello there"))
    rows = _rows(s)
    assert m.calls == 2 and any(r["kind"] == "empty_answer" for r in rows)
    assert [r["outcome"] for r in rows if r["kind"] == "turn_end"] == ["empty"]

    m2 = Model(AIMessage(content=""), AIMessage(content="Hi, what shall we work on?"))
    (tmp_path / "two").mkdir()
    s2 = C.ChatSession(workspace=tmp_path / "two", llm=m2, hooks=fake_hooks()[0])
    res = s2.phased(_phased_msgs("hello there"))
    assert res.text == "Hi, what shall we work on?"
    assert [r["outcome"] for r in _rows(s2) if r["kind"] == "turn_end"] == ["answered"]


# ── #2: an empty reviewer reply is an error, never "No material issues found." ─────────────────────────────────────

def test_empty_reviewer_reply_is_not_a_pass():
    """Item 2 (reviewer.py): an empty reply became "No material issues found." (a pass)."""
    from types import SimpleNamespace

    from app.agents import reviewer

    class Empty:
        def invoke(self, messages):
            return SimpleNamespace(content="   ")

    r = reviewer.run(Empty(), "Review", "diff --git a/x b/x")
    assert "no material issues" not in r.summary.lower()
    assert "no answer" in r.summary.lower() and r.ok is False


# ── #3: a phased turn counts the decide call's tokens and time to first word ──────────────────────────────────────

def _usage(i, o):
    return {"input_tokens": i, "output_tokens": o, "total_tokens": i + o}


def test_phased_turn_keeps_the_decide_calls_tokens_and_first_s(tmp_path):
    """Item 3 (chat.py phased paths): the decide call's tokens_in/out and first_s were dropped."""
    from types import SimpleNamespace

    hooks = fake_hooks()[0]
    firsts = [1.5, 9.0, 9.0, 9.0]

    def stream(chunks):
        msg = None
        for c in chunks:
            msg = c
        return SimpleNamespace(message=msg, text=(msg.content if msg else ""), stopped=False, printed=True,
                               first_s=firsts.pop(0))
    hooks.stream = stream
    (tmp_path / "game.py").write_text("def step(s):\n    return s + 1\n", encoding="utf-8")
    m = Model(AIMessage(content="", tool_calls=[tc("look_at_code", 1, what="step")], usage_metadata=_usage(100, 5)),
              AIMessage(content="It adds one (game.py:2).", usage_metadata=_usage(200, 7)))
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=hooks)
    res = s.phased(_phased_msgs("how does step work?"))
    assert res.text.startswith("It adds one")
    assert (res.tokens_in, res.tokens_out, res.first_s, res.steps) == (300, 12, 1.5, 2)

    # the decide call asked again (the same answer as before): both decide calls count
    m2 = Model(AIMessage(content="Hello! What shall we do?", usage_metadata=_usage(50, 4)),
               AIMessage(content="Fine, tomorrow then.", usage_metadata=_usage(60, 3)))
    firsts[:] = [2.0, 8.0]
    (tmp_path / "two").mkdir()
    s2 = C.ChatSession(workspace=tmp_path / "two", llm=m2, hooks=hooks)
    msgs = [SystemMessage(content=C.PHASED_PROMPT), HumanMessage(content="hi"),
            AIMessage(content="Hello! What shall we do?"), HumanMessage(content="maybe tomorrow")]
    res2 = s2.phased(msgs)
    assert res2.text == "Fine, tomorrow then." and m2.calls == 2
    assert (res2.tokens_in, res2.tokens_out, res2.first_s, res2.steps) == (110, 7, 2.0, 2)


# ── #4: a bug report without a change verb reaches the debug flow ───────────────────────────────────────────────────

def test_bug_reports_without_action_verbs_reach_the_debug_flow():
    """Item 4 (intent.py + debug_flow.py): "mean([]) gives the wrong answer", "I get ZeroDivisionError" were "general";
    "I get ValueError when I run it" was a change request the debug flow did not take."""
    from app.core import debug_flow as D
    from app.core import intent as I

    for text in ("add() gives wrong result", "I get ValueError when I run it", "mean([]) gives the wrong answer",
                 "I get ZeroDivisionError", "calc.py crashes on empty input"):
        kind = I.classify(text)
        assert kind == "small" and D.wants(text, kind), (text, kind)
    for text, kind in (("why does add() give the wrong result?", "question"), ("hi, how are you?", "chat"),
                       ("what is a ValueError?", "general")):
        assert I.classify(text) == kind, text


# ── #5: a change after the passing test run in the same turn: the session's tests are not "ok" ─────────────────────

def test_session_tests_ok_is_false_after_a_later_change(tmp_path):
    """Item 5 (chat.py `_session_tests_ok`): a passing run followed by an edit in the same turn counted as ok."""
    s = C.ChatSession(workspace=tmp_path, llm=Model(), hooks=fake_hooks()[0])
    s.turn_tools = [("run_tests", True, "1 passed"), ("edit_file", True, "ok")]
    s._end_facts("", [])
    assert s._session_tests_ok is False
    s.turn_tools = [("edit_file", True, "ok"), ("run_tests", True, "1 passed")]
    s._end_facts("", [])
    assert s._session_tests_ok is True


# ── #6: a run_tests call that was refused (never ran) is not a failed test run ──────────────────────────────────────

def test_refused_run_tests_is_not_a_test_run(tmp_path):
    """Item 6 (chat_lc.py): a refused run_tests ("not part of this step", a turned-off tool) counted as a failed run."""
    m = Model(AIMessage(content="", tool_calls=[tc("look_up", 1, what="pytest docs")]),
              AIMessage(content="", tool_calls=[tc("run_tests", 2)]),
              AIMessage(content="Pytest finds files named test_*.py."))
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=fake_hooks()[0])
    res = s.phased(_phased_msgs("how does pytest find tests? search the web"))
    assert res.text.startswith("Pytest finds")
    assert any(n == "run_tests" and not ok for n, ok, _ in s.turn_tools)  # it was refused
    assert res.tests_run == 0 and res.last_test_ok is None
    assert [r["outcome"] for r in _rows(s) if r["kind"] == "turn_end"] == ["answered"]


# ── #7: the fix flow's "Changed" list names only files that differ from before the run ─────────────────────────────

def test_fix_flow_does_not_list_rolled_back_files_as_changed(tmp_path):
    """Item 7 (fix_flow.py): attempts that were taken back were still listed as changed/kept."""
    from app.core import fix_flow as X
    from tests.test_fix_flow import UTILS, _fix_only, block
    from tests.test_stream_guard import Streaming

    ws = _fix_only(tmp_path, UTILS)
    m = Streaming(script=[block(f"def balance(paid, owed):\n    return paid * {i}\n") for i in range(2, 6)], seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "stuck"
    assert res.summary.endswith("Kept only changes that made fewer tests fail: nothing."), res.summary


# ── #8: the resume brief keeps the first uncommitted file's name whole ──────────────────────────────────────────────

def test_resume_brief_keeps_the_first_uncommitted_file_name(tmp_path, monkeypatch):
    """Item 8 (resume.py): `.strip()` then `c[3:]` turned " M foo.py" into "oo.py" (same bug as E-213)."""
    import subprocess
    from types import SimpleNamespace

    from app.core import resume

    def fake_run(cmd, **kw):
        out = " M foo.py\n?? bar.py\n" if "status" in cmd else ""
        return SimpleNamespace(returncode=0, stdout=out, stderr="")
    monkeypatch.setattr(resume.subprocess, "run", fake_run)
    assert resume.subprocess is subprocess
    text = resume.brief(tmp_path)
    assert "2 file(s): foo.py, bar.py" in text, text


# ── #9: `improve --chat` judge runs are not imported as your sessions ──────────────────────────────────────────────

def test_improve_chat_judge_runs_are_not_stored_as_sessions():
    """Item 9 (store.py): the judge's case records under harness/runs/<stamp>-chat/ were mirrored into the store."""
    from app.core import harness as H
    from app.core import store

    judge = H.home() / "harness" / "runs" / "20261210-101010-chat" / "base" / "behaviour-1.jsonl"
    judge.parent.mkdir(parents=True, exist_ok=True)
    judge.write_text('{"kind": "session"}\n', encoding="utf-8")
    assert store.mirror_path(judge) is None
    assert store.import_all([]) == {"files": 0, "lines": 0}
    assert not any("-chat" in str(p) for p in store.stored_files())


# ── #10: a Notes bullet that starts with "- `" stays in Notes ──────────────────────────────────────────────────────

def test_update_context_keeps_code_bullets_in_notes(tmp_path):
    """Item 10 (memory.py `update_context`): "- `pytest -q` runs the tests" in ## Notes moved into Recent topics."""
    from app import memory

    memory.update_context(str(tmp_path), "first topic")
    path = next(tmp_path.rglob("*.md"))
    text = path.read_text(encoding="utf-8").replace(
        "## Notes\n", "## Notes\n- `pytest -q` runs the tests\n- keep it simple\n")
    path.write_text(text, encoding="utf-8")
    for i in range(25):
        memory.update_context(str(tmp_path), f"topic {i}")
    text = path.read_text(encoding="utf-8")
    topics, notes = text.split("## Recent topics", 1)[1].split("## Notes", 1)
    assert "- `pytest -q` runs the tests\n- keep it simple" in notes
    assert "pytest" not in topics and "topic 24" in topics and topics.count("\n- `") == 20


# ── #11: every model call has a wall-clock timeout (cancel.call), not only the stall limit ──────────────────────────

def test_offline_model_calls_go_through_cancel_call(tmp_path, monkeypatch):
    """Item 11 (improve.py, improve_chat.py, signals.py, threads.py, replay.py): llm.invoke with no timeout."""
    from types import SimpleNamespace

    from app.core import analyze as A
    from app.core import cancel
    from app.core import harness as H
    from app.core import improve, improve_chat, replay, signals, threads

    timeouts = []

    def spy(fn, *args, timeout, what="the model"):
        timeouts.append(timeout)
        return fn(*args)
    monkeypatch.setattr(cancel, "call", spy)

    class Fake:
        def invoke(self, messages):
            return AIMessage(content="[]")

        def bind_tools(self, tools):
            return self

    record = tmp_path / "r.jsonl"
    record.write_text("", encoding="utf-8")
    rep = A.Report()
    rep.pattern("loop").count = 3
    improve.propose(rep, H.Harness(), Fake(), set(), tries=1)
    improve_chat.propose_rule("evidence", H.Harness(), Fake(), "instructions", tries=1)
    monkeypatch.setattr(signals, "unlabelled_pairs", lambda rec: [{"turn": 1, "answer": "a", "next": "b"}])
    signals.model_labels(Fake(), record)
    monkeypatch.setattr(threads, "pending_turns", lambda rec, root=None: [{"t": 1.0, "user": "u", "answer": "a"}])
    threads.summarize(Fake(), record, "p", root=tmp_path / "threads")
    monkeypatch.setattr(replay, "first_call", lambda rec, turn: {"messages": [], "tools": [{"name": "x"}],
                                                                  "reply": {}})
    replay.replay_first(record, SimpleNamespace(calls=[]), Fake())
    assert len(timeouts) == 5 and all(isinstance(t, (int, float)) and t > 0 for t in timeouts), timeouts


# ── #12: only a connection or timeout error asks "Is Ollama running?" ───────────────────────────────────────────────

def test_engine_names_its_own_bugs_instead_of_blaming_ollama(tmp_path):
    """Item 12 (engine_lc.py): every graph exception said "The model call failed twice ... Is Ollama running?"."""
    from app.core import loop as L
    from app.core.replay import FaultModel
    from tests.test_d102 import _project

    class Buggy(FaultModel):
        def invoke(self, messages):
            self.calls += 1
            raise KeyError("missing_key")

    (tmp_path / "bug").mkdir()
    res = L.solve("span", _project(tmp_path / "bug"), Buggy([]), record_path=tmp_path / "r.jsonl", max_steps=4,
                  call_timeout=30)
    assert res.status == "error" and "KeyError" in res.summary and "missing_key" in res.summary
    assert "Ollama" not in res.summary
    (tmp_path / "down").mkdir()
    res = L.solve("span", _project(tmp_path / "down"), FaultModel([], {1: "error", 2: "error"}),
                  record_path=tmp_path / "r2.jsonl", max_steps=4, call_timeout=30)
    assert res.status == "error" and "Is Ollama running?" in res.summary


# ── #13: `/mcp call` with JSON that is not an object is a plain error ──────────────────────────────────────────────

def test_mcp_call_with_non_object_json_is_a_plain_error(tmp_path, monkeypatch):
    """Item 13 (app/mcp.py `handle_command`): `/mcp call srv tool [1]` crashed instead of saying what is wrong."""
    from types import SimpleNamespace

    from app import mcp

    called = []
    monkeypatch.setattr(mcp, "call_tool", lambda *a, **k: called.append(a) or SimpleNamespace(text="ran"))
    for arg in ("[1]", '"text"', "3"):
        out = mcp.handle_command(str(tmp_path), f"call srv tool {arg}")
        assert out.startswith("✗") and "JSON object" in out, out
    assert called == []
