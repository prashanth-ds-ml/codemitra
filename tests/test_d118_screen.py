"""D-118: the screen says how it went without needing the colour, once, and in plain words."""
import io
import subprocess
import sys

import pytest
from rich.console import Console

from app import install, ui
from app.core.cli import EventPrinter
from app.core.loop import Event
from app.plural import counted


def _shown(*things):
    c = ui.apply(Console(file=io.StringIO(), width=100, color_system=None))
    for t in things:
        c.print(t)
    return c.file.getvalue()


def _build(*events):
    c = ui.apply(Console(file=io.StringIO(), width=100, color_system=None))
    p = EventPrinter(c)
    for kind, data in events:
        p(Event(kind, data))
    return c.file.getvalue()


def test_success_failure_and_a_start_have_their_own_marks():
    assert _shown(ui.tool_line("Read", "a.py", ok=True)).startswith("✓ Read")
    assert _shown(ui.tool_line("Read", "a.py", ok=False)).startswith("✗ Read")
    assert _shown(ui.shell_start("pytest")).startswith("● Run pytest")  # it has not ended yet


def test_only_a_tested_change_is_done():
    k = dict(seconds=5, steps=2, files=2)
    assert "✓ Done · 2 files changed · tests passed" in _shown(ui.turn_summary(**k, tests_run=1, last_test_ok=True))
    for more in (dict(tests_run=0, last_test_ok=None), dict(tests_run=1, last_test_ok=True, uncovered=["a.py"])):
        said = _shown(ui.turn_summary(**k, **more))
        assert "– Changed 2 files" in said and "Done" not in said


DONE = dict(steps=4, seconds=38, summary="Created it", verified="3 passed", not_verified="")


def test_a_step_that_worked_is_one_line():
    out = _build(("task", dict(id="T1", title="Settings")),
                 ("note", dict(text="T1 check before the work: fails, as it should", ok=True, expected=True)),
                 ("tests", dict(passed=True, summary="3 passed in 0.1s")), ("done", dict(status="passed", **DONE)))
    assert out.split("\n")[1:3] == ["━━ Step 1: Settings", "✓ Step 1 · 3 tests passed · 38s"] and out.count("passed") == 1


def test_a_step_that_failed_says_why_and_a_failure_it_works_on_is_shown():
    out = _build(("task", dict(id="T2", title="Graph")), ("tests", dict(passed=False, summary="1 failed in 0.1s")),
                 ("result", dict(name="edit_file", args={"path": "a.py"}, output="ok", ok=True)),
                 ("tests", dict(passed=False, summary="1 failed in 0.1s")),
                 ("done", dict(status="stuck", steps=9, seconds=140, summary="could not import graph", verified="",
                               not_verified="1 failed")),
                 ("tests", dict(passed=False, summary="1 failed", final=True)))
    assert out.index("✗ Tests") < out.index("✓ Edit a.py") < out.index("✗ Step 2 not done · 2m 20s")
    assert "could not import graph" in out and out.count("✗ Tests\n") == 1 and "✗ Tests of the project" in out


def test_a_check_that_passes_before_the_work_is_still_said():
    assert "passes already" in _build(("note", dict(text="T1 check before the work: passes already", ok=False)))


def test_counted_words():
    assert counted(1, "file") == "1 file" and counted(3, "new signal") == "3 new signals"


def test_an_install_with_an_older_python_is_made_again_by_the_setup(monkeypatch):
    ran = []
    monkeypatch.setattr(install.os, "name", "nt")
    monkeypatch.setattr(subprocess, "Popen", lambda args, **k: ran.append(args))
    monkeypatch.setattr(sys, "argv", ["codemitra"])
    monkeypatch.setattr(sys, "version_info", (3, 11, 9))
    with pytest.raises(SystemExit, match="opened in a new window"):
        install.ensure()
    assert ran[0][-1].endswith("setup.ps1")
