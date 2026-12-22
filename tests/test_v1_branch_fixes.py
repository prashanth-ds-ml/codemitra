"""The v1.0 review (2026-12-22), E-286..E-293: work branches, plan approval, the way into the change phase."""
import subprocess

import pytest

from app.core import change as CH
from app.core import fix_workflow as FW
from app.core import loop as L
from app.core import router as R
from app.core import tools as T
from app.core import workbranch as WB

TB = 'Traceback (most recent call last):\n  File "a.py", line 1, in f\nKeyError: \'q\''


def g(root, *a):
    return subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, text=True, timeout=30).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    g(tmp_path, "init", "-q", "-b", "main")
    g(tmp_path, "config", "user.email", "t@t")
    g(tmp_path, "config", "user.name", "t")
    (tmp_path / "a.py").write_text("x = 1\n", newline="")
    (tmp_path / ".gitignore").write_text(".codemitra/\n", newline="")
    g(tmp_path, "add", "-A")
    g(tmp_path, "commit", "-q", "-m", "first")
    return tmp_path


def _write(ws, text):
    T.read_file(ws, "a.py")
    T.write_file(ws, "a.py", text)


def _fixes(report, ws, llm, **k):
    _write(ws, ws.path("a.py").read_text() + "fixed = True\n")
    return L.RunResult("passed", "ok", changed=["a.py"]), "", ""


def _fix(root, debug, pick="k"):
    ws, asked = T.Workspace(root=root, journal=[]), []
    out = FW.run(TB, ws, None, ask=lambda q, d, *o: asked.append(q) or (pick if "Keep the fix" in q else d),
                 say=lambda t: None, debug_fn=debug)
    return out, ws, asked


def test_e286_drop_puts_your_unsaved_edits_back(repo):
    (repo / "a.py").write_text("x = 1\nmine = 42\n", newline="")
    out, ws, asked = _fix(repo, _fixes, "d")
    assert (repo / "a.py").read_text() == "x = 1\nmine = 42\n"
    assert out.end.startswith("dropped") and WB.current(repo) == "main"
    assert not ws.journal                                    # nothing left for /undo to run over later edits
    assert any("your own unsaved edits in a.py" in q for q in asked)


def test_e286_leave_keeps_the_work_on_its_branch_and_your_edits_on_disk(repo):
    (repo / "a.py").write_text("x = 1\nmine = 42\n", newline="")
    ws = T.Workspace(root=repo, journal=[])
    wb = WB.start(repo, "change", "two tasks")
    _write(ws, "x = 1\nmine = 42\nnew = 1\n")
    WB.commit(repo, wb, ["a.py"], "task")
    assert "stays on" in WB.finish(repo, wb, "leave", journal=ws.journal)
    assert (repo / "a.py").read_text() == "x = 1\nmine = 42\n" and WB.current(repo) == "main"
    assert "new = 1" in g(repo, "show", f"{wb.name}:a.py")


def test_e287_ctrl_c_in_a_fix_brings_you_back_to_your_branch(repo):
    def stopped(report, ws, llm, **k):
        _write(ws, "x = 2\n")
        raise KeyboardInterrupt

    out, ws, _ = _fix(repo, stopped)
    assert out.handled and WB.current(repo) == "main" and "codemitra/" not in g(repo, "branch")
    assert ws.journal and (repo / "a.py").read_text() == "x = 2\n"   # /undo has what it needs
    _, _, asked = _fix(repo, _fixes)
    assert any("Keep the fix on main?" in q for q in asked)          # the next fix is offered as usual


def test_e287_a_crash_or_no_commit_never_leaves_you_on_the_fix_branch(repo):
    def crash(*a, **k):
        raise RuntimeError("model gone")

    with pytest.raises(RuntimeError):
        _fix(repo, crash)
    assert WB.current(repo) == "main"
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n", newline="")
    hook.chmod(0o755)
    out, _, _ = _fix(repo, _fixes)
    assert WB.current(repo) == "main" and "not committed" in out.end
    assert "fixed" in (repo / "a.py").read_text()


