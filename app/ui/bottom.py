"""The box stays on the last rows of the window (D-116): the chat scrolls above it. It is still a normal terminal chat,
no full screen and no scroll region, so the wheel, selecting and copying work as before.

    start           the cursor goes to the last row, so the empty space is above the text
    a live part     (ui/box.py) blank rows above it fill what is left of the window
    input, question (prompt_toolkit) a blank part above them does the same

Where the cursor's row cannot be read (not a Windows console) a live part follows the text, as before.
"""
from __future__ import annotations

import sys
import threading

from rich.cells import cell_len
from rich.segment import Segment


def cursor_row() -> tuple[int, int] | None:
    """(the cursor's row in the window from 0, the window's rows); None when it cannot be read."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class Info(ctypes.Structure):
            _fields_ = [("size", wintypes._COORD), ("cursor", wintypes._COORD), ("attributes", wintypes.WORD),
                        ("window", wintypes.SMALL_RECT), ("largest", wintypes._COORD)]

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GetStdHandle.restype = wintypes.HANDLE
        k.GetConsoleScreenBufferInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Info)]
        info = Info()
        if not k.GetConsoleScreenBufferInfo(k.GetStdHandle(-11), ctypes.byref(info)):
            return None
        rows = info.window.Bottom - info.window.Top + 1
        row = info.cursor.Y - info.window.Top
        return (row, rows) if 0 <= row < rows else None
    except Exception:  # noqa: BLE001 - only the place of the box depends on it
        return None


def start(console) -> None:
    """After the screen was cleared: the next text is printed just above the bottom."""
    if console.is_terminal and not console.is_dumb_terminal:
        console.file.write("\n" * max(0, console.size.height - 1))
        console.file.flush()


def one_at_a_time(console) -> None:
    """Two threads print: the work, and the redraw of the live part. Each goes up over the last live part before it
    writes; when both had measured the same one, the second wiped the first one's text. So one print, from measuring
    to writing, is never cut in two."""
    if getattr(console, "print_lock", None) is not None:
        return
    lock = console.print_lock = threading.RLock()
    enter, leave = console._enter_buffer, console._exit_buffer

    def locked_enter() -> None:
        lock.acquire()
        enter()

    def locked_leave() -> None:
        try:
            leave()
        finally:
            lock.release()

    console._enter_buffer, console._exit_buffer = locked_enter, locked_leave


class Counted:
    """Something printed above the live part; adds the rows it takes to `seen`."""

    def __init__(self, renderable, seen: list[int]) -> None:
        self.renderable, self.seen = renderable, seen

    def __rich_console__(self, console, options):
        col = 0
        for seg in console.render(self.renderable, options):
            if not seg.control:
                pieces = seg.text.split("\n")
                for n, piece in enumerate(pieces):
                    col += cell_len(piece)
                    if n < len(pieces) - 1:
                        self.seen[0] += 1 + max(0, col - 1) // max(1, console.width)  # a long line takes more rows
                        col = 0
            yield seg


class Fill:
    """A LiveRender drawn at least `room()` rows tall, the blank ones first. The blanks are part of the live part, so
    they are taken off with it and the next text goes right under the last one."""

    def __init__(self, live_render, room, drawn: list[int]) -> None:
        self.live_render, self.room, self.drawn = live_render, room, drawn

    def __rich_console__(self, console, options):
        live, shown = self.live_render, self.live_render.renderable
        live.set_renderable(_Down(shown, self.room(), self.drawn))
        try:
            yield from console.render(live, options)
        finally:
            live.set_renderable(shown)


class _Down:
    def __init__(self, renderable, rows: int, drawn: list[int]) -> None:
        self.renderable, self.rows, self.drawn = renderable, rows, drawn

    def __rich_console__(self, console, options):
        lines = console.render_lines(self.renderable, options.update(height=None), pad=False)
        self.drawn[:] = [sum(seg.cell_length for seg in line) for line in lines]
        for line in [[]] * max(0, self.rows - len(lines)) + lines:
            yield from line
            yield Segment.line()


def wrapped_rows(widths, width: int) -> int:
    """The rows a terminal adds when it is made narrower: a line that no longer fits goes on in the next row."""
    return sum(max(0, w - 1) // max(1, width) for w in widths)


def clean_resize(app) -> None:
    """prompt_toolkit wipes as many rows as it drew; after the window was made narrower the wrapped rule took more,
    and a second input line stayed on the screen."""
    redraw = app._on_resize

    def on_resize() -> None:
        from prompt_toolkit.data_structures import Point

        r = app.renderer
        screen, at = r._last_screen, r._cursor_pos
        if screen is not None and sys.platform == "win32":  # these terminals wrap what is on the screen again
            width = app.output.get_size().columns
            used = [max((x + 1 for x, c in screen.data_buffer[y].items() if c.char.strip()), default=0)
                    for y in range(at.y)]
            r._cursor_pos = Point(x=at.x, y=at.y + wrapped_rows(used, width))
        redraw()
    app._on_resize = on_resize


def blank_above(container):
    """`container` on the last rows of the window: what is left of it is blank, above."""
    from prompt_toolkit.layout.containers import HSplit, Window

    return HSplit([Window(), container])
