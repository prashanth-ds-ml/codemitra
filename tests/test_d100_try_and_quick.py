"""D-100: plain requests that are one command (undo, the tests, starting the app) run by code with no model call, and
`/try` starts the project the way it starts, watches it and reports (live 2026-12-05: a GUI called fixed four times
crashed each time the user ran it)."""
import json
import os
import signal
import sys

import pytest

from app import main
from app.core import intent
from app.core import try_app as TA
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture


@pytest.mark.parametrize("text,want", [
    ("undo", "/undo"), ("undo that", "/undo"), ("please revert the last change", "/undo"),
    ("take it back", "/undo"), ("undo everything", "/undo all"), ("revert all your changes", "/undo all"),
    ("run the tests", "/test"), ("rerun tests again", "/test"), ("check the tests", "/test"),
    ("run it", "/try"), ("open the app", "/try"), ("start the server", "/try"), ("try it out", "/try"),
    ("lets run the calculator", "/try"), ("push it to github", "/push"),
    ("revert the colour change in settings.py", ""), ("undo the redo button logic", ""),
    ("run the migration script on prod", ""), ("open the file and add a header", ""),
    ("start a new project for a todo app", ""), ("try a different approach for the parser", ""),
])
def test_plain_one_command_requests(text, want):
    assert intent.quick_command(text) == want


def test_how_the_project_starts_is_read_from_it(tmp_path):
    assert TA.entry(tmp_path) is None
    (tmp_path / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
    assert TA.entry(tmp_path).page.endswith("index.html")
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"start": "node s.js"}}), encoding="utf-8")
    assert TA.entry(tmp_path).label == "npm run start"
    (tmp_path / "calc").mkdir()
    (tmp_path / "calc" / "__main__.py").write_text("print(1)\n", encoding="utf-8")
    assert TA.entry(tmp_path).label == "python -m calc"
    (tmp_path / "main.py").write_text("print(1)\n", encoding="utf-8")
    assert TA.entry(tmp_path).label == "python main.py"
    (tmp_path / "dash.py").write_text("import streamlit as st\nst.write(1)\n", encoding="utf-8")
    assert TA.entry(tmp_path).label == "streamlit run dash.py"


def _start(tmp_path, code):
    (tmp_path / "main.py").write_text(code, encoding="utf-8")
    return TA.Start([sys.executable, "main.py"], "python main.py")


def test_a_program_that_ends_well(tmp_path):
    w = TA.watch(_start(tmp_path, "print('result: 6.283')\n"), tmp_path, tmp_path / "app.log", seconds=20)
    assert w.state == "exited" and "result: 6.283" in w.output and not w.traceback


def test_a_crash_is_reported_with_its_traceback(tmp_path):
    code = "def evaluate(e):\n    raise ValueError(f'cannot read {e}')\n\nevaluate('2pi')\n"
    w = TA.watch(_start(tmp_path, code), tmp_path, tmp_path / "app.log", seconds=20)
    assert w.state == "crashed" and "exit 1" in w.text
    assert w.traceback.startswith("Traceback") and "ValueError: cannot read 2pi" in w.traceback


def test_a_window_or_server_keeps_running_and_says_where(tmp_path):
    code = "import time\nprint('Serving on http://127.0.0.1:8765', flush=True)\ntime.sleep(60)\n"
    w = TA.watch(_start(tmp_path, code), tmp_path, tmp_path / "app.log", seconds=3)
    try:
        assert w.state == "running" and "http://127.0.0.1:8765" in w.text and "stays open" in w.text
    finally:
        pid = int(w.text.split("pid ")[1].split(")")[0])
        os.kill(pid, signal.SIGTERM)


def test_a_page_opens_in_the_browser(tmp_path):
    (tmp_path / "index.html").write_text("<h1>hi</h1>", encoding="utf-8")
    opened = []
    w = TA.watch(TA.entry(tmp_path), tmp_path, tmp_path / "app.log", opener=opened.append)
    assert w.state == "opened" and opened and opened[0].startswith("file:")


def test_run_it_in_the_chat_starts_the_app_and_offers_the_debug_flow(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    (ws / "main.py").write_text("raise ValueError('cannot read 2pi')\n", encoding="utf-8")
    asked = []
    monkeypatch.setattr(main.ui.menu, "choose", lambda console, q, opts, default=None: asked.append(q) or "no")
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)
    Inputs.script = ["run it", "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert "→ /try" in out and "python main.py" in out and "failed (exit 1)" in out
    assert "ValueError: cannot read 2pi" in out
    assert asked == ["It printed an error. Fix it with the debug flow?"]


def test_undo_that_in_the_chat_is_the_undo_command(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    called = []
    monkeypatch.setattr(main.filesystem, "undo_last_change_set", lambda w: called.append(w) or "Undid 1 file.")
    Inputs.script = ["undo that", "exit"]
    main._chat()
    assert called and "→ /undo" in " ".join(capsys.readouterr().out.split())
