"""W6 Run (D-111, docs/WORKFLOWS.md "Workflow 4: Run"): /try asks for a start it cannot find and remembers it, offers
to install a missing library and reruns once, waits for a server to be ready, takes extra arguments, asks to stop an
app it left running when the chat ends, asks "does it look right?" for a window app, and asks nothing unattended."""
import json
import sys
import time

from app import main
from app.commands import run_new as RN
from app.core import libs
from app.core import try_app as TA
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture


class Said:
    """A scripted person: y/n answers by question words, typed answers in order; every question is kept."""

    def __init__(self, yn=None, texts=(), interactive=True):
        self.yn_rules, self.texts, self.asked = dict(yn or {}), list(texts), []
        self.io = RN.Asker(interactive, yes_no=self._yn, text=self._text, pick=lambda q, o, d: d)

    def _yn(self, q, default):
        self.asked.append(q)
        for words, answer in self.yn_rules.items():
            if words in q:
                return answer
        return default

    def _text(self, q):
        self.asked.append(q)
        return self.texts.pop(0) if self.texts else ""


def _rows():
    rows = []
    return rows, lambda kind, **f: rows.append({"kind": kind, **f})


def _try(ws, args="", said=None, **kw):
    said = said or Said()
    out = []
    rows, record = _rows()
    res = RN.cmd_try(ws, "", args, said.io, choice={}, say=out.append, record=record, page_check=False, **kw)
    return res, out, rows, said


# ── 1. no start found: ask, remember, use it next time ──────────────────────────────────────────────────────────────

def test_no_start_found_asks_and_remembers_it(tmp_path):
    (tmp_path / "my_app.py").write_text("print('hello from my app')\n", encoding="utf-8")  # no __main__ block
    res, out, rows, said = _try(tmp_path, said=Said(texts=["python my_app.py"]))
    assert said.asked and "How do you start it?" in said.asked[0]
    assert res.state == "exited" and "hello from my app" in out[0]
    assert TA.load_project(tmp_path)["start"] == "python my_app.py"
    assert rows[0]["kind"] == "try_start_asked" and rows[0]["answer"] == "python my_app.py"
    res2, out2, _, said2 = _try(tmp_path, said=Said(interactive=False))  # next time: nothing asked
    assert not said2.asked and res2.state == "exited" and "hello from my app" in out2[0]


def test_no_start_and_no_answer_says_how_to_run_it(tmp_path):
    res, out, rows, said = _try(tmp_path, said=Said(texts=[""]))
    assert res.state == "no_entry" and "`! <command>`" in out[0] and not TA.load_project(tmp_path)


