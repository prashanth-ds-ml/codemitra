"""The box at the bottom (D-114): your line between two rules, the status line under it. prompt_toolkit draws it while
CodeMitra waits for you; this draws the same one while it works and under a question, so the bottom of the screen
keeps its shape.

      next: now say it shorter
    ────────────────────────────────────────────────
    › also add a ▏
    ────────────────────────────────────────────────
      laptop · qwen3.5 128K · ask · ctx 12% · my_app          24 tok/s · CPU 35% · RAM 4.1G free
"""
from __future__ import annotations

from typing import Callable

from rich.console import Group
from rich.control import Control
from rich.live import Live
from rich.segment import ControlType, Segment
from rich.text import Text

from app.ui import bottom, keys

TYPED_LINES = 3  # of a longer message the last lines are shown
_STYLES = {"class:status": "m.dim", "class:status.accent": "m.accent", "class:status.warn": "m.err",
           "class:status.rule": "m.faint"}

# where the status line comes from: the chat sets it (one terminal per process, like the typed keys in ui.keys)
_status: Callable | None = None


def use_status(source: Callable | None) -> None:
    """`source(speed=None, width=None)` returns the status line as prompt_toolkit parts; None: no box."""
    global _status
    _status = source


def status_parts(speed: float | None = None, width: int | None = None) -> list[tuple[str, str]]:
    """The status line, [] when there is none. It is only for show: an error in it never stops the work."""
    if _status is None:
        return []
    try:
        return _status(speed=speed, width=width)
    except Exception:  # noqa: BLE001
        return []


def _cut(text: str, width: int) -> str:
    """The end of a line too long to show: that is where you are typing."""
    return text if len(text) <= width else "…" + text[-(width - 1):]


def queued_lines(store) -> list[Text]:
    """The messages lined up with Enter."""
    out = []
    for text in list(store.queue)[-3:] if store is not None else []:
        out.append(Text.assemble(("  next: ", "m.dim"), (" ".join(text.split()), "m.you"),
                                 no_wrap=True, overflow="ellipsis"))
    return out


def lines(store, width: int, speed: float | None = None, hint: str = "") -> list[Text]:
    """What stands under the live part: the messages lined up, then the box. `hint`: said in the empty input row."""
    out = queued_lines(store)
    typed = store.text if store is not None else ""
    parts = status_parts(speed, width)
    if not parts and not typed:
        return out
    if parts:
        rule = Text("─" * max(20, width - 1), style="m.faint", no_wrap=True, overflow="crop")
        out.append(rule)
    if typed:
        shown = typed.split("\n")[-TYPED_LINES:]
        for n, line in enumerate(shown):
            row = Text.assemble(("› " if n == 0 else "  ", "m.accent.b"), (_cut(line, max(10, width - 5)), "m.you"),
                                no_wrap=True, overflow="crop")
            if n == len(shown) - 1:
                row.append("▏", style="m.accent")
            out.append(row)
    else:
        hint = hint or ("type your next message  ·  enter lines it up" if keys.can_read() else "")
        out.append(Text.assemble(("› ", "m.accent.b"), (hint, "m.faint"), no_wrap=True, overflow="ellipsis"))
    if parts:
        out.append(rule)
        out.append(Text.assemble(*((t, _STYLES.get(s, "m.dim")) for s, t in parts), no_wrap=True, overflow="ellipsis"))
    return out


class Above:
    """`top` with `under` below it, never taller than the window: a tall `top` shows its last rows, where the news is
    (rich would cut the bottom off, which is the box)."""

    def __init__(self, top, under: list) -> None:
        self.top, self.under = top, under

    def __rich_console__(self, console, options):
        rows = console.render_lines(self.top, options.update(height=None), pad=False)
        room = max(1, console.size.height - len(self.under) - 1)
        for row in rows[-room:]:
            yield from row
            yield Segment.line()
        if self.under:
            yield Group(*self.under)


class LiveBox(Live):
    """A Live whose redraw reaches the screen in one piece (synchronized output), so a bigger live part does not
    flicker. Terminals that do not know the two codes ignore them. With the box, it ends on the window's last row
    (D-116)."""

    _ending = False  # being taken off the screen

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._drawn: list[int] = []  # the width of each row drawn last
        lock = getattr(self.console, "print_lock", None)
        if lock is not None:  # one lock for both, or the redraw and a print could wait for each other
            self._lock = lock

    def get_renderable(self):
        return "" if self._ending else super().get_renderable()

    def stop(self) -> None:
        """Taken off as one empty row: rich goes one row below a live part that ends on the last row, which moved the
        whole chat up by a row each time."""
        with self._lock:
            self._ending = self._started and not self._nested
            super().stop()

    def _pinned(self, out: list) -> list:
        """`out` (cursor back up, what is printed, the live part) with blank rows that push the live part down."""
        at = None if self._ending or not status_parts() else bottom.cursor_row()
        if at is None:
            return out
        row, rows = at
        wrapped = bottom.wrapped_rows(self._drawn, self.console.width)
        if wrapped:  # the window was made narrower: what is on the screen takes more rows now
            out[0] = Control(*out[0].segment.control, *((ControlType.CURSOR_UP, 1), (ControlType.ERASE_IN_LINE, 2)) * wrapped)
        top = max(0, row - max(0, self._live_render.last_render_height - 1) - wrapped)
        n = bottom.lower(top, rows, max(5, len(self._drawn)))  # the window was made taller: the text goes down too
        top += n
        seen = [0]
        return [out[0], *([_code(bottom.down(n))] if n else []), *(bottom.Counted(r, seen) for r in out[1:-1]),
                bottom.Fill(self._live_render, lambda: rows - top - seen[0], self._drawn)]

    def process_renderables(self, renderables):
        out = super().process_renderables(renderables)
        if out and out[-1] is self._live_render and self.console.is_terminal and not self.console.legacy_windows:
            out = self._pinned(out)
        if not self.console.is_terminal or self.console.legacy_windows:
            return out
        return [_code("\x1b[?2026h"), *out, _code("\x1b[?2026l")]


def _code(text: str) -> Control:
    code = Control()
    code.segment = Segment(text, None, [(ControlType.CARRIAGE_RETURN,)])
    return code
