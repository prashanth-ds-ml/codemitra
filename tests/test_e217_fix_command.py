"""E-217: `/fix <cmd>` took the free loop even when the command was a failing pytest run that the fix flow (D-096)
handles; the same failing test, pasted as an error, took the fix flow. Now both take the same path."""
from app import main
from app.core import tools as T
from tests.test_d100_debug_flow import GOOD, REPRO, _project, block
from tests.test_stream_guard import Streaming


def _no_loop(monkeypatch):
    def fail(*a, **k):
        raise AssertionError("the loop ran")
    monkeypatch.setattr("app.core.loop.solve", fail)


def test_a_failing_pytest_command_goes_through_the_fix_flow(tmp_path, monkeypatch):
    _project(tmp_path)
    (tmp_path / "tests" / "test_pi.py").write_text(REPRO.replace("test_two_pi", "test_pi_known"), encoding="utf-8")
    _no_loop(monkeypatch)
    m = Streaming(script=[block(GOOD)], seen=[])
    reply = main._cmd_fix("python -m pytest -q", str(tmp_path), m)
    assert reply.startswith("`python -m pytest -q`: fixed (fix flow).") and len(m.seen) == 1
    assert T.run_tests(T.Workspace(root=tmp_path, test_command="python -m pytest -q")).passed
    from app import memory
    assert memory.load_last_change_set(str(tmp_path))["entries"]          # /undo takes it back


def test_a_passing_command_is_not_worked_on(tmp_path, monkeypatch):
    _project(tmp_path)
    _no_loop(monkeypatch)
    m = Streaming(script=[], seen=[])
    reply = main._cmd_fix("python -m pytest -q", str(tmp_path), m)
    assert "already passes" in reply and m.seen == []


def test_a_failure_that_is_not_a_test_still_takes_the_loop(tmp_path, monkeypatch):
    (tmp_path / "app.py").write_text("raise SystemExit(2)\n", encoding="utf-8")
    seen = {}

    def fake_solve(task, ws, llm, **kw):
        from app.core.loop import RunResult
        seen["cmd"] = ws.test_command
        return RunResult(status="passed", summary="ok")

    monkeypatch.setattr("app.core.loop.solve", fake_solve)
    reply = main._cmd_fix("python app.py", str(tmp_path), object())
    assert seen["cmd"] == "python app.py" and "(loop)" in reply
