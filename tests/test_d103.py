"""D-103: defaults set from published evidence instead of the loop-vs-flow run.
- `solve` on a fix task with a failing test starts with the fix flow; --loop and --flow still choose;
- the last 5 tool outputs, the repeat-read note and the failure capsule are always on;
- the diff review and the request re-read stay behind CODEMITRA_LOOP_EXTRAS."""
import pytest
from langchain_core.messages import AIMessage

from app.core import cli
from app.core import engine_lc as E
from app.core import solve_flow as SF
from app.core.loop import RunResult
from tests.test_engine_langgraph import Chat, _rows, _ws, tc


def _outputs(m):
    asks = [s["messages"] for s in m.seen if "messages" in s]
    last = max(reversed(asks), key=lambda msgs: sum(1 for x in msgs if x.type == "tool"))
    return [str(x.content) for x in last if x.type == "tool"]


# ── the fix flow first ────────────────────────────────────────────────────────────────────────────────────────

def test_fix_fits_only_a_fix_task_with_a_failing_test(tmp_path):
    ws = _ws(tmp_path)                                         # f returns 1, the test wants 2: fails
    assert SF.fix_fits("fix the failing test", ws) is not None
    assert SF.fix_fits("add a --csv option", ws) is None       # not a fix task: the tests do not even run


def test_fix_fits_is_none_when_the_tests_pass(tmp_path):
    ws = _ws(tmp_path, code="def f():\n    return 2\n")
    assert SF.fix_fits("fix the bug", ws) is None


@pytest.fixture
def solve_seen(monkeypatch):
    seen = []
    monkeypatch.setattr(cli, "get_local_llm", lambda model, **kw: object())
    monkeypatch.setattr(cli.config, "load", lambda: {"num_ctx": 32768})
    monkeypatch.setattr(cli, "solve", lambda *a, **k: seen.append("loop") or RunResult(status="passed", summary=""))
    from app.core import fix_flow
    monkeypatch.setattr(fix_flow, "fix", lambda *a, **k: seen.append("fix") or RunResult(status="passed", summary=""))
    monkeypatch.setattr(SF, "solve", lambda *a, **k: seen.append("flow") or RunResult(status="passed", summary=""))
    return seen


@pytest.mark.parametrize("task,kw,want", [
    ("fix the failing test", {}, "fix"),                      # the default for a fix task with a failing test
    ("fix the failing test", {"loop": True}, "loop"),         # --loop skips the fix flow
    ("fix the failing test", {"flow": True}, "flow"),         # --flow as before
    ("add a --csv option", {}, "loop"),                       # not a fix task: the tool loop
])
def test_solve_picks_the_fix_flow_for_a_fix_task_by_default(tmp_path, solve_seen, task, kw, want):
    _ws(tmp_path)
    assert cli.cmd_solve(task, workspace=str(tmp_path), model="m", as_json=True,
                         test="python -m pytest -q tests", **kw) == 0
    assert solve_seen == [want]


# ── always on now ─────────────────────────────────────────────────────────────────────────────────────────────

def test_the_repeat_read_note_and_the_capsule_are_on_without_the_switch(tmp_path, monkeypatch):
    monkeypatch.delenv("CODEMITRA_LOOP_EXTRAS", raising=False)
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("run_tests", 0)]),
                     AIMessage(content="", tool_calls=[tc("read_file", 1, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("read_file", 2, path="a.py")])], seen=[])
    rec = tmp_path / "r.jsonl"
    E.solve("make f return 2", ws, m, record_path=rec, max_steps=4)
    outs = _outputs(m)
    assert outs[0].startswith("Failing, in short:")
    assert "has not changed since you read it" in outs[2]
    assert [r["path"] for r in _rows(rec) if r["kind"] == "reread_note"] == ["a.py"]


def test_only_the_last_five_outputs_stay_without_the_switch(tmp_path, monkeypatch):
    monkeypatch.delenv("CODEMITRA_LOOP_EXTRAS", raising=False)
    ws = _ws(tmp_path)
    calls = [AIMessage(content="", tool_calls=[tc("search", i, pattern=f"word{i}")]) for i in range(6)]
    m = Chat(script=calls, seen=[])
    E.solve("make f return 2", ws, m, record_path=tmp_path / "r.jsonl", max_steps=7)
    assert _outputs(m)[0] == E.PLACEHOLDER


def test_the_diff_review_stays_off_without_the_switch(tmp_path, monkeypatch):
    monkeypatch.delenv("CODEMITRA_LOOP_EXTRAS", raising=False)
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("read_file", 5, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("edit_file", 0, path="a.py", old="return 1",
                                                         new="return 2"), tc("run_tests", 1)]),
                     AIMessage(content="", tool_calls=[tc("finish", 2, summary="f returns 2")])], seen=[])
    rec = tmp_path / "r.jsonl"
    res = E.solve("make f return 2", ws, m, record_path=rec)
    assert res.status == "passed"
    assert not [r for r in _rows(rec) if r["kind"] == "gate" and r.get("check") == "review_diff"]
