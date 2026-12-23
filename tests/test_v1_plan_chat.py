"""The v1.0 review (2026-12-22), in the driven chat: /do approves one plan only (E-288), a plan works on its own
branch and a stopped one keeps its commits (E-287, E-292), plan mode builds nothing (E-293)."""
import shutil
import subprocess

import pytest

from app import main
from app.core import loop as L
from app.core import planner
from app.core import tools as T
from app.core import workbranch as WB
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_s22_specs import SPEC


def g(root, *a):
    return subprocess.run(["git", *a], cwd=root, check=True, capture_output=True, text=True, timeout=30).stdout.strip()


@pytest.fixture
def chat(harness, monkeypatch):  # noqa: F811
    _, ws = harness
    shutil.rmtree(ws / ".git")
    g(ws, "init", "-q", "-b", "main")
    g(ws, "config", "user.email", "t@t")
    g(ws, "config", "user.name", "t")
    (ws / "a.py").write_text("x = 1\n", newline="")
    (ws / ".gitignore").write_text(".codemitra/\n__pycache__/\n", newline="")
    g(ws, "add", "-A")
    g(ws, "commit", "-q", "-m", "first")
    st = {"asked": [], "builds": 0, "answers": {}, "problems": [], "stop": False, "ws": ws, "status": "passed"}

    def choose(console, q, options, default=None, **k):
        st["asked"].append((q, [o[0] for o in options]))
        return next((v for key, v in st["answers"].items() if key in q), default)

    def build(plan_text, w, llm, **kw):
        st["builds"] += 1
        st["git"], st["branch"] = kw["git"], WB.current(ws)
        T.read_file(w, "a.py")
        T.write_file(w, "a.py", (ws / "a.py").read_text() + "built = True\n")
        sha = L.commit_task(w, ["a.py"], "codemitra: T1") if kw["git"] else ""
        if st["stop"]:
            raise KeyboardInterrupt
        r = L.RunResult(st["status"], "ok").to_json()
        return {"tasks": {"T1": {**r, "status": st["status"]}, "T2": {**r, "status": st["status"]}},
                "final_tests": "2 passed", "final_tests_passed": True, "commits": {"T1": sha}, "check_passes": [],
                "needs_env": {}, "needs_help": []}

    monkeypatch.setattr(main.ui.menu, "choose", choose)
    monkeypatch.setattr(planner, "make_spec",
                        lambda *a, **k: (SPEC, st["problems"].pop(0) if st["problems"] else ""))
    monkeypatch.setattr(L, "run_plan", build)
    from app.core import specs
    monkeypatch.setattr(specs, "verify", lambda spec, w: [  # this fake build writes no tests (E-333: they count)
        {"id": c.id, "text": c.text, "check": c.check, "status": "passed", "summary": ""} for c in spec.criteria])
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)

    def talk(*lines):
        Inputs.script = [*lines, "exit"]
        main._chat()
        return st

    st["talk"] = talk
    return st


def _approvals(st):
    return [o for q, o in st["asked"] if q.startswith("Approve this spec?")]


def test_e288_do_approves_its_own_plan_only(chat):
    chat["problems"] = ["task T1 has no check"]
    chat["answers"] = {"Approve this spec?": "cancel"}
    chat["talk"]("/do add a report", "/plan add another report")
    assert len(_approvals(chat)) == 2 and chat["builds"] == 0


def test_do_still_builds_without_asking(chat):
    chat["talk"]("/do add a report")
    assert not _approvals(chat) and chat["builds"] == 1


def test_e292_a_plan_works_on_its_own_branch_and_keep_merges_it(chat):
    st = chat["talk"]("/do add a report")
    assert st["git"] is True and st["branch"].startswith("codemitra/change-")
    assert WB.current(st["ws"]) == "main" and "codemitra/" not in g(st["ws"], "branch")
    assert "codemitra: T1" in g(st["ws"], "log", "--format=%s")
    from app.core import handoff_note
    assert "the project's tests: 2 passed" in handoff_note.last(st["ws"]).checked   # E-296: the run's own result


def test_e286_dropping_a_plan_puts_your_unsaved_edits_back(chat):
    (chat["ws"] / "a.py").write_text("x = 1\nmine = 42\n", newline="")
    chat["answers"] = {"Keep the work": "d"}
    st = chat["talk"]("/do add a report")
    assert (st["ws"] / "a.py").read_text() == "x = 1\nmine = 42\n" and WB.current(st["ws"]) == "main"
    assert any("your own unsaved edits in a.py" in q for q, _ in st["asked"])


def test_e287_ctrl_c_in_a_plan_never_deletes_its_commits(chat):
    chat["stop"] = True
    st = chat["talk"]("/do add a report")
    kept = [b for b in g(st["ws"], "branch", "--format=%(refname:short)").splitlines() if b.startswith("codemitra/")]
    assert kept and "built = True" in g(st["ws"], "show", f"{kept[0]}:a.py")   # unfinished: left on its branch
    assert WB.current(st["ws"]) == "main"


def test_e293_plan_mode_offers_no_build(chat, monkeypatch):
    monkeypatch.setattr(main, "_session_mode_from_config", lambda *a, **k: "plan", raising=False)
    chat["answers"] = {"Approve this spec?": "cancel"}
    st = chat["talk"]("/mode plan", "/do add a report")
    assert st["builds"] == 0 and _approvals(st) and "go" not in _approvals(st)[0]
