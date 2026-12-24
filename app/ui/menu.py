"""Inline arrow-key menu for approvals (D-031): no full-screen dialog.

      Apply this edit to snake/game.py?
    ❯ 1. Yes
      2. Yes, and don't ask again
      3. No
      ↑↓ to move · enter to pick · esc to cancel

In the chat the box stays under a question (D-116): the keys stand in the input row, and a typed answer is typed there.
"""
from __future__ import annotations

from typing import Callable

from rich.text import Text

from app.ui import work
from app.ui.theme import prompt_style


PICK_KEYS = "↑↓ to move · enter to pick · esc to cancel"
TICK_KEYS = "↑↓ move · space or 1-9 tick · enter confirms · esc cancels"


def menu_lines(options: list[str], selected: int, hint: bool = True) -> list[tuple[str, str]]:
    """prompt_toolkit formatted text for the options with the cursor on `selected`."""
    out: list[tuple[str, str]] = []
    for i, label in enumerate(options):
        if i == selected:
            out.append(("class:menu.selected", f"  ❯ {i + 1}. {label}\n"))
        else:
            out.append(("class:menu.option", f"    {i + 1}. {label}\n"))
    if hint:
        out.append(("class:menu.hint", "    " + PICK_KEYS))
    return out


def _status_rows(keys: str = PICK_KEYS) -> list:
    """The box under a question, with the question's keys in the input row; nothing outside the chat."""
    from prompt_toolkit.layout.containers import Window
    from prompt_toolkit.layout.controls import FormattedTextControl

    from app.ui import box
    from app.ui.status import _rule

    if not box.status_parts():
        return []
    return [Window(FormattedTextControl(lambda: [
        ("class:status.rule", _rule() + "\n"), ("class:prompt", "› "), ("class:placeholder", keys + "\n"),
        ("class:status.rule", _rule() + "\n"), *box.status_parts()]), height=4)]


def _layout(question: str, control, rows: int, box_rows: list):
    """The question, its options and the box; in the chat on the window's last rows."""
    from prompt_toolkit.layout import Layout
    from prompt_toolkit.layout.containers import HSplit, Window
    from prompt_toolkit.layout.controls import FormattedTextControl

    from app.ui import bottom

    ask = Window(FormattedTextControl([("class:menu.question", _indented(question))]), dont_extend_height=True)
    body = HSplit([ask, Window(control, height=rows), *box_rows])
    return Layout(bottom.blank_above(body) if box_rows else body, focused_element=control)


def _indented(question: str) -> str:
    import shutil
    import textwrap

    width = max(20, shutil.get_terminal_size((100, 24)).columns - 1)
    return "\n".join(textwrap.fill(line, width, initial_indent="  ", subsequent_indent="  ", break_long_words=True,
                                   break_on_hyphens=False) for line in question.split("\n"))


def _run_inline(options: list[str], default: int, question: str = "") -> int | None:
    from prompt_toolkit.application import Application
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout.controls import FormattedTextControl
    from prompt_toolkit.styles import Style, merge_styles

    from app.ui import bottom
    from app.ui.theme import P

    state = {"i": default}
    kb = KeyBindings()

    @kb.add("up")
    @kb.add("k")
    def _(event):
        state["i"] = (state["i"] - 1) % len(options)

    @kb.add("down")
    @kb.add("j")
    @kb.add("tab")
    def _(event):
        state["i"] = (state["i"] + 1) % len(options)

    @kb.add("enter")
    def _(event):
        event.app.exit(result=state["i"])

    @kb.add("escape")
    @kb.add("c-c")
    def _(event):
        event.app.exit(result=None)

    for n in range(1, min(len(options), 9) + 1):
        @kb.add(str(n))
        def _(event, n=n):
            event.app.exit(result=n - 1)

    box_rows = _status_rows(PICK_KEYS)
    control = FormattedTextControl(lambda: menu_lines(options, state["i"], not box_rows), show_cursor=False, focusable=True)
    style = merge_styles([prompt_style(), Style.from_dict({
        "menu.selected": f"bold {P['accent']} bg:{P['add_bg']}",
        "menu.option": P["text"],
        "menu.hint": P["faint"],
        "menu.question": f"bold {P['accent']}",
    })])
    app = Application(layout=_layout(question, control, len(options) + (not box_rows), box_rows),
                      key_bindings=kb, style=style, full_screen=False, erase_when_done=True, refresh_interval=1)
    bottom.clean_resize(app)
    return app.run()


