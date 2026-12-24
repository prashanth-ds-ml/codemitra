"""D-121 (live 2026-12-24, E-349..E-353, E-359..E-363): one delete step, asked, whole, checked and undoable."""
import os
import stat
import subprocess
from types import SimpleNamespace

import pytest

from app import memory
from app.agents import filesystem
from app.core import chat as C
from app.core import deletes as D
from app.core import evidence as EV
from app.core import loop as L
from app.core import tools as T
from app.core import turnfacts as TF


@pytest.fixture
def proj(tmp_path):
    """mitra-try as it was: calculator/ with its own Git history (read-only files), used by calculator_app/."""
    calc = tmp_path / "calculator"
    (calc / "tests").mkdir(parents=True)
    (calc / "__init__.py").write_text("class Calculator: pass\n", encoding="utf-8")
    (calc / "tests" / "test_engine.py").write_text("def test_a(): pass\n", encoding="utf-8")
    objs = calc / ".git" / "objects"
    objs.mkdir(parents=True)
    (objs / "aa").write_bytes(b"\x00\x01")
    os.chmod(objs / "aa", stat.S_IREAD)
    app = tmp_path / "calculator_app" / "html"
    app.mkdir(parents=True)
    (app / "backend.py").write_text("def m():\n    from calculator import Calculator\n", encoding="utf-8")
    (app / "own.py").write_text("from calculator_app.html import backend\n", encoding="utf-8")
    yield tmp_path
    for p in tmp_path.rglob("aa"):
        os.chmod(p, stat.S_IWRITE)


def _ws(root, answer="yes"):
    asked = []

    def ask(a):
        asked.append(a)
        return answer
    return T.Workspace(root, read_only=(), journal=[], before_delete=ask), asked


def _files(root):
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if ".codemitra" not in p.parts)


@pytest.mark.parametrize("undo", ["rollback", "slash_undo"])
def test_a_folder_goes_whole_and_comes_back_whole(proj, undo):
    before = _files(proj)
    ws, asked = _ws(proj)
    out, _ = L.run_tool(ws, "delete_file", {"path": "calculator"})
    assert out.startswith("Deleted calculator/ (3 files, with its own Git history). Checked")
    assert not (proj / "calculator").exists()  # E-350: read-only Git files did not leave half of it
    if undo == "rollback":
        assert T.rollback(ws.journal) == 1
    else:
        memory.record_last_change_set(str(proj), {"entries": ws.journal})
        assert filesystem.undo_last_change_set(str(proj)) == "Brought back `calculator`, as it was."
    assert _files(proj) == before


def test_the_question_says_what_goes_what_uses_it_and_what_looks_like_it(proj):
    ws, asked = _ws(proj, "no")
    out, _ = L.run_tool(ws, "delete_file", {"path": "calculator/"})
    assert out.startswith("✗ Nothing was deleted: the user said no.") and (proj / "calculator" / "__init__.py").exists()
    a = asked[0]
    assert (a.what, a.files, a.history) == ("calculator/", 3, True)
    assert a.used_by == ["calculator_app/html/backend.py:2"]  # E-362; its own package name is no use of it
    assert a.similar == ["calculator_app/"]  # E-351
    assert any("still used by" in x for x in a.detail())


def test_nothing_is_deleted_with_nobody_to_ask(proj):
    ws = T.Workspace(proj, journal=[])
    out, _ = L.run_tool(ws, "delete_file", {"path": "calculator"})
    assert "nobody is here to ask" in out and (proj / "calculator").exists()


@pytest.mark.parametrize("path", [".", "", "..", "calculator/.git", ".codemitra", "nope.txt"])
def test_what_is_never_deleted(proj, path):
    (proj / ".codemitra").mkdir()
    ws, asked = _ws(proj)
    before = _files(proj)
    out, _ = L.run_tool(ws, "delete_file", {"path": path})
    assert out.startswith("✗") and not asked and _files(proj) == before


@pytest.mark.skipif(os.name != "nt", reason="an open file blocks a move only on Windows")
def test_an_open_file_means_nothing_goes(proj):
    ws, _ = _ws(proj)
    with open(proj / "calculator" / "__init__.py", encoding="utf-8"):
        out, _run = L.run_tool(ws, "delete_file", {"path": "calculator"})
    assert "Nothing was deleted" in out and len(_files(proj / "calculator")) >= 3 and not ws.journal


def test_undo_does_not_run_over_a_new_file(proj):
    ws, _ = _ws(proj)
    L.run_tool(ws, "delete_file", {"path": "calculator/__init__.py"})
    (proj / "calculator" / "__init__.py").write_text("new\n", encoding="utf-8")
    memory.record_last_change_set(str(proj), {"entries": ws.journal})
    assert "exists again" in filesystem.undo_last_change_set(str(proj))
    assert (proj / "calculator" / "__init__.py").read_text(encoding="utf-8") == "new\n"


