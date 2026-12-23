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

from app.ui import keys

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


def lines(store, width: int, speed: float | None = None) -> list[Text]:
    """What stands under the live part: the messages lined up, then the box."""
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
        hint = "type your next message  ·  enter lines it up" if keys.can_read() else ""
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
    flicker. Terminals that do not know the two codes ignore them."""

    def process_renderables(self, renderables):
        out = super().process_renderables(renderables)
        if not self.console.is_terminal or self.console.legacy_windows:
            return out
        return [_code("\x1b[?2026h"), *out, _code("\x1b[?2026l")]


def _code(text: str) -> Control:
    code = Control()
    code.segment = Segment(text, None, [(ControlType.CARRIAGE_RETURN,)])
    return code