def test_e289_the_first_commit_holds_no_secrets_or_environment(tmp_path):
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "lib.py").write_text("x")
    (tmp_path / ".env").write_text("A=dummy")
    (tmp_path / ".env.example").write_text("A=")
    (tmp_path / "a.py").write_text("x = 1")
    (tmp_path / ".gitignore").write_text("*.log\n", newline="")
    assert WB.init(tmp_path)
    assert g(tmp_path, "ls-files").split() == [".env.example", ".gitignore", "a.py"]
    assert (tmp_path / ".gitignore").read_text().endswith("*.log\n")


def test_e291_a_dotfile_named_in_the_task_is_inside_it():
    files = CH.task_files("- Files: `.gitignore`, `.github/workflows/ci.yml`, `./app/a.py`")
    assert files == [".gitignore", ".github/workflows/ci.yml", "app/a.py"]
    assert CH.outside([".gitignore", "app/a.py"], files) == []


@pytest.mark.parametrize("choice", ["keep", "squash"])
def test_e294_your_staged_files_stay_staged_and_out_of_the_commit(repo, choice):
    (repo / "mine.py").write_text("mine = 1\n", newline="")
    g(repo, "add", "mine.py")
    wb = WB.start(repo, "fix", "b")
    for i in (2, 3):
        (repo / "a.py").write_text(f"x = {i}\n", newline="")
        WB.commit(repo, wb, ["a.py"], f"task {i}")
    WB.finish(repo, wb, choice)
    assert WB.current(repo) == "main" and "codemitra/" not in g(repo, "branch")
    assert g(repo, "show", "--name-only", "--format=", "HEAD").split() == ["a.py"]
    assert g(repo, "diff", "--cached", "--name-only") == "mine.py"
    assert len(g(repo, "log", "--oneline").splitlines()) == (3 if choice == "keep" else 2)


def test_e294_a_branch_that_moved_on_is_never_overwritten(repo):
    wb = WB.start(repo, "fix", "b")
    (repo / "a.py").write_text("x = 2\n", newline="")
    WB.commit(repo, wb, ["a.py"], "work")
    other = g(repo, "commit-tree", "main^{tree}", "-p", "main", "-m", "yours")
    g(repo, "update-ref", "refs/heads/main", other)
    for choice in ("keep", "squash"):
        assert "moved on" in WB.finish(repo, wb, choice)
    assert g(repo, "rev-parse", "main") == other and WB.current(repo) == wb.name


def test_e292_a_plan_started_from_the_chat_commits_on_the_chats_work_branch(repo):
    wb = WB.start(repo, "change", "add y")
    ws = T.Workspace(root=repo, journal=[])
    assert L.start_branch(ws) == (wb.name, "")
    (repo / "a.py").write_text("y = 1\n", newline="")
    assert L.commit_task(ws, ["a.py"], "codemitra: T1") and WB.count(repo, wb) == 1


def test_a_plan_you_cancelled_does_not_count_against_change(tmp_path):
    R.edit_arm(tmp_path)
    R.log_outcome(tmp_path, "plan_cancelled")
    assert R._rows(tmp_path)[-1]["outcome"] == ""


# ── the way into the change phase (E-290) ─────────────────────────────────────

@pytest.mark.parametrize("arm, planned", [("change", True), ("direct", False)])
def test_e290_a_look_that_turns_into_a_change_goes_through_the_trial(tmp_path, monkeypatch, arm, planned):
    from langchain_core.messages import AIMessage

    from tests.test_chat_core import Model, tc
    from tests.test_phased import _msgs
    from tests.test_s21_planner_from_chat import _session
    monkeypatch.setattr(R, "edit_arm", lambda *a, **k: arm)
    (tmp_path / "a.py").write_text("x = 1\n")
    m = Model(AIMessage(content="", tool_calls=[tc("look_at_code", 1, what="a.py")]),
              AIMessage(content="", tool_calls=[tc("make_change", 2, what="set x")]),
              *[AIMessage(content="done") for _ in range(6)])
    s = _session(tmp_path, m)
    res = s.phased(_msgs("where is x set in a.py?"))
    assert bool(res.plan_goal) is planned
    assert s._trial_arm == ("change" if planned else "")      # the direct arm's outcome is logged at the turn's end
