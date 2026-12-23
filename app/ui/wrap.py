"""Long lines wrap under their own text, not at the left edge (D-115). A render hook on the console, so every line
CodeMitra prints gets it: "  ☁  Kaggle ..." goes on under "Kaggle", "  ⎿  failed ..." under "failed"."""
from __future__ import annotations

import re

from rich.console import RenderHook
from rich.text import Text

_LEAD = re.compile(r"\s*(?:(?:[^\w\s`'\"“(\[<{/$@#…]\ufe0f?|\d{1,2}\.)\s+)?")
MAX_LEAD = 12


def lead_of(line: str) -> int:
    """The columns before a line's own words: its indent and one mark ("● ", "⎿  ", "2. ")."""
    from rich.cells import cell_len
    n = cell_len(_LEAD.match(line).group(0))
    return n if n <= MAX_LEAD else len(line) - len(line.lstrip(" "))


class Hanging:
    def __init__(self, text: Text) -> None:
        self.text = text

    def __rich_console__(self, console, options):
        if options.no_wrap:
            yield self.text
            return
        width = options.max_width
        rows = list(self.text.split("\n", allow_blank=True))
        for row in rows:
            lead = lead_of(row.plain)
            if row.cell_len <= width or not lead or width - lead < 20:
                yield row
                continue
            at = _index(row.plain, lead)
            head, body = row[:at], row[at:]
            body.style = row.style
            for n, piece in enumerate(body.wrap(console, width - lead)):
                yield Text.assemble(head if n == 0 else " " * lead, piece, style=row.style)


def _index(plain: str, cells: int) -> int:
    from rich.cells import cell_len
    n = 0
    while n < len(plain) and cell_len(plain[:n]) < cells:
        n += 1
    return n


class Wrapping(RenderHook):
    def __init__(self, console) -> None:
        self.console = console

    def process_renderables(self, renderables):
        width = self.console.width
        return [Hanging(r) if type(r) is Text and r.end == "\n" and not r.no_wrap and r.justify in (None, "default", "left")
                and any(len(ln) * 2 > width and _cells(ln) > width for ln in r.plain.split("\n")) else r
                for r in renderables]


def _cells(line: str) -> int:
    from rich.cells import cell_len
    return cell_len(line)


def you_said(text: str, width: int) -> Text:
    """A message you sent: whole words per line, under each other (the box itself breaks a line anywhere)."""
    from rich.console import Console
    out = Text("› ", style="m.accent.b")
    ruler = Console(width=max(20, width), color_system=None)
    pieces = [p for line in str(text).split("\n") for p in (Text(line).wrap(ruler, max(20, width) - 3) or [Text("")])]
    out.append("\n".join(("  " if n else "") + p.plain.rstrip() for n, p in enumerate(pieces)), style="m.you")
    return out


__all__ = ["Hanging", "Wrapping", "lead_of", "you_said"]
