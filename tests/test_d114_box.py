"""D-114: the box at the bottom (your line between two rules, the status line) is always there and keeps its shape."""
import pytest
from rich.console import Console
from rich.text import Text

from app import main, ui
from app.ui import box, keys, status, work
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture

STATUS = [("class:status", "  laptop · qwen3.5 · "), ("class:status.accent", "ask"), ("class:status.warn", " · ctx 90%")]


@pytest.fixture(autouse=True)
def _own_status(monkeypatch):
    monkeypatch.setattr(box, "_status", None)


@pytest.fixture
def shown(monkeypatch):
    monkeypatch.setattr(box, "_status", lambda speed=None, width=None: STATUS + (
        [("class:status", f" · {speed:.0f} tok/s")] if speed else []))
    monkeypatch.setattr(keys, "can_read", lambda: True)


def term(width=60, height=20):
    return ui.apply(Console(record=True, width=width, height=height, color_system=None))


def rows(renderable, **kw):
    c = term(**kw)
    c.print(renderable)
    return c.export_text().rstrip("\n").split("\n")


def test_the_box_keeps_its_shape_while_you_type(shown):
    store = keys.TypeAhead()
    empty = [t.plain for t in box.lines(store, 60)]
    store.text = "also add"
    typed = [t.plain for t in box.lines(store, 60, speed=24)]
    assert len(empty) == len(typed) == 4 and empty[0] == empty[2] == typed[0] == "─" * 59
    assert empty[1].startswith("› type your next message") and typed[1] == "› also add▏"
    assert empty[3] == "  laptop · qwen3.5 · ask · ctx 90%" and typed[3].endswith("24 tok/s")
    store.queue = ["now say it shorter"]
    assert [t.plain for t in box.lines(store, 60)][0] == "  next: now say it shorter"


def test_a_long_message_shows_its_end_and_stays_on_its_rows(shown):
    store = keys.TypeAhead()
    store.text = "x" * 200 + "END"
    out = rows(work.Group(*box.lines(store, 60)))
    assert len(out) == 4 and out[1].startswith("› …") and out[1].endswith("END▏")
    store.text = "\n".join(f"line {n}" for n in range(10))
    out = rows(work.Group(*box.lines(store, 60)))
    assert len(out) == 6 and out[3] == "  line 9▏"


def test_outside_the_chat_there_is_no_box():
    assert box.lines(None, 60) == [] and box.lines(keys.TypeAhead(), 60) == []


def test_where_typing_cannot_be_read_the_box_does_not_promise_it(shown, monkeypatch):
    monkeypatch.setattr(keys, "can_read", lambda: False)
    assert box.lines(keys.TypeAhead(), 60)[1].plain == "› "


def test_a_broken_status_never_stops_the_work(monkeypatch):
    monkeypatch.setattr(box, "_status", lambda **kw: 1 / 0)
    assert box.lines(keys.TypeAhead(), 60) == []


def test_a_tall_live_part_gives_way_to_the_box(shown):
    """rich cuts a too tall live part at the bottom: that would be the box."""
    tall = Text("\n".join(f"row {n}" for n in range(50)))
    out = rows(box.Above(tall, box.lines(keys.TypeAhead(), 60)), height=12)
    assert len(out) == 11 and out[-1].startswith("  laptop") and "row 49" in out and "row 0" not in out


def test_the_working_line_and_the_answer_both_have_the_box(shown):
    from langchain_core.messages import AIMessageChunk
    w = work.Working(term(), "Reading app.py", store=keys.TypeAhead())
    out = rows(w)
    assert "Reading app.py" in out[0] and set(out[1]) == {"─"} and out[4].startswith("  laptop")
    seen = []

    class Look(box.LiveBox):
        def process_renderables(self, renderables):
            seen.append("\n".join(rows(self.renderable)))
            return super().process_renderables(renderables)

    c = Console(file=__import__("io").StringIO(), force_terminal=True, width=60, height=20)
    ui.apply(c)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(box, "LiveBox", Look)

        def chunks():
            import time
            yield AIMessageChunk(content="Half an ans")
            time.sleep(0.4)
            yield AIMessageChunk(content="wer.")
        ui.stream_reply(c, chunks(), under=lambda s: box.lines(keys.TypeAhead(), 60, s))
    mid = [s for s in seen if "Half an ans" in s]
    assert mid and "Writing…" in mid[-1] and "laptop · qwen3.5" in mid[-1]


def test_a_question_has_the_status_line_under_it(shown):
    assert len(ui.menu._status_rows()) == 1
    box.use_status(None)
    assert ui.menu._status_rows() == []


def test_a_narrow_window_drops_the_branch_then_the_folder():
    def line(width):
        return "".join(t for _, t in status.status_line(model="qwen3.5", mode="ask", total_tokens=0, context_limit=100,
                                                        cwd="C:/x/my_project", branch="feature-x", width=width, right=[("", "CPU")]))
    assert "my_project (feature-x)" in line(100)
    assert "my_project" in line(45) and "feature-x" not in line(45)
    assert "my_project" not in line(28) and "ctx 0%" in line(28) and len(line(28)) < 28


def test_the_chat_gives_the_box_its_status(harness):  # noqa: F811
    got = []
    Inputs.script = [lambda: got.append("".join(t for _, t in box.status_parts(24.0, 160))) or "exit"]
    main._chat()
    assert "ctx 0%" in got[0] and "proj" in got[0] and "24 tok/s" in got[0]


def test_a_message_typed_just_before_the_box_opens_is_sent(harness, monkeypatch, capsys):  # noqa: F811
    """E-322 (real console): "exit" and Enter typed in the moment before the box opened stayed in it with a line break."""
    waiting = list("/rate 4\r")
    monkeypatch.setattr(keys, "_console_keys", lambda: (lambda: waiting.pop(0), lambda: bool(waiting)))
    monkeypatch.setattr(Inputs, "remember", lambda self, t: None, raising=False)
    Inputs.script = ["exit"]
    main._chat()
    assert "4/5 noted" in capsys.readouterr().out and not waiting
