"""D-094 step 2 (E-202): a solve run that is not moving forward gets one step-back warning, then stops as "stuck"
with a report of where it stands, instead of burning the wall cap."""
import json

from langchain_core.messages import AIMessage

from app.core import engine_lc as E
from app.core import loop as L
from tests.test_stream_guard import Streaming, _ws, tc


def _rows(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]


def test_counts_read_pytest_summaries():
    assert E.test_counts("FAILED (tests/t.py -x --tb=long): 1 failed, 13 passed in 0.28s") == (13, 1)
    assert E.test_counts("5 passed in 0.09s") == (5, 0)
    assert E.test_counts("2 failed, 1 error in 0.3s") == (0, 3)
    assert E.test_counts("no tests ran") == (None, None)


def test_a_repeating_cycle_is_warned_then_stopped_as_stuck(tmp_path):
    ws = _ws(tmp_path)
    loop = [AIMessage(content="", tool_calls=[tc("read_file", 2 * i, path="a.py")]) if j == 0 else
            AIMessage(content="", tool_calls=[tc("run_tests", 2 * i + 1)])
            for i in range(10) for j in (0, 1)]
    m = Streaming(script=loop, seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("make f return 2", ws, m, record_path=rec)
    assert res.status == "stuck"
    assert res.summary.startswith("Stuck: ")
    assert "Tests now: " in res.summary and "first failure:" in res.summary
    assert "run_tests x" in res.summary and "read_file x" in res.summary
    checks = [r for r in _rows(rec) if r["kind"] == "stuck_check"]
    assert [c["strike"] for c in checks][:1] == [1]
    assert any("Step back" in s["last"] for s in m.seen)  # the first strike is a warning, not a stop
    assert res.steps < 20                                  # well before the step limit


def test_a_warning_followed_by_progress_does_not_stop_the_run(tmp_path):
    ws = _ws(tmp_path)
    stuck = [AIMessage(content="", tool_calls=[tc("read_file", 2 * i, path="a.py")]) if j == 0 else
             AIMessage(content="", tool_calls=[tc("run_tests", 2 * i + 1)])
             for i in range(3) for j in (0, 1)]
    fix = [AIMessage(content="", tool_calls=[tc("edit_file", 20, path="a.py", old="return 1", new="return 2")]),
           AIMessage(content="fixed", tool_calls=[tc("run_tests", 21)])]
    m = Streaming(script=stuck + fix, seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("make f return 2", ws, m, record_path=rec)
    assert res.status == "passed"
    assert len([r for r in _rows(rec) if r["kind"] == "stuck_check"]) == 1


def test_no_progress_for_many_calls_is_a_strike(tmp_path):
    ws = _ws(tmp_path)
    # different reads every time (no cycle), the tests never get better
    calls = [AIMessage(content="", tool_calls=[tc("run_tests", 0)])]
    calls += [AIMessage(content="", tool_calls=[tc("search", i, pattern=f"x{i}")]) for i in range(1, 30)]
    m = Streaming(script=calls, seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("make f return 2", ws, m, record_path=rec)
    checks = [r for r in _rows(rec) if r["kind"] == "stuck_check"]
    assert checks and "without the tests getting better" in checks[0]["reason"]
    assert res.status == "stuck" and len(checks) == 2


def test_the_step_budget_for_solve_is_20():
    from app.core import harness as H
    assert H.DEFAULT_LIMITS["solve_max_steps"] == 20
