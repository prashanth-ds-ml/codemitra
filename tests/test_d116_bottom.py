"""D-116: the box is on the window's last rows, always: while you type, under a question, and under every live part."""
import io
import threading
import time

import pytest
from prompt_toolkit.application import create_app_session
from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from rich.console import Console
from rich.text import Text

from app import main, ui
from app.core import loop as L
from app.core import tools as T
from app.ui import bottom, box, keys, menu, status, work
from app.ui import input as I

ROWS, COLS = 30, 80


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(box, "_status", lambda speed=None, width=None: [("class:status", "  STATUS")])
    monkeypatch.setattr(bottom, "_rows", None)
    yield
    work.Working.active = None
    keys.use(None)


class Window(DummyOutput):
    def get_size(self):
        return Size(rows=ROWS, columns=COLS)

    def get_rows_below_cursor_position(self):
        return ROWS


def _rows(app):
    screen = app.renderer.last_rendered_screen
    return ["".join(screen.data_buffer[y][x].char for x in range(COLS)).rstrip() for y in range(screen.height)]


def _is_box(rows):
    return set(rows[-4]) == {"─"} and rows[-3].startswith("›") and set(rows[-2]) == {"─"} and "STATUS" in rows[-1]


def _draw(make, typed, seconds=0.6):
    """What a prompt_toolkit part shows after `typed`: the last screen of an empty window."""
    from prompt_toolkit.application import Application
    shots, was = [], Application._redraw

    def redraw(self, *a, **k):
        was(self, *a, **k)
        if self.renderer.last_rendered_screen is not None:
            shots.append(_rows(self))
    with pytest.MonkeyPatch.context() as m, create_pipe_input() as inp, create_app_session(input=inp, output=Window()):
        m.setattr(Application, "_redraw", redraw)
        m.setattr(I, "make_input", lambda: None)
        inp.send_text(typed)
        threading.Timer(seconds, lambda: inp.send_text("\x03\x03\x03")).start()
        try:
            make(inp)
        except (EOFError, KeyboardInterrupt):
            pass
    return [s for s in shots if any("STATUS" in r for r in s)]


def _input(tmp_path):
    return lambda inp: I.InputBox(
        workspace=str(tmp_path), commands=[("/kaggle", "GPU"), ("/keep", "x")], state=I.UiState(),
        message=status.prompt_message, toolbar=lambda: status.framed_status(box.status_parts()), input=inp,
        output=Window(), history_file=tmp_path / "h.txt").prompt()


def test_the_input_is_on_the_last_rows_and_a_menu_does_not_move_it(tmp_path):
    shot = [s for s in _draw(_input(tmp_path), "hi") if any("› hi" in r for r in s)][0]
    assert len(shot) == ROWS and _is_box(shot)
    menu_shot = [s for s in _draw(_input(tmp_path), "/k") if any("/keep" in r for r in s)][-1]
    assert _is_box(menu_shot) and any("/kaggle" in r for r in menu_shot[:-4])


def test_a_question_has_the_whole_box_under_it():
    shot = _draw(lambda inp: menu._run_inline(["Yes", "No"], 0, "Apply this edit?"), "")[-1]
    assert _is_box(shot) and "enter to pick" in shot[-3]
    assert [r.strip() for r in shot[-7:-4]] == ["Apply this edit?", "❯ 1. Yes", "2. No"]


def test_a_typed_answer_is_typed_in_the_box():
    shot = _draw(lambda inp: menu._run_line("Why not?", "", False), "keep it")[-1]
    assert _is_box(shot) and shot[-3] == "› keep it" and shot[-5].strip() == "Why not?"


def test_a_secret_answer_is_never_shown():
    for shot in _draw(lambda inp: menu._run_line("Paste the token", "", True), "s3cret"):
        assert not any("s3cret" in r for r in shot)


class Screen:
    """A terminal that knows what rich sends: text, line feeds, cursor up, erase line."""

    def __init__(self):
        self.rows, self.y, self.x = [""] * ROWS, 0, 0

    def write(self, s):
        import re
        for part in re.findall(r"\x1b\[[?\d;]*[A-Za-z]|\r|\n|[^\x1b\r\n]+", s):
            if part == "\r":
                self.x = 0
            elif part == "\n":
                self.x = 0
                self.y += 1
                if self.y == ROWS:
                    self.rows, self.y = self.rows[1:] + [""], ROWS - 1
            elif part.startswith("\x1b"):
                if part.endswith("A"):
                    self.y = max(0, self.y - int(part[2:-1] or 1))
                elif part.endswith("K"):
                    self.rows[self.y] = ""
            else:
                row = self.rows[self.y].ljust(self.x)
                self.rows[self.y] = row[:self.x] + part + row[self.x + len(part):]
                self.x += len(part)

    def flush(self):
        pass

    def isatty(self):
        return True


@pytest.fixture
def term(monkeypatch):
    screen = Screen()
    monkeypatch.setattr(bottom, "cursor_row", lambda: (screen.y, ROWS))
    c = Console(file=screen, force_terminal=True, width=COLS, height=ROWS, color_system=None, legacy_windows=False)
    return ui.apply(c), screen


def test_a_live_part_ends_on_the_last_row_and_leaves_the_text_where_it_was(term):
    c, screen = term
    c.print(Text("first"))
    with work.Working(c, "Reading", store=keys.TypeAhead()) as w:
        assert _is_box([r.rstrip() for r in screen.rows]) and "Reading" in screen.rows[-5]
        for n in range(3):
            c.print(Text(f"line {n}"))
            assert _is_box([r.rstrip() for r in screen.rows])
        w.say("Writing")
    assert [r for r in screen.rows if r.strip()] == ["first", "line 0", "line 1", "line 2"]
    assert screen.rows[0] == "first" and screen.y == 4  # nothing moved up, the next text goes right under