@pytest.mark.parametrize("code,found", [
    ('import shutil\nshutil.rmtree("calculator")\n', True),
    ("from shutil import rmtree as gone\ngone('x')\n", True),
    ("import os\nos.remove('x')\n", True),
    ("import os\nos.system('rm -rf calculator/')\n", True),
    ("import subprocess\nsubprocess.run(['cmd', '/c', 'rmdir', '/s', 'x'])\n", True),
    ("from pathlib import Path\nPath('x').unlink()\n", True),
    ("items = [1]\nitems.remove(1)\nprint('rm -rf is only text')\n", False),
])
def test_scripts_that_delete_are_seen(code, found):
    assert bool(D.in_script(code)) is found


def test_a_build_s_own_delete_script_does_not_run_unasked(proj):
    """E-349: it wrote delete_calculator_folder.py and ran it with no question."""
    f = proj / "wipe.py"
    f.write_text('import shutil\nshutil.rmtree("calculator")\n', encoding="utf-8")
    ws = T.Workspace(proj, read_only=(), journal=[])
    for name in ("run_script", "run_tests"):  # E-361: pytest runs it too
        out, _ = L.run_tool(ws, name, {"path": "wipe.py"})
        assert out.startswith("✗ wipe.py was not run: it deletes files (2: shutil.rmtree"), out
    ws, asked = _ws(proj, "no")
    L.run_tool(ws, "run_script", {"path": "wipe.py"})
    assert asked[0].kind == "script" and (proj / "calculator").exists()


def _session(root, *, answer="yes", mode="auto"):
    ran = []
    hooks = C.Hooks(stream=lambda chunks, step=1: SimpleNamespace(message=None, text="", stopped=False, printed=True),
                    show=lambda *a: None, confirm=lambda *a: True, run_shell=lambda c: (ran.append(c) or "ok", True),
                    web_search=lambda q: "", fetch_url=lambda u: "", confirm_delete=lambda a: answer)
    s = C.ChatSession(workspace=root, llm=object(), hooks=hooks, mode=mode)
    s.ws.journal = []
    return s, ran


@pytest.mark.parametrize("command", ["rm a.txt b.txt", "rmdir /s /q calculator", "del a.txt",
                                     "powershell Remove-Item calculator"])
def test_a_delete_command_points_to_the_tool(proj, command):
    """E-363: `rm` was refused with "type ! rm ...", which does not exist on Windows."""
    s, ran = _session(proj)
    out, ok = s._run_tool("run_command", {"command": command}, None)
    assert not ok and "delete_file" in out and not ran


def test_auto_mode_and_yes_to_all_still_ask(proj):
    s, ran = _session(proj, answer="no", mode="auto")
    s.approve_all = True
    assert not s._run_tool("delete_file", {"path": "calculator"}, None)[1]
    (proj / "wipe.py").write_text("import os\nos.remove('x')\n", encoding="utf-8")
    out, ok = s._run_tool("run_command", {"command": "python wipe.py"}, None)
    assert not ok and "deletes files" in out and not ran
    s, ran = _session(proj, mode="read-only")
    assert not s._run_tool("delete_file", {"path": "calculator"}, None)[1] and (proj / "calculator").exists()


def test_the_report_says_deleted(proj):
    """E-360: 13 deleted files were "made by a command", and files that were gone were "new"."""
    ws, _ = _ws(proj)
    L.run_tool(ws, "delete_file", {"path": "calculator"})
    assert EV.changed_line(TF.change_rows(ws.journal, proj)) == "deleted `calculator/` (3 files)"
    gone = [{"path": str(proj / f"c/{i}.py"), "existed": True, "before": "x", "after": None, "via": "command"}
            for i in range(13)]
    made = [{"path": str(proj / "c/new.py"), "existed": False, "before": None, "after": "y"}]
    assert EV.changed_line(TF.change_rows(gone + made + [{**made[0], "existed": True, "before": "y", "after": None}],
                                          proj)) == "deleted 13 files in `c/`"


def test_a_folder_with_only_hidden_files_is_not_called_empty(proj):
    """E-359: "(empty)" became "the folder is deleted"."""
    (proj / "left" / ".git").mkdir(parents=True)
    out = T.list_files(T.Workspace(proj), "left")
    assert "the folder is there" in out and ".git/" in out


@pytest.mark.parametrize("said,found", [
    ("delete the calculator app", ["calculator/", "calculator_app/"]),
    ("can you please delete calculator_app/", ["calculator_app/"]),
    ("delete calculator/__init__.py", ["calculator/__init__.py"]),
    ("remove the print line from calculator", None),
    ("which one should we keep and remove", None),
    ("delete the unused import", None),
    ("delete the calculator history", None),
])
def test_what_a_request_to_delete_means(proj, said, found):
    got = D.asked_for(said, proj)
    assert got == found
    if said == "delete the calculator app":
        assert "ask which one" in D.request_note(got)


