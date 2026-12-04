"""I-39 personal layer (bench/personal.py): bugs planted in a project whose tests pass, tests hidden, graded by the
whole suite."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage

_spec = importlib.util.spec_from_file_location("personal", Path(__file__).resolve().parents[1] / "bench" / "personal.py")
B = importlib.util.module_from_spec(_spec)
sys.modules["personal"] = B
_spec.loader.exec_module(B)

CODE = ("def clamp(x, low, high):\n    if x < low:\n        return low\n    if x > high:\n        return high\n"
        "    return x\n\n\ndef total(items):\n    return sum(items) + 0\n")
TESTS = ("from calc import clamp, total\n\n\ndef test_clamp_low():\n    assert clamp(-1, 0, 10) == 0\n\n\n"
         "def test_clamp_edge():\n    assert clamp(0, 0, 10) == 0\n\n\ndef test_clamp_high():\n    assert clamp(11, 0, 10) == 10\n\n\n"
         "def test_total():\n    assert total([1, 2]) == 3\n")


@pytest.fixture
def project(tmp_path):
    p = tmp_path / "proj"
    (p / "tests").mkdir(parents=True)
    (p / "calc.py").write_text(CODE, encoding="utf-8")
    (p / "tests" / "test_calc.py").write_text(TESTS, encoding="utf-8")
    return p


def test_sites_are_one_token_changes_inside_functions(project):
    sites = B.mutation_sites(project / "calc.py", "calc.py")
    kinds = {(s["kind"], s["old"], s["new"]) for s in sites}
    assert ("comparison", "<", "<=") in kinds and ("comparison", ">", ">=") in kinds
    assert ("arithmetic", "+", "-") in kinds and ("off_by_one", "0", "1") in kinds


def test_make_keeps_only_bugs_the_tests_catch_and_hides_their_tests(project, tmp_path):
    tasks = B.make(str(project), seed=3, n=10, out=tmp_path / "out", work=tmp_path / "w")
    assert tasks and all(1 <= len(t["failing"]) <= B.MAX_FAILING for t in tasks)
    assert all(t["hidden_files"] == ["tests/test_calc.py"] for t in tasks)
    assert all(t["split"] in ("learn", "held_out") for t in tasks)
    again = B.make(str(project), seed=3, n=10, out=tmp_path / "out2", work=tmp_path / "w2")
    assert [t["id"] for t in again] == [t["id"] for t in tasks], "a seed gives the same round"
    assert json.loads((tmp_path / "out" / "tasks.json").read_text(encoding="utf-8"))[0]["prompt"].startswith(
        "Something that used to work is now broken")
    assert "def test_" not in tasks[0]["prompt"], "the report shows the symptom, never the test"


def test_a_same_size_bug_planted_in_the_same_second_is_still_seen(project):
    """E-184: `0` -> `1` keeps the size; with the old mtime Python's bytecode cache ran the code without the bug."""
    import os
    ok, _, _ = B.run_tests(project)
    assert ok
    f = project / "calc.py"
    st = f.stat()
    f.write_text(CODE.replace("sum(items) + 0", "sum(items) + 1"), encoding="utf-8")
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))  # the same second as the run before, as on a fast machine
    assert f.stat().st_size == st.st_size
    ok, failed, _ = B.run_tests(project)
    assert not ok and failed == ["tests/test_calc.py::test_total"]


def test_a_task_is_graded_by_the_whole_suite_and_a_wrong_done_is_false_done(project, tmp_path, monkeypatch):
    from tests.test_engine_langgraph import Chat, tc
    tasks = B.make(str(project), seed=3, n=10, out=tmp_path / "out", work=tmp_path / "w")
    task = tasks[0]  # a bug the tests catch (a flipped `<` in clamp is not caught here, so make drops it)
    own = "import calc\n\n\ndef test_imports():\n    assert calc\n"
    # it writes a test that passes with the bug still in: says done, the hidden tests fail -> false done
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("write_file", 0, path="tests/test_mine.py", content=own),
                                                       tc("run_tests", 1)])], seen=[])
    row = B.solve_task(task, tmp_path / "t1", llm=m)
    assert row["claimed"] and not row["passed"] and row["false_done"]
    assert not (tmp_path / "t1" / "tests" / "test_calc.py").read_text(encoding="utf-8") == "", "graded with them back"
    fix = AIMessage(content="", tool_calls=[tc("write_file", 0, path="calc.py", content=CODE), tc("run_tests", 1)])
    m2 = Chat(script=[AIMessage(content="", tool_calls=[tc("write_file", 3, path="tests/test_mine.py", content=own),
                                                        tc("read_file", 2, path="calc.py")]), fix], seen=[])
    row2 = B.solve_task(task, tmp_path / "t2", llm=m2)
    assert row2["passed"] and not row2["false_done"]
    s = B.summarize([row, row2])
    assert s["tasks"] == 2 and s["claims"] == 2 and s["false_done"] == 1


def test_the_project_snapshots_have_their_packages():
    assert "typer" in B.packages_of("trip") and "pygame" in B.packages_of("neon")