def choose(
    console,
    question: str,
    options: list[tuple[str, str]],
    *,
    default: str | None = None,
    runner: Callable[[list[str], int], int | None] | None = None,
) -> str | None:
    """Ask with an inline menu; returns the chosen key, or None if cancelled.

    `options` is [(key, label)]. Falls back to a typed number when the terminal cannot run the menu.
    Keys typed before the question was on screen never answer it (D-113).
    """
    with work.hold():
        return _choose(console, question, options, default, runner)


def _choose(console, question, options, default, runner) -> str | None:
    keys = [k for k, _ in options]
    labels = [label.replace("`", "") for _, label in options]
    question = question.replace("`", "")
    start = keys.index(default) if default in keys else 0
    from app.ui import notify

    console.print()

    def shown() -> None:
        """While it is open the question stands with its options; after it, it stays in the chat with your answer."""
        console.print(Text("  " + question, style="m.tool"))
    notify.waiting(console)
    try:
        picked = runner(labels, start) if runner else _run_inline(labels, start, question)
        shown()
    except Exception:
        shown()
        for i, label in enumerate(labels, 1):
            console.print(Text(f"    {i}. {label}", style="m.text"))
        try:
            answer = console.input("[m.accent]  ›[/m.accent] ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        if not answer:
            return default
        picked = int(answer) - 1 if answer.isdigit() and 0 < int(answer) <= len(keys) else None
    if picked is None:
        console.print(Text("    cancelled", style="m.faint"))
        return None
    console.print(Text(f"    ❯ {labels[picked]}", style="m.accent"))
    notify.working(console)
    return keys[picked]


def tick_lines(options: list[str], cursor: int, ticked: set[int], hint: bool = True) -> list[tuple[str, str]]:
    """prompt_toolkit formatted text for a tick list (I-21 /free)."""
    out: list[tuple[str, str]] = []
    for i, label in enumerate(options):
        box = "[x]" if i in ticked else "[ ]"
        style = "class:menu.selected" if i == cursor else "class:menu.option"
        out.append((style, f"  {'❯' if i == cursor else ' '} {box} {i + 1}. {label}\n"))
    if hint:
        out.append(("class:menu.hint", "    " + TICK_KEYS))
    return out


def _run_ticks(options: list[str], ticked: set[int], question: str = "") -> set[int] | None:
    from prompt_toolkit.application import Application
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.layout.controls import FormattedTextControl
    from prompt_toolkit.styles import Style, merge_styles

    from app.ui import bottom
    from app.ui.theme import P

    state = {"i": 0, "t": set(ticked)}
    kb = KeyBindings()

    def flip(i: int) -> None:
        state["t"] ^= {i}

    @kb.add("up")
    @kb.add("k")
    def _(event):
        state["i"] = (state["i"] - 1) % len(options)

    @kb.add("down")
    @kb.add("j")
    @kb.add("tab")
    def _(event):
        state["i"] = (state["i"] + 1) % len(options)

    @kb.add("space")
    def _(event):
        flip(state["i"])

    for n in range(1, min(len(options), 9) + 1):
        @kb.add(str(n))
        def _(event, n=n):
            state["i"] = n - 1
            flip(n - 1)

    @kb.add("enter")
    def _(event):
        event.app.exit(result=state["t"])

    @kb.add("escape")
    @kb.add("c-c")
    def _(event):
        event.app.exit(result=None)

    box_rows = _status_rows(TICK_KEYS)
    control = FormattedTextControl(lambda: tick_lines(options, state["i"], state["t"], not box_rows), show_cursor=False, focusable=True)
    style = merge_styles([prompt_style(), Style.from_dict({
        "menu.selected": f"bold {P['accent']} bg:{P['add_bg']}",
        "menu.option": P["text"],
        "menu.hint": P["faint"],
        "menu.question": f"bold {P['accent']}",
    })])
    app = Application(layout=_layout(question, control, len(options) + (not box_rows), box_rows),
                      key_bindings=kb, style=style, full_screen=False, erase_when_done=True, refresh_interval=1)
    bottom.clean_resize(app)
    return app.run()


def tick(console, question: str, options: list[str], ticked: set[int] | None = None, *,
         runner: Callable[[list[str], set[int]], set[int] | None] | None = None) -> list[int] | None:
    """Ask with a tick list; returns the ticked indexes (sorted), or None if cancelled. Falls back to typed
    numbers ("1 3") when the terminal cannot run the list."""
    with work.hold():
        return _tick(console, question, options, ticked, runner)


def _tick(console, question, options, ticked, runner) -> list[int] | None:
    from app.ui import notify

    ticked = set(ticked or ())
    console.print()

    def shown() -> None:
        """While it is open the question stands with its options; after it, it stays in the chat with your answer."""
        console.print(Text("  " + question, style="m.tool"))
    notify.waiting(console)
    try:
        picked = runner(options, ticked) if runner else _run_ticks(options, ticked, question)
        shown()
    except Exception:
        shown()
        for i, label in enumerate(options, 1):
            console.print(Text(f"    {'[x]' if i - 1 in ticked else '[ ]'} {i}. {label}", style="m.text"))
        try:
            answer = console.input("[m.accent]  numbers to close (enter = the ticked ones) ›[/m.accent] ").strip()
        except (EOFError, KeyboardInterrupt):
            answer = None
        if answer is None:
            picked = None
        elif not answer:
            picked = ticked
        else:
            picked = {int(w) - 1 for w in answer.replace(",", " ").split()
                      if w.isdigit() and 0 < int(w) <= len(options)}
    if picked is None:
        console.print(Text("    cancelled", style="m.faint"))
        return None
    for i in sorted(picked):
        console.print(Text(f"    ❯ {options[i]}", style="m.accent"))
    notify.working(console)
    return sorted(picked)


def ask(console, question: str, *, default: str = "", password: bool = False) -> str:
    """A typed answer, in the box where you always type (D-116). Ctrl+C raises KeyboardInterrupt, as `input` does."""
    from rich.markup import escape

    from app.ui import box, notify

    with work.hold():
        notify.waiting(console)
        try:
            if not (console.is_terminal and _console_input() and box.status_parts()):
                return console.input(f"[m.accent]  {escape(question)} ›[/m.accent] ",
                                     **({"password": True} if password else {})).strip() or default
            console.print()
            said = _run_line(question, default, password).strip()
        finally:
            notify.working(console)
        console.print(Text("  " + question, style="m.tool"))
        console.print(Text("    › " + ("•" * min(len(said), 8) if password else said or "(nothing)"), style="m.you"))
        return said


def _console_input() -> bool:
    import sys
    try:
        return bool(sys.stdin.isatty())
    except (AttributeError, ValueError, OSError):
        return False


def _run_line(question: str, default: str, password: bool) -> str:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.history import InMemoryHistory

    from app.ui import bottom, box, status
    from app.ui.input import keep_together, make_input

    inp = make_input()
    session = PromptSession(
        message=lambda: [("class:prompt", _indented(question) + "\n"), *status.prompt_message()[1:]],
        bottom_toolbar=lambda: status.framed_status(box.status_parts()), style=prompt_style(), is_password=password,
        history=InMemoryHistory(), reserve_space_for_menu=0, refresh_interval=1,
        placeholder=[("class:placeholder", "type your answer  ·  enter sends it  ·  ctrl+c cancels")],
        **({"input": inp} if inp is not None else {}))
    session.app.erase_when_done = True
    bottom.clean_resize(session.app)
    keep_together(session)
    return session.prompt(default=default)