def test_trash_stays_out_of_git_and_out_of_the_records(proj):
    from app.core import analyze as A
    (proj / "calculator" / ".codemitra" / "runs").mkdir(parents=True)
    (proj / "calculator" / ".codemitra" / "runs" / "chat.jsonl").write_text("{}\n", encoding="utf-8")
    ws, _ = _ws(proj)
    L.run_tool(ws, "delete_file", {"path": "calculator"})
    assert A.find_run_files([proj]) == []
    subprocess.run(["git", "init", "-q"], cwd=proj, check=True, timeout=30)
    shown = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=proj, capture_output=True, text=True, timeout=30)
    assert "trash" not in shown.stdout


def test_a_build_has_the_delete_tool():
    """E-352: with no delete tool, the builder passed `rm -rf` as arguments to run_script and said "deleted"."""
    from app.core import roles
    assert "delete_file" in roles.TOOLS["builder"]
    assert "delete_file" in {s["name"] for s in T.TOOL_SPECS}


@pytest.mark.parametrize("answer,picked", [
    ("the calculator folder, not calculator_app", ["calculator/"]),
    ("calculator_app", ["calculator_app/"]),
    ("the second one", ["calculator_app/"]),
    ("keep calculator_app", ["calculator/"]),
    ("both", ["calculator/", "calculator_app/"]),
    ("neither, stop", []),
    ("what is the difference?", []),
    ("add a history to calculator instead of that", ["calculator/"]),
])
def test_your_answer_to_which_one(answer, picked):
    assert D.chosen(answer, ["calculator/", "calculator_app/"]) == picked


@pytest.mark.parametrize("said,bad", [
    ("The `calculator/` folder has been deleted successfully.", True),  # the live run's words, no tool called
    ("I've deleted calculator/.", True),
    ("The calculator/ folder was not deleted.", False),
    ("The gone/ folder has been deleted; calculator_app/ is untouched.", False),
    ("I deleted the print line from calculator/__init__.py.", False),
    ("Once calculator/ is deleted, the tests will fail.", False),
])
def test_deleted_is_checked_on_the_disk(proj, said, bad):
    assert bool(D.still_there(said, proj)) is bad


def _phased(root, replies, answers):
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
    from tests.test_chat_core import fake_hooks
    from tests.test_practice_run import Spy
    asked, given = [], list(answers)
    hooks = fake_hooks()[0]
    hooks.confirm_delete = lambda a: (asked.append(a.what), given.pop(0))[1]
    model = Spy(*[AIMessage(content=r) if isinstance(r, str) else r for r in replies])
    s = C.ChatSession(workspace=root, llm=model, hooks=hooks)
    msgs = [SystemMessage(content="s")]

    def say(text):
        msgs.append(HumanMessage(content=text))
        return s.phased(msgs)
    return s, say, asked


def test_the_live_run_which_one_then_the_delete_is_done_by_code(proj):
    """Live 2026-12-24 (9B): after "the calculator folder, not calculator_app" it said "deleted successfully" and had
    called no tool. The model here never calls one either."""
    s, say, asked = _phased(proj, ["Which one do you mean: calculator/ or calculator_app/?", "Deleted calculator/."],
                            ["yes"])
    say("delete the calculator app")
    assert not asked and (proj / "calculator").exists()  # E-351: asked which one, nothing touched
    res = say("the calculator folder, not calculator_app")
    assert asked == ["calculator/"] and not (proj / "calculator").exists() and (proj / "calculator_app").exists()
    assert not res.unverified and res.journal
    assert "Changed: deleted `calculator/` (3 files)\n" in s.last_evidence  # not counted twice


def test_no_i_meant_the_other_one_asks_about_that_one(proj):
    s, say, asked = _phased(proj, ["Deleted calculator_app/."],
                            ["no: They meant calculator_app/: call delete_file for that one.", "yes"])
    say("delete calculator/")
    assert asked == ["calculator/", "calculator_app/"]
    assert (proj / "calculator").exists() and not (proj / "calculator_app").exists()


def test_a_false_deleted_is_marked_on_screen(proj):
    false = "The calculator/ folder has been deleted successfully."
    s, say, asked = _phased(proj, [false, false, false], ["no"])
    res = say("delete calculator/")
    assert (proj / "calculator").exists() and res.unverified == [false]


def test_the_end_line_says_deleted():
    from app.ui import render
    kw = dict(seconds=28, steps=1, tests_run=0, last_test_ok=None)
    assert render.turn_summary(files=1, deleted=["calculator/"], **kw).plain.strip() \
        == "✓ Deleted calculator/ · /undo brings it back · 28s"
    assert "Changed 2 files" in render.turn_summary(files=2, deleted=["calculator/"], **kw).plain