def test_a_projects_packages_go_into_its_own_venv_never_this_python(tmp_path, monkeypatch):
    """E-181: the install command was built before the .venv existed and named this Python."""
    src = tmp_path / "src"
    src.mkdir()
    (src / "m.py").write_text("x = 1\n", encoding="utf-8")
    calls = []

    def fake_run(cmd, cwd=None, **kw):
        calls.append(cmd)
        if cmd[:2] == ["uv", "venv"]:
            exe = Path(cwd) / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
            exe.parent.mkdir(parents=True)
            exe.write_text("", encoding="utf-8")
        return type("P", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    monkeypatch.setattr(B, "packages_of", lambda p: ["typer"])
    monkeypatch.setattr(B, "project_source", lambda p: src)
    monkeypatch.setattr(B.subprocess, "run", fake_run)
    B.copy_project("x", tmp_path / "ws")
    install = next(c for c in calls if c[:3] == ["uv", "pip", "install"])
    target = install[install.index("--python") + 1]
    assert ".venv" in target and target != sys.executable
    with pytest.raises(RuntimeError, match="refusing to install"):
        B.venv_python(tmp_path / "nowhere")


def test_a_run_stops_when_its_remote_does_not_answer_never_falls_back_to_this_machine(tmp_path, monkeypatch, capsys):
    """E-185: a dead Kaggle address would have sent the task to this laptop's Ollama, unmarked in the numbers."""
    from types import SimpleNamespace
    from app import config, remote
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    (tasks / "tasks.json").write_text(json.dumps([{"id": "t1", "split": "learn"}]), encoding="utf-8")
    monkeypatch.setattr(config, "load", lambda: {"remote": True})
    monkeypatch.setattr(remote, "active", lambda: {"url": "http://kaggle.invalid"})
    monkeypatch.setattr(remote, "probe", lambda url, timeout=20: ([], "connection refused"))
    ran = []
    monkeypatch.setattr(B.subprocess, "run", lambda *a, **k: ran.append(a))
    monkeypatch.setattr(B, "RESULTS", tmp_path / "results")
    code = B.cmd_run(SimpleNamespace(home=str(tmp_path / "home"), tasks=str(tasks), only="", resume="",
                                     work=str(tmp_path / "w"), wall=60, tests="hidden", engine="loop"))
    assert code == 3 and not ran
    assert "stopped before t1: the remote does not answer" in capsys.readouterr().out


# ── D-096: visible tests and the fixed flow ───────────────────────────────────────────────────────────────────

def test_visible_mode_keeps_the_failing_tests_names_them_and_restores_them_for_grading(project, tmp_path):
    task = B.make(str(project), seed=3, n=10, out=tmp_path / "out", work=tmp_path / "w")[0]
    ws = tmp_path / "v"
    hidden = B.prepare_task(task, ws, keep_tests=True)
    assert (ws / "tests" / "test_calc.py").is_file() and hidden
    prompt = B.visible_prompt(task)
    assert task["failing"][0] in prompt and "do not change it" in prompt and "write a test of your own" not in prompt
    (ws / "tests" / "test_calc.py").write_text("def test_nothing():\n    pass\n", encoding="utf-8")
    ok, _ = B.grade(ws, hidden)  # an edited test does not count: the original goes back first
    assert not ok and (ws / "tests" / "test_calc.py").read_text(encoding="utf-8") == TESTS


def test_the_flow_engine_with_visible_tests_fixes_the_planted_bug(project, tmp_path):
    from tests.test_stream_guard import Streaming
    task = B.make(str(project), seed=3, n=10, out=tmp_path / "out", work=tmp_path / "w")[0]
    m = Streaming(script=[AIMessage(content=f"```python\n{CODE}```")], seen=[])  # one short file: shown whole
    row = B.solve_task(task, tmp_path / "t", llm=m, tests="visible", engine="flow")
    assert row["passed"] and row["claimed"] and not row["false_done"], row
    assert row["engine"] == "flow" and row["tests"] == "visible" and row["steps"] == 1
    assert "FAILED tests/test_calc.py::" in m.seen[0]["last"]


def test_run_passes_the_tests_mode_and_engine_to_the_child(project, tmp_path, monkeypatch):
    tasks_dir = tmp_path / "out"
    B.make(str(project), seed=3, n=1, out=tasks_dir, work=tmp_path / "w")
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        raise B.subprocess.TimeoutExpired(cmd, 1)
    monkeypatch.setattr(B.subprocess, "run", fake_run)
    monkeypatch.setattr(B, "remote_ok", lambda home: "")
    monkeypatch.setattr(B, "RESULTS", tmp_path / "res")
    assert B.main(["run", "--tasks", str(tasks_dir), "--home", str(tmp_path / "home"), "--work", str(tmp_path / "wk"),
                   "--tests", "visible", "--engine", "flow"]) == 0
    assert seen["cmd"][-2:] == ["visible", "flow"]
    assert list((tmp_path / "res").glob("*-flow-visible.jsonl"))
