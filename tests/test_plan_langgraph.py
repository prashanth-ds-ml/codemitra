"""D-086 #4 + #6: the plan runner as a LangGraph graph with SQLite checkpoints (app/core/plan_lc.py)."""
import pytest
from langchain_core.messages import AIMessage

from app.core import loop as L
from app.core import plan_lc as P
from app.core import tools as T
from tests.test_engine_langgraph import Chat, tc

PLAN = """# Plan
Shared notes.

## Tasks
### T1: one
Make one() return 1.
Done when: `python -m pytest -q tests/test_one.py`

### T2: two
Make two() return 2.
Needs: T1
Done when: `python -m pytest -q tests/test_two.py`
"""


@pytest.fixture(autouse=True)
def engine(monkeypatch):
    monkeypatch.setenv("CODEMITRA_ENGINE", "langgraph")


def _project(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_one.py").write_text("from m import one\n\n\ndef test_one():\n    assert one() == 1\n",
                                                    encoding="utf-8")
    (tmp_path / "tests" / "test_two.py").write_text("from m import two\n\n\ndef test_two():\n    assert two() == 2\n",
                                                    encoding="utf-8")
    return T.Workspace(tmp_path, test_command="python -m pytest -q")


ONE = AIMessage(content="", tool_calls=[tc("write_file", 1, path="m.py", content="def one():\n    return 1\n"),
                                        tc("run_tests", 2)])
TWO = [AIMessage(content="", tool_calls=[tc("read_file", 3, path="m.py")]),
       AIMessage(content="", tool_calls=[tc("append_file", 4, path="m.py", content="\n\ndef two():\n    return 2\n"),
                                         tc("run_tests", 5)])]


def test_a_plan_runs_its_tasks_in_order_and_checkpoints(tmp_path):
    ws = _project(tmp_path)
    m = Chat(script=[ONE, *TWO], seen=[])
    out = L.run_plan(PLAN, ws, m, full_test_command="python -m pytest -q", git=False, record_dir=tmp_path / "runs")
    assert out["passed_tasks"] == 2 and out["final_tests_passed"] and out["engine"] == "langgraph"
    assert P.checkpoint_path(ws).is_file()
    assert (tmp_path / "runs" / "report.json").is_file()


def test_a_stopped_plan_resumes_at_its_next_task_without_redoing_the_done_ones(tmp_path):
    ws = _project(tmp_path)

    class Stop(Chat):  # ctrl+c while T2 works
        def _generate(self, messages, stop=None, run_manager=None, **kw):
            if self.script and isinstance(self.script[0], KeyboardInterrupt):
                raise self.script.pop(0)
            return super()._generate(messages, stop, run_manager, **kw)

    first = Stop(script=[ONE, KeyboardInterrupt()], seen=[])
    with pytest.raises(KeyboardInterrupt):
        L.run_plan(PLAN, ws, first, full_test_command="python -m pytest -q", git=False)
    events = []
    again = Chat(script=list(TWO), seen=[])
    out = L.run_plan(PLAN, ws, again, full_test_command="python -m pytest -q", git=False, resume=True,
                     on_event=events.append)
    assert out["passed_tasks"] == 2 and out["resumed"]
    assert sum(1 for s in again.seen if "messages" in s) == 2, "T1 is not built again"
    assert any("resuming the plan: 1 task(s) already done (T1), next T2" in e.data.get("text", "")
               for e in events if e.kind == "note")


def test_without_resume_a_plan_starts_over(tmp_path):
    ws = _project(tmp_path)
    L.run_plan(PLAN, ws, Chat(script=[ONE, *TWO], seen=[]), full_test_command="python -m pytest -q", git=False)
    (tmp_path / "m.py").unlink()
    m = Chat(script=[ONE, *TWO], seen=[])
    out = L.run_plan(PLAN, ws, m, full_test_command="python -m pytest -q", git=False)
    assert out["passed_tasks"] == 2 and not out["resumed"]
    assert sum(1 for s in m.seen if "messages" in s) == 3


def test_resume_with_nothing_to_resume_says_so_and_runs_the_plan(tmp_path):
    ws = _project(tmp_path)
    events = []
    out = L.run_plan(PLAN, ws, Chat(script=[ONE, *TWO], seen=[]), full_test_command="python -m pytest -q",
                     git=False, resume=True, on_event=events.append)
    assert out["passed_tasks"] == 2
    assert any("nothing to resume" in e.data.get("text", "") for e in events if e.kind == "note")


def test_low_ram_on_this_machine_pauses_at_the_checkpoint_and_resume_goes_on(tmp_path, monkeypatch):
    """PLAN 16 RAM guard: a laptop run below MIN_RUN_RAM_GB stops before the next task, nothing half-done."""
    from app.core import runinfo
    monkeypatch.setattr(P, "MIN_RUN_RAM_GB", 3.0)
    ws = _project(tmp_path)
    low = {"on": True}  # T1 runs with 8 GB free; once T1 has written m.py, only 1.5 GB is left
    monkeypatch.setattr(runinfo, "ram_free_gb",
                        lambda: 1.5 if low["on"] and (tmp_path / "m.py").is_file() else 8.0)
    events = []
    out = L.run_plan(PLAN, ws, Chat(script=[ONE], seen=[]), full_test_command="python -m pytest -q", git=False,
                     on_event=events.append)
    assert "paused before T2" in out["paused"] and out["passed_tasks"] == 1
    assert any("--resume" in e.data.get("text", "") for e in events if e.kind == "note")
    low["on"] = False  # memory freed
    again = Chat(script=list(TWO), seen=[])
    out = L.run_plan(PLAN, ws, again, full_test_command="python -m pytest -q", git=False, resume=True)
    assert out["passed_tasks"] == 2 and "paused" not in out
