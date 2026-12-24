"""The live part while CodeMitra works (D-113): the plan's steps ticking off, one line saying what it does now, and
what you typed meanwhile. It is redrawn in place and leaves nothing behind; finished steps print above it.

      ✓ 1 Settings page
      ◐ 2 Save the choice
      ○ 3 Tests
    ⠋ Writing settings.py · 41s  esc to stop
    (and the box under it: ui/box.py)
"""
from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Callable

from rich.console import Group
from rich.spinner import Spinner
from rich.text import Text

from app.ui import box, keys

MAX_STEPS = 8     # a longer plan shows the steps around the current one
MAX_TARGET = 60

_VERBS = {"read_file": "Reading", "search": "Searching", "list_files": "Looking in", "run_tests": "Running the tests",
          "write_file": "Writing", "edit_file": "Editing", "append_file": "Writing", "run_command": "Running",
          "check_code": "Checking", "make_dir": "Creating", "delete_file": "Deleting", "finish": "Finishing"}
_MARKS = {"done": ("✓", "m.ok"), "failed": ("✗", "m.err"), "skipped": ("–", "m.faint"), "now": ("◐", "m.accent"),
          "": ("○", "m.faint")}


def label_for(tool: str, args: dict | None) -> str:
    """'Reading app.py': what a tool call is, in words."""
    args = args or {}
    verb = _VERBS.get(tool) or tool.replace("_", " ").capitalize()
    target = "" if tool in ("run_tests", "finish") else \
        " ".join(str(args.get("path") or args.get("pattern") or args.get("query") or args.get("command") or "").split())
    if len(target) > MAX_TARGET:
        target = "…" + target[-(MAX_TARGET - 1):] if args.get("path") else target[:MAX_TARGET - 1] + "…"
    return f"{verb} {target}".strip()


def took(seconds: float) -> str:
    mins, secs = divmod(int(seconds), 60)
    return f"{mins}m {secs:02d}s" if mins else f"{secs}s"


class Steps:
    """A plan's steps and how each one stands."""

    def __init__(self, items: list[tuple[str, str]]) -> None:
        self.items = list(items)
        self.state: dict[str, str] = {}

    def start(self, step_id: str) -> None:
        self.state[step_id] = "now"

    def end(self, step_id: str, state: str) -> None:
        self.state[step_id] = state

    def lines(self, limit: int = MAX_STEPS) -> list[Text]:
        ids = [i for i, _ in self.items]
        now = next((n for n, i in enumerate(ids) if self.state.get(i) == "now"),
                   max((n for n, i in enumerate(ids) if self.state.get(i)), default=0))
        first = max(0, min(now - limit // 2, len(ids) - limit))
        out = []
        if first:
            out.append(Text(f"    … {first} before", style="m.faint"))
        for n, (step_id, title) in enumerate(self.items[first:first + limit], first + 1):
            state = self.state.get(step_id, "")
            mark, style = _MARKS[state]
            out.append(Text.assemble((f"  {mark} ", style), (f"{n} {title}", "m.text" if state == "now" else "m.dim"),
                                     no_wrap=True, overflow="ellipsis"))
        left = len(ids) - first - limit
        if left > 0:
            out.append(Text(f"    … {left} more", style="m.faint"))
        return out


class Working:
    """Context manager: the live part. `say(...)` changes the line; `hold()` takes it off the screen for a question.
    With `on_esc`, esc stops the work; without it, esc is kept for the next model call."""

    active: "Working | None" = None

    def __init__(self, console, label: str, *, steps: Steps | None = None, store=None, on_esc: Callable | None = None,
                 watch: bool = True, clock: Callable[[], float] = time.monotonic) -> None:
        self.console, self.label, self.steps, self.on_esc, self.clock = console, label, steps, on_esc, clock
        self.quiet_s = 0.0  # so long only the box shows, without the line (a quick command would flash it)
        self.watch = watch  # False: a command you typed has the keyboard, so esc and typing are not ours
        self.store = store if store is not None else keys.current()
        self.started = clock()
        self.spinner = Spinner("dots", style="m.accent")
        self._live: box.LiveBox | None = None
        self._watch: keys.KeyWatcher | None = None
        self._outer: Working | None = None
        self._held = 0  # questions open now, one inside another: back on screen only after the last one

    def say(self, label: str) -> None:
        self.label = label

    def __rich__(self):
        line = Text(f"{self.label} · {took(self.clock() - self.started)}", style="m.accent", no_wrap=True,
                    overflow="ellipsis")
        asked = self.on_esc is None and self.store is not None and self.store.stop_asked
        line.append("  ctrl+c to stop" if not self.watch else "  stopping after this · ctrl+c stops now" if asked else
                    "  esc to stop", style="m.faint")
        self.spinner.text = line
        quiet = self.clock() - self.started < self.quiet_s
        return box.Above(Group(*(self.steps.lines() if self.steps else []), *([] if quiet else [self.spinner])),
                         box.lines(self.store, self.console.width,
                                   hint="" if self.watch else "the command has the keyboard"))

    def _start(self) -> None:
        if self._held or self._live is not None:
            return
        self._live = box.LiveBox(self, console=self.console, refresh_per_second=8, transient=True)
        self._live.start(refresh=True)  # at once: the first timed redraw is 1/8 s away
        if self.store is not None and self.watch:
            on_esc = self.on_esc or (lambda: setattr(self.store, "stop_asked", True))
            self._watch = keys.KeyWatcher(self.store, on_esc=on_esc, late_stop=False)
            self._watch.__enter__()

    def _stop(self) -> None:
        try:  # the watcher first: its esc interrupts this thread, and the live part must still be taken off the screen
            if self._watch is not None:
                watch, self._watch = self._watch, None
                watch.__exit__(None, None, None)
        finally:
            if self._live is not None:
                live, self._live = self._live, None
                live.stop()

    def __enter__(self) -> "Working":
        self._outer, Working.active = Working.active, self
        if self._outer is not None:
            self._outer._stop()
        try:
            self._start()
        except BaseException:
            Working.active = self._outer
            raise
        return self

    def __exit__(self, *exc) -> None:
        try:
            self._stop()
        finally:
            Working.active, self._outer = self._outer, None
        if Working.active is not None and exc[0] is None:
            Working.active._start()


def begin(console, label: str = "Working") -> Working:
    """From your Enter to the next prompt (D-116): what runs in between shows over it, and the box never leaves."""
    w = Working(console, label)
    w.quiet_s = 0.4
    return w.__enter__()


def finish() -> None:
    """Everything live off the screen: before the input opens, and when the chat ends however it ends."""
    while Working.active is not None:
        active = Working.active
        active.__exit__(None, None, None) if active._outer is None else active._stop()
        if Working.active is active:
            Working.active = active._outer


@contextmanager
def hold():
    """Around a question: the live part goes away, the keys typed before the question are put aside (they never
    answer it), and the live part comes back after."""
    active = Working.active
    if active is not None:
        active._held += 1
        active._stop()
    try:
        keys.drain()
        yield
    finally:
        if active is not None:
            active._held -= 1
            if Working.active is active:
                active._start()