def test_a_full_window_keeps_the_box_and_loses_no_line(term):
    c, screen = term
    c.print(Text("\n" * (ROWS - 2)))
    with work.Working(c, "Reading", store=keys.TypeAhead()):
        for n in range(60):
            c.print(Text(f"line {n}"))
            assert _is_box([r.rstrip() for r in screen.rows])
    for _ in range(5):  # one part after the other: the chat does not creep up
        with work.Working(c, "Again", store=keys.TypeAhead()):
            pass
    text = [r for r in screen.rows if r.strip()]
    assert text == [f"line {n}" for n in range(60 - len(text), 60)] and len(text) >= ROWS - 6


def test_printing_while_the_live_part_redraws_loses_nothing(term):
    c, screen = term
    with work.Working(c, "Reading", store=keys.TypeAhead()) as w:
        stop = threading.Event()

        def redraw():
            while not stop.is_set():
                w._live.refresh()
        t = threading.Thread(target=redraw)
        t.start()
        for n in range(20):
            c.print(Text(f"line {n}"))
            time.sleep(0.002)
        stop.set()
        t.join(5)
        assert not t.is_alive()
    assert [r for r in screen.rows if r.strip()] == [f"line {n}" for n in range(20)]


def test_where_the_row_is_not_known_the_live_part_follows_the_text(term, monkeypatch):
    c, screen = term
    monkeypatch.setattr(bottom, "cursor_row", lambda: None)
    c.print(Text("first"))
    with work.Working(c, "Reading", store=keys.TypeAhead()):
        assert "Reading" in screen.rows[1] and "STATUS" in screen.rows[5]


def test_a_narrower_window_wraps_what_is_on_the_screen():
    assert bottom.wrapped_rows([91, 20, 91, 0], 72) == 2 and bottom.wrapped_rows([71, 72], 72) == 0


def test_the_box_is_there_from_enter_to_the_next_prompt_and_gone_after():
    c = ui.apply(Console(file=io.StringIO(), width=COLS))
    work.begin(c)
    with work.Working(c, "Inner"):
        pass
    assert work.Working.active is not None
    work.finish()
    assert work.Working.active is None


@pytest.mark.parametrize("kw, said", [({}, "esc to stop"), ({"on_esc": lambda: None}, "esc to stop"),
                                      ({"watch": False}, "ctrl+c to stop")])
def test_one_key_stops_the_work(kw, said):
    c = ui.apply(Console(file=io.StringIO(), width=COLS))
    store = keys.TypeAhead()
    w = work.Working(c, "Reading", store=store, **kw)
    c.print(w)
    assert said in c.file.getvalue()
    if not kw:
        store.stop_asked = True
        c.print(w)
        assert "stopping after this" in c.file.getvalue()


def test_a_stopped_fix_can_be_undone(tmp_path, monkeypatch):
    """E-343: esc or ctrl+c in `/fix` left its changes in the files, and `/undo` did not know them."""
    kept = {}
    monkeypatch.setattr(main.memory, "record_last_change_set", lambda ws, change: kept.update(change))
    monkeypatch.setattr(T, "run_tests", lambda ws: type("R", (), {"passed": False, "raw": "", "summary": ""})())

    def solve(task, ws, llm, **kw):
        ws.journal.append({"path": "a.py"})
        raise KeyboardInterrupt
    monkeypatch.setattr(L, "solve", solve)
    with pytest.raises(KeyboardInterrupt):
        main._cmd_fix("pytest -q", str(tmp_path), None)
    assert kept["entries"] == [{"path": "a.py"}]


def test_a_taller_window_takes_the_text_down_with_the_box(monkeypatch):
    """E-346: started small and then maximised, the text stayed in the middle of the window."""
    monkeypatch.setattr(bottom, "_rows", 30)
    assert bottom.lower(26, 41, 4) == 11                      # 11 new rows, all of them blank
    assert bottom.lower(26, 41, 4) == 0                       # once
    assert bottom.lower(10, 30, 4) == 0                       # smaller: nothing
    assert bottom.lower(29, 31, 4) == 0                       # no room under the text
    assert bottom.lower(10, 50, 4) == 0                       # there was room under the text: it stays at the top
    assert bottom.down(0) == "" and "\x1b[3L" in bottom.down(3)


def test_the_start_leaves_no_gap_under_your_command(term):
    """D-120: 1.0.0 went to the bottom first, so a new terminal showed a hole between the command and CodeMitra."""
    c, screen = term
    c.print(Text("PS> codemitra"))
    bottom.start(c)
    c.print(Text("header"))
    assert screen.rows[:2] == ["PS> codemitra", "header"]


def test_the_choices_have_no_background():
    """E-348: the library's default style put a grey block behind every question."""
    from prompt_toolkit.styles import default_ui_style, merge_styles

    from app.ui.theme import prompt_style
    style = merge_styles([default_ui_style(), prompt_style()])
    assert style.get_attrs_for_style_str("class:menu.option").bgcolor in ("", "default")


def test_the_start_box_shows_the_version_not_a_commit(monkeypatch):
    from app import update
    monkeypatch.setattr(update, "current", lambda: "9.8.7")
    assert "9.8.7" in main._header_extras({}, None, "m")
