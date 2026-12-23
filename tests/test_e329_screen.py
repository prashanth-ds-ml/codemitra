"""E-329 (seen in the user's session of 2026-12-23): the status line far below the input, nothing on screen while a
command ran, every command shown twice."""
import io
import sys
import threading
import time

import pytest
from prompt_toolkit.application import create_app_session
from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from rich.console import Console

from app import main, ui
from app.agents import shell
from app.commands import approvals
from app.ui import input as I
from app.ui import status


class Window(DummyOutput):
    """An empty terminal window of 30 rows."""

    def get_size(self):
        return Size(rows=30, columns=80)

    def get_rows_below_cursor_position(self):
        return 30


def _rows(typed, tmp_path):
    """What the idle box draws after `typed`, one string a row."""
    shots = []
    with create_pipe_input() as inp, create_app_session(input=inp, output=Window()):
        box = I.InputBox(workspace=str(tmp_path), commands=[("/kaggle", "GPU"), ("/keep", "x"), ("/model", "y")],
                         state=I.UiState(), message=status.prompt_message,
                         toolbar=lambda: status.framed_status([("", "STATUS")]), input=inp, output=Window(),
                         history_file=tmp_path / "h.txt")

        def shot(app):
            screen = app.renderer.last_rendered_screen
            if screen is not None:
                shots.append(["".join(screen.data_buffer[y][x].char for x in range(80)).rstrip()
                              for y in range(screen.height)])
        box.session.app.after_render += shot
        inp.send_text(typed)
        threading.Timer(1.0, lambda: inp.send_text("\x03\x03\x03")).start()
        with pytest.raises(EOFError):
            box.prompt()
    return shots


def _together(rows):
    at = next(n for n, r in enumerate(rows) if r.startswith("›"))
    end = next(n for n, r in enumerate(rows) if "STATUS" in r)
    return at, end


def test_the_status_line_is_right_under_the_input(tmp_path):
    shots = [s for s in _rows("hi", tmp_path) if any("› hi" in r for r in s) and any("STATUS" in r for r in s)]
    at, end = _together(shots[-1])
    assert end - at == 2 and shots[-1][at + 1].startswith("──") and len(shots[-1]) == 30


def test_more_lines_push_the_status_line_down(tmp_path):
    shots = [s for s in _rows("one\ntwo\nthree", tmp_path) if any("three" in r for r in s) and any("STATUS" in r for r in s)]
    at, end = _together(shots[-1])
    assert end - at == 4


def test_the_command_menu_still_opens(tmp_path):
    shots = _rows("/k", tmp_path)
    assert any(any("/keep" in r for r in s) and any("/kaggle" in r for r in s) for s in shots)


# ── a command: shown once, with a live line, and esc works ─────────────────────────────────────────────────────

@pytest.fixture
def asked(monkeypatch):
    c = ui.apply(Console(record=True, width=120, color_system=None, file=io.StringIO()))
    monkeypatch.setattr(main, "console", c)
    monkeypatch.setattr(approvals.ui.menu, "choose", lambda *a, **k: "approve")
    monkeypatch.setattr(approvals.memory, "is_shell_command_trusted", lambda *a: False)
    return c


def test_the_approval_does_not_repeat_a_command_already_on_screen(asked, tmp_path, monkeypatch):
    monkeypatch.setattr(shell._config, "root_workspace", str(tmp_path))
    monkeypatch.setitem(approvals.ANNOUNCED, "command", "python -V")
    assert approvals._confirm_shell("python -V", str(tmp_path)) == "python -V"
    assert "python -V" not in asked.export_text()


@pytest.mark.parametrize("command", ["python -c " + "x" * 120, "python  -c 'a\nb'", "rm other.txt"])
def test_a_command_not_fully_on_screen_is_shown_whole(asked, tmp_path, monkeypatch, command):
    """What you approve is always what runs: a cut, reshaped or different command is shown in full."""
    monkeypatch.setattr(shell._config, "root_workspace", str(tmp_path))
    monkeypatch.setitem(approvals.ANNOUNCED, "command", command if command != "rm other.txt" else "python -V")
    approvals._confirm_shell(command, str(tmp_path))
    shown = "".join(asked.export_text().split())
    assert "".join(command.split()) in shown and "Runshellcommand" in shown


def test_another_folder_is_always_named(asked, tmp_path, monkeypatch):
    (tmp_path / "sub").mkdir()
    monkeypatch.setattr(shell._config, "root_workspace", str(tmp_path))
    monkeypatch.setitem(approvals.ANNOUNCED, "command", "python -V")
    approvals._confirm_shell("python -V", str(tmp_path / "sub"))
    assert "sub" in "".join(asked.export_text().split())


def test_a_waiting_command_can_be_interrupted():
    import _thread
    import subprocess
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
    threading.Timer(0.5, _thread.interrupt_main).start()
    t = time.monotonic()
    try:
        with pytest.raises(KeyboardInterrupt):
            shell._wait(p, 15)
        assert time.monotonic() - t < 5
    finally:
        p.kill()
        p.wait()