def test_in_the_chat_the_start_is_asked_once_and_remembered(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    (ws / "my_app.py").write_text("print('hello from my app')\n", encoding="utf-8")
    asked = []
    monkeypatch.setattr(main.console, "input", lambda prompt="": asked.append(prompt) or "python my_app.py")
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)
    Inputs.script = ["/try", "/try", "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert len([a for a in asked if "How do you start it" in a]) == 1
    assert out.count("hello from my app") >= 2 and "Run it yourself" not in out
    assert json.loads((ws / ".codemitra" / "project.json").read_text(encoding="utf-8"))["start"] == "python my_app.py"


# ── 2. ready check: a missing library, install it? (default no), then rerun once ───────────────────────────────────

TB = ("Traceback (most recent call last):\n  File \"main.py\", line 1, in <module>\n    import fancylib\n"
      "ModuleNotFoundError: No module named 'fancylib'\n")


def _missing_lib_project(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text("import fancylib\n", encoding="utf-8")
    (tmp_path / "requirements.txt").write_text("fancylib\n", encoding="utf-8")
    runs, installs = [], []

    def fake_watch(start, root, log, seconds=TA.WATCH_S, opener=None, server=False):
        runs.append(start.label)
        if len(runs) == 1 or not installs:
            return TA.Watched("crashed", f"`{start.label}` failed (exit 1):", TB, str(log), TB)
        return TA.Watched("exited", f"`{start.label}` ran and ended normally (exit 0).", "ok", str(log))

    monkeypatch.setattr(TA, "watch", fake_watch)
    monkeypatch.setattr(libs, "venv_python", lambda root: "/fake/.venv/python")
    monkeypatch.setattr(libs, "install", lambda root, names: installs.append(names) or (True, "installed"))
    return runs, installs


def test_a_missing_library_is_installed_on_yes_and_the_app_reruns_once(tmp_path, monkeypatch):
    runs, installs = _missing_lib_project(tmp_path, monkeypatch)
    res, out, rows, said = _try(tmp_path, said=Said(yn={"Install fancylib?": True, "debug flow": False}))
    assert any("needs `fancylib`" in q and "Install fancylib?" in q for q in said.asked)
    assert installs == [["fancylib"]] and len(runs) == 2 and res.state == "exited"
    assert {"kind": "try_install_offer", "lib": "fancylib", "answer": "yes", "by": "user", "source": "user"} in rows


def test_a_missing_library_default_is_no(tmp_path, monkeypatch):
    runs, installs = _missing_lib_project(tmp_path, monkeypatch)
    res, out, rows, said = _try(tmp_path, said=Said(yn={"debug flow": False}))  # every answer = its default
    assert installs == [] and len(runs) == 1 and res.state == "crashed" and "`/add fancylib`" in out[0]


def test_import_names_map_to_what_is_installed():
    assert libs.pip_name("cv2") == "opencv-python" and libs.pip_name("PIL") == "pillow"
    assert libs.pip_name("requests") == "requests"


# ── 3. watch: a script 8 s, a server until it is ready (up to 30 s) ─────────────────────────────────────────────────

def test_a_server_is_watched_until_it_says_it_is_ready(tmp_path):
    (tmp_path / "srv.py").write_text("import time\ntime.sleep(1)\nprint('Uvicorn running on http://127.0.0.1:9', "
                                     "flush=True)\ntime.sleep(60)\n", encoding="utf-8")
    t0 = time.monotonic()
    w = TA.watch(TA.Start([sys.executable, "srv.py"], "python srv.py"), tmp_path, tmp_path / "a.log",
                 seconds=TA.SERVER_WATCH_S, server=True)
    took = time.monotonic() - t0
    run = TA.follow(w, "python srv.py", "srv.py")
    try:
        assert w.state == "running" and w.ready and "ready after" in w.text and took < 15
    finally:
        assert run.stop() and not run.alive()


def test_a_server_that_never_says_ready_is_reported(tmp_path):
    (tmp_path / "srv.py").write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    w = TA.watch(TA.Start([sys.executable, "srv.py"], "python srv.py"), tmp_path, tmp_path / "a.log", seconds=1.5,
                 server=True)
    run = TA.follow(w, "python srv.py")
    try:
        assert w.state == "running" and "did not say it is ready in 2 s" in w.text
    finally:
        run.stop()


def test_what_counts_as_a_server(tmp_path):
    assert TA.SERVER_WATCH_S == 30 and TA.WATCH_S == 8
    assert TA.is_server(TA.Start(["py", "-m", "streamlit", "run", "a.py"], "streamlit run a.py"), tmp_path)
    assert TA.is_server(TA.Start(["npm.cmd", "run", "dev"], "npm run dev"), tmp_path)
    (tmp_path / "api.py").write_text("from flask import Flask\napp = Flask(__name__)\n", encoding="utf-8")
    assert TA.is_server(TA.Start(["py", "api.py"], "python api.py"), tmp_path)
    (tmp_path / "calc.py").write_text("print(1)\n", encoding="utf-8")
    assert not TA.is_server(TA.Start(["py", "calc.py"], "python calc.py"), tmp_path)


def test_try_passes_server_and_its_wait_to_watch(tmp_path, monkeypatch):
    (tmp_path / "api.py").write_text("import uvicorn\nif __name__ == '__main__':\n    pass\n", encoding="utf-8")
    seen = {}

    def fake_watch(start, root, log, seconds=TA.WATCH_S, opener=None, server=False):
        seen.update(seconds=seconds, server=server)
        return TA.Watched("exited", "ok", "", str(log))

    monkeypatch.setattr(TA, "watch", fake_watch)
    _try(tmp_path)
    assert seen == {"seconds": 30.0, "server": True}


# ── 4. extra arguments, and the last command is remembered ──────────────────────────────────────────────────────────

ARGV = "import sys\n\nif __name__ == '__main__':\n    print('args:', sys.argv[1:])\n"


def test_extra_arguments_are_passed_and_remembered(tmp_path):
    (tmp_path / "main.py").write_text(ARGV, encoding="utf-8")
    res, out, _, _ = _try(tmp_path, "data.csv")
    assert "args: ['data.csv']" in out[0] and res.label == "python main.py data.csv"
    assert TA.load_project(tmp_path)["last"] == {"start": "python main.py", "args": ["data.csv"],
                                                 "command": "python main.py data.csv"}
    res, out, _, _ = _try(tmp_path)  # a bare /try runs the last command again
    assert "args: ['data.csv']" in out[0]
    res, out, _, _ = _try(tmp_path, "-")  # `/try -`: no arguments
    assert "args: []" in out[0]


def test_run_it_with_words_and_streamlit_args():
    assert TA.args_request("run it with data.csv") == "/try data.csv"
    assert TA.args_request("please run the app with --rows 5.") == "/try --rows 5"
    assert TA.args_request("run it") == "" and TA.args_request("run the tests with coverage") == ""
    s = TA.with_args(TA.Start(["py", "-m", "streamlit", "run", "a.py"], "streamlit run a.py"), ["x.csv"])
    assert s.args[-2:] == ["--", "x.csv"]


def test_in_the_chat_run_it_with_data_csv(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    (ws / "main.py").write_text(ARGV, encoding="utf-8")
    Inputs.script = ["run it with data.csv", "/try out.csv", "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert "args: ['data.csv']" in out and "args: ['out.csv']" in out and "Unknown command" not in out


# ── 5. an app /try started that still runs at exit: stop it? (default no) ───────────────────────────────────────────

class FakeProc:
    pid = 4242

    def __init__(self):
        self.code = None

    def poll(self):
        return self.code


def _running():
    proc = FakeProc()
    return TA.Running(log=None, label="python game.py", proc=proc, name="game.py"), proc


def test_stop_at_exit_asks_and_stops_on_yes(monkeypatch):
    run, proc = _running()
    monkeypatch.setattr(TA.Running, "stop", lambda self: setattr(proc, "code", 1) or True)
    said = Said(yn={"Stop it?": True})
    rows, record = _rows()
    assert RN.stop_at_exit(run, said.io, record) == "stopped"
    assert said.asked == ["game.py is still running. Stop it?"] and rows[0]["answer"] == "yes"


def test_stop_at_exit_default_no_and_unattended_never_asks(monkeypatch):
    run, _ = _running()
    monkeypatch.setattr(TA.Running, "stop", lambda self: (_ for _ in ()).throw(AssertionError("stopped")))
    assert RN.stop_at_exit(run, Said().io) == "kept"
    quiet = Said(interactive=False)
    rows, record = _rows()
    assert RN.stop_at_exit(run, quiet.io, record) == "kept" and not quiet.asked and rows[0]["answer"] == "not asked"
    assert RN.stop_at_exit(None, Said().io) == ""


def test_in_the_chat_leaving_asks_to_stop_the_app(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    (ws / "game.py").write_text("if __name__ == '__main__':\n    pass\n", encoding="utf-8")
    proc = FakeProc()
    stopped = []

    def fake_watch(start, root, log, *a, **k):
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("", encoding="utf-8")
        return TA.Watched("running", f"`{start.label}` is running.", "", str(log), proc=proc)

    asked = []
    monkeypatch.setattr(TA, "watch", fake_watch)
    monkeypatch.setattr(TA.Running, "stop", lambda self: stopped.append(self.name) or True)
    monkeypatch.setattr(main.ui.menu, "choose", lambda c, q, o, default=None: asked.append(q) or "yes")
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)
    Inputs.script = ["/try", "exit"]
    main._chat()
    assert "game.py is still running. Stop it?" in asked and stopped == ["game.py"]


# ── 6. a window app: does it look right? a "no" and your words go to the debug flow; every answer is recorded ──────

def _window_app(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text("import tkinter as tk\n", encoding="utf-8")
    monkeypatch.setattr(TA, "watch", lambda start, root, log, *a, **k: TA.Watched(
        "running", f"`{start.label}` is running.", "window opened", str(log), proc=FakeProc()))


def test_a_window_app_that_looks_wrong_goes_to_the_debug_flow(tmp_path, monkeypatch):
    _window_app(tmp_path, monkeypatch)
    reports = []
    said = Said(yn={"look right?": False, "debug flow": True}, texts=["the buttons overlap"])
    res, out, rows, said = _try(tmp_path, said=said, debug=lambda r: reports.append(r) or True)
    assert "Does `python main.py` look right?" in said.asked
    assert {"kind": "looks_right", "app": "python main.py", "answer": "no", "note": "the buttons overlap",
            "by": "user", "source": "user"} in rows
    assert len(reports) == 1 and reports[0].startswith("the buttons overlap") and "window app" in reports[0]


def test_a_window_app_that_looks_right_is_recorded(tmp_path, monkeypatch):
    _window_app(tmp_path, monkeypatch)
    res, out, rows, said = _try(tmp_path, said=Said(yn={"look right?": True}), debug=lambda r: 1 / 0)
    assert [r["answer"] for r in rows if r["kind"] == "looks_right"] == ["yes"]


def test_a_script_is_not_a_window_app(tmp_path):
    (tmp_path / "main.py").write_text("print(1)\n", encoding="utf-8")
    assert not TA.is_window_app(TA.Start(["py", "main.py"], "python main.py"), tmp_path)
    (tmp_path / "ui.py").write_text("import pygame\n", encoding="utf-8")  # a module next to it opens the window
    assert TA.is_window_app(TA.Start(["py", "main.py"], "python main.py"), tmp_path)


# ── 7. unattended: never asks; y/n is no; "looks right" is "not checked" ────────────────────────────────────────────

def test_unattended_asks_nothing(tmp_path, monkeypatch):
    _window_app(tmp_path, monkeypatch)
    quiet = Said(interactive=False)
    res, out, rows, _ = _try(tmp_path, said=quiet, debug=lambda r: 1 / 0)
    assert not quiet.asked and [r["answer"] for r in rows if r["kind"] == "looks_right"] == ["not checked"]


def test_unattended_never_installs_nor_asks_for_a_start(tmp_path, monkeypatch):
    runs, installs = _missing_lib_project(tmp_path, monkeypatch)
    quiet = Said(interactive=False)
    res, out, rows, _ = _try(tmp_path, said=quiet, debug=lambda r: 1 / 0)
    assert not quiet.asked and installs == [] and res.state == "crashed"
    assert [r["answer"] for r in rows if r["kind"] == "try_install_offer"] == ["not asked"]
    empty = tmp_path / "empty"
    empty.mkdir()
    res, out, rows, _ = _try(empty, said=quiet)
    assert res.state == "no_entry" and not quiet.asked
