"""The input box (D-035): multi-line editing, saved history, `/` and `@` menus, paste folding, mode switching.

Keys
    enter               send (or pick the highlighted menu item)
    shift+enter         new line (also alt+enter, ctrl+enter, ctrl+j)
    ↑ ↓                 move between lines; at the first/last line, earlier prompts
    ctrl+← ctrl+→       jump a word        ctrl+backspace / ctrl+w   delete a word
    ctrl+r              search earlier prompts
    esc esc             clear the input; on an empty line, go back to an earlier message (/rewind)
    ctrl+c              clear, or (on an empty line, twice) quit
    tab / →             on an empty line, take the grey suggestion
    shift+tab           next mode: ask → auto-edit → plan
    ctrl+o              show the last folded output or thinking
    ctrl+l              clear the screen (the conversation is kept)
    ctrl+g              open the input in your editor
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Callable

from prompt_toolkit import PromptSession
from prompt_toolkit.application.current import get_app
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.filters import Condition
from prompt_toolkit.history import FileHistory, InMemoryHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.key_binding.bindings.named_commands import get_by_name
from prompt_toolkit.keys import Keys
from prompt_toolkit.styles import DynamicStyle

from app.ui import bottom
from app.ui.theme import prompt_style

# CodeMitra's session modes, in shift+tab order, with the names the user sees.
MODES = ("approve", "auto", "plan")
MODE_LABELS = {"approve": "ask", "auto": "auto-edit", "plan": "plan", "read-only": "plan"}

RATE_GOOD, RATE_BAD = "\x00rate:good", "\x00rate:bad"  # what prompt() returns for the + / - key (never typed text)
PASTE_FOLD_LINES = 12
PASTE_FOLD_CHARS = 1500
_PASTE_TOKEN = re.compile(r"\[pasted text #(\d+): \d+ lines\]")

_SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".codemitra", ".pytest_cache", "dist", "build",
              ".mypy_cache", ".ruff_cache", ".idea", ".vscode", ".tox", ".next", "target"}


def _is_secret_file(name: str) -> bool:
    """Never offer secrets in the `@` menu."""
    low = name.lower()
    return (low.startswith(".env") or low.endswith((".pem", ".key", ".p12", ".pfx"))
            or low in {"id_rsa", "id_ed25519", ".npmrc", ".pypirc", ".netrc"})


def mode_label(mode: str) -> str:
    return MODE_LABELS.get(mode, mode)


def next_mode(mode: str) -> str:
    mode = "plan" if mode == "read-only" else mode
    return MODES[(MODES.index(mode) + 1) % len(MODES)] if mode in MODES else MODES[0]


@dataclass
class Folded:
    """The last thing shown folded (long command output, hidden thinking); ctrl+o prints it in full."""
    title: str = ""
    text: str = ""

    def remember(self, title: str, text: str) -> None:
        if text and text.strip():
            self.title, self.text = title, text


@dataclass
class UiState:
    """Per-session interface state (the chat loop owns one)."""
    mode: str = "approve"
    notice: str = ""
    notice_until: float = 0.0
    last_ctrl_c: float = 0.0
    folded: Folded = field(default_factory=Folded)
    pastes: dict[int, str] = field(default_factory=dict)
    suggestion: str = ""    # D-113: the grey next message in the empty box; tab takes it
    can_rate: bool = False  # D-079: right after an answer, + / - on the empty prompt rates it (one key, no Enter)

    def say(self, text: str, seconds: float = 3.0) -> None:
        self.notice, self.notice_until = text, time.monotonic() + seconds

    def current_notice(self) -> str:
        return self.notice if time.monotonic() < self.notice_until else ""


# ── completion ───────────────────────────────────────────────────────────────

class FileIndex:
    """Workspace files for `@` completion, refreshed at most every few seconds."""

    def __init__(self, root: str, *, ttl: float = 15.0, limit: int = 20000) -> None:
        self.root, self.ttl, self.limit = root, ttl, limit
        self._files: list[str] = []
        self._at = -1e9

    def files(self) -> list[str]:
        if time.monotonic() - self._at < self.ttl:
            return self._files
        out: list[str] = []
        try:
            for dirpath, dirnames, filenames in os.walk(self.root):
                dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS and not d.endswith(".egg-info"))
                rel = os.path.relpath(dirpath, self.root)
                for name in sorted(filenames):
                    if _is_secret_file(name):
                        continue
                    out.append(name if rel == "." else f"{rel}/{name}".replace("\\", "/"))
                    if len(out) >= self.limit:
                        raise StopIteration
        except StopIteration:
            pass
        except OSError:
            pass
        self._files, self._at = out, time.monotonic()
        return out

    def search(self, query: str, n: int = 15) -> list[str]:
        q = query.lower().replace("\\", "/")
        scored = []
        for path in self.files():
            low = path.lower()
            base = low.rsplit("/", 1)[-1]
            if not q:
                score = 3
            elif base.startswith(q):
                score = 0
            elif q in base:
                score = 1
            elif q in low:
                score = 2
            else:
                continue
            scored.append((score, len(path), path))
        return [p for _, _, p in sorted(scored)[:n]]


class CodeMitraCompleter(Completer):
    """`/` commands with a description; `@` file paths from the workspace. `/` alone shows the `top` commands first;
    letters match the start of a name, then any part of it, then a word of the description ("/colour" finds /theme)."""

    def __init__(self, commands: list[tuple[str, str]], files: FileIndex | None, top: tuple = ()) -> None:
        self.commands, self.files, self.top = commands, files, top

    def _ranked(self, text: str) -> list[tuple[int, str, str, str]]:
        """(rank, word, name, description), best first; each command word once."""
        typed, found, seen = text[1:].lower(), [], set()
        for name, desc in self.commands:
            # E-240: insert the command word only; "/kaggle [start|stop|…]" or "/role [name]" went in literally
            for word in re.findall(r"/[\w-]+", name):
                if word in seen:
                    continue
                if word[1:].startswith(typed):
                    rank = 0 if typed or name in self.top or not self.top else 1
                elif len(typed) >= 2 and typed in word:
                    rank = 2
                elif len(typed) >= 3 and re.search(r"\b" + re.escape(typed), desc.lower()):
                    rank = 3
                else:
                    continue
                seen.add(word)
                found.append((rank, word, name, desc))
        return sorted(found, key=lambda f: f[0])

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor
        if text.startswith("/") and " " not in text and "\n" not in text:
            for _, word, name, desc in self._ranked(text):
                takes_args = bool(re.match(re.escape(word) + r" +[\[<\w]", name))  # "/role [name]"
                yield Completion(word + (" " if takes_args else ""), start_position=-len(text),
                                 display=name if " · " not in name else word, display_meta=desc)
            return
        m = re.search(r"(?:^|\s)@([^\s@]*)$", text)
        if m and self.files is not None:
            query = m.group(1)
            for path in self.files.search(query):
                yield Completion("@" + path, start_position=-len(query) - 1, display=path)


# ── Windows: tell shift+enter apart from enter ───────────────────────────────

def make_input():
    """On Windows, read raw key events so shift+enter and ctrl+backspace can be told apart.

    Windows Terminal sends the same byte for enter and shift+enter in VT mode; the console's own key events carry the
    shift state. Returns None (prompt_toolkit's default input) elsewhere or when there is no real console.
    """
    if sys.platform != "win32":
        return None
    try:
        from prompt_toolkit.input.win32 import ConsoleInputReader, Win32Input
        from prompt_toolkit.key_binding.key_processor import KeyPress

        class _Reader(ConsoleInputReader):
            def _event_to_key_presses(self, ev):
                presses = super()._event_to_key_presses(ev)
                state = ev.ControlKeyState
                ctrl = state & (self.LEFT_CTRL_PRESSED | self.RIGHT_CTRL_PRESSED)
                if state & self.SHIFT_PRESSED and len(presses) == 1 and presses[0].key == Keys.ControlM:
                    return [KeyPress(Keys.Escape, ""), presses[0]]      # shift+enter = alt+enter = new line
                if ctrl and ev.VirtualKeyCode == 0x08:                    # ctrl+backspace = delete a word
                    return [KeyPress(Keys.ControlW, "")]
                return presses

        inp = Win32Input()
        inp.console_input_reader = _Reader()
        inp._use_virtual_terminal_input = False
        return inp
    except Exception:
        return None


# ── paste folding ────────────────────────────────────────────────────────────

def fold_paste(state: UiState, text: str) -> str:
    """Text to insert for a paste: the paste itself, or a short placeholder when it is long."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.count("\n") + 1
    if lines < PASTE_FOLD_LINES and len(text) < PASTE_FOLD_CHARS:
        return text
    n = len(state.pastes) + 1
    state.pastes[n] = text
    return f"[pasted text #{n}: {lines} lines]"


def expand_pastes(state: UiState, text: str) -> str:
    return _PASTE_TOKEN.sub(lambda m: state.pastes.get(int(m.group(1)), m.group(0)), text)


# ── the input box ────────────────────────────────────────────────────────────

def history_path(workspace: str) -> pathlib.Path:
    home = pathlib.Path(os.environ.get("CODEMITRA_HOME") or pathlib.Path.home() / ".codemitra")
    key = hashlib.sha1(str(pathlib.Path(workspace).resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return home / "history" / f"{key}.txt"


def make_key_bindings(state: UiState, *, print_folded: Callable[[], None] | None = None) -> KeyBindings:
    kb = KeyBindings()

    @kb.add("enter")
    def _(event):
        buf = event.current_buffer
        if buf.complete_state and buf.complete_state.current_completion:
            buf.apply_completion(buf.complete_state.current_completion)
            return
        buf.validate_and_handle()

    @kb.add("escape", "enter")   # alt+enter, and shift+enter via make_input()
    @kb.add("escape", "c-j")     # ctrl+enter on Windows
    @kb.add("c-j")
    def _(event):
        event.current_buffer.insert_text("\n")

    @kb.add("escape", "escape")
    def _(event):
        if not event.current_buffer.text:  # D-113: nothing to clear: go back to an earlier message
            event.app.exit(result="/rewind")
            return
        event.current_buffer.reset()
        state.say("input cleared")

    @Condition
    def _suggesting():
        return bool(state.suggestion) and not get_app().current_buffer.text

    @kb.add("tab", filter=_suggesting)
    @kb.add("right", filter=_suggesting)
    def _(event):
        event.current_buffer.insert_text(state.suggestion)

    @kb.add("c-c")
    def _(event):
        buf = event.current_buffer
        if buf.text:
            buf.reset()
            return
        now = time.monotonic()
        if now - state.last_ctrl_c < 2.0:
            event.app.exit(exception=EOFError())
            return
        state.last_ctrl_c = now
        state.say("press ctrl+c again to quit", 2.0)

    @kb.add("s-tab")
    def _(event):
        state.mode = next_mode(state.mode)
        state.say(f"mode: {mode_label(state.mode)}")

    @kb.add("c-o")
    def _(event):
        if not state.folded.text:
            state.say("nothing folded yet")
            return
        if print_folded is not None:
            from prompt_toolkit.application import run_in_terminal
            run_in_terminal(print_folded)

    @kb.add("c-l")
    def _(event):
        from prompt_toolkit.application import run_in_terminal

        out = event.app.output

        def wipe() -> None:  # the box and the next text start at the bottom again
            out.erase_screen()
            out.cursor_goto(0, 0)
            out.write_raw("\n" * max(0, out.get_size().rows - 1))
            out.flush()
        run_in_terminal(wipe)

    @kb.add("c-left")
    def _(event):
        get_by_name("backward-word").call(event)

    @kb.add("c-right")
    def _(event):
        get_by_name("forward-word").call(event)

    @kb.add("c-g")
    def _(event):
        event.current_buffer.open_in_editor()

    @kb.add(Keys.BracketedPaste)
    def _(event):
        event.current_buffer.insert_text(fold_paste(state, event.data))

    # D-079: `+` / `-` rates the last answer. E-239: it is a rating only as the whole message (`-` then Enter, see
    # `rating`); one key used to exit at once, so a message starting with "-" or "+" lost its first key
    return kb


def rating(state: UiState, text: str) -> str:
    """RATE_GOOD / RATE_BAD when `text` is just `+` / `-` right after an answer; else `text` as typed."""
    if state.can_rate and text.strip() in ("+", "-"):
        state.can_rate = False
        return RATE_GOOD if text.strip() == "+" else RATE_BAD
    return text


def placeholder(state: UiState) -> list[tuple[str, str]]:
    """The empty box: the suggested next message, or what you can type."""
    if state.suggestion:
        return [("class:placeholder", state.suggestion), ("class:placeholder.key", "   tab")]
    return [("class:placeholder", "ask, or say what to change  ·  / commands  ·  @ files  ·  ? keys")]


def keep_together(session: PromptSession) -> None:
    """The input and the status line together on the window's last rows (D-116; E-048 / E-329: prompt_toolkit put the
    gap between them). The blank part is above the input, and the menus open over it, so the box never moves."""
    from prompt_toolkit.layout.containers import Float, FloatContainer, HSplit, Window
    from prompt_toolkit.layout.dimension import Dimension
    from prompt_toolkit.layout.layout import walk

    layout = session.layout
    inner = next((c for c in walk(layout.container) if isinstance(c, FloatContainer)), None)
    if inner is None:  # another version of the library: its own layout stays
        return
    typed = layout.current_window
    typed.dont_extend_height = Condition(lambda: True)

    def found() -> int:
        state = session.default_buffer.complete_state
        return len(state.completions) if state else 0

    def last(window, default: int) -> int:
        return window.render_info.window_height if window.render_info else default
    # with little space left the window scrolls up for the menu
    blank = Window(height=lambda: Dimension(min=0, preferred=min(found(), MENU_ROWS)))

    class Menu(Float):
        """Over the blank part: its last row is right above the rule, however many lines you typed."""
        bottom = property(lambda self: last(typed, 1) + 1, lambda self, value: None)

    inner.content = HSplit([blank, inner.content])
    if inner.floats:
        inner.floats[0] = Menu(content=inner.floats[0].content, xcursor=True, transparent=True,
                               height=lambda: max(1, min(found(), 16, max(MENU_ROWS, last(blank, 0)))))


MENU_ROWS = 8


class InputBox:
    def __init__(
        self,
        *,
        workspace: str,
        commands: list[tuple[str, str]],
        state: UiState,
        message: Callable,
        toolbar: Callable,
        print_folded: Callable[[], None] | None = None,
        history_file: pathlib.Path | None = None,
        input=None,
        output=None,
        top: tuple = (),
    ) -> None:
        self.state = state
        history = InMemoryHistory()
        path = history_file if history_file is not None else history_path(workspace)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            history = FileHistory(str(path))
        except OSError:
            pass
        kwargs = {}
        inp = input if input is not None else make_input()
        if inp is not None:
            kwargs["input"] = inp
        if output is not None:
            kwargs["output"] = output
        self.session = PromptSession(
            message=message,
            multiline=True,
            prompt_continuation=lambda width, line_number, wrap_count: "  ",
            history=history,
            completer=CodeMitraCompleter(commands, FileIndex(workspace), top),
            complete_while_typing=True,
            reserve_space_for_menu=0,  # no empty block under the input; the menu still opens (E-047)
            key_bindings=make_key_bindings(state, print_folded=print_folded),
            style=DynamicStyle(prompt_style),  # /theme changes it in a running chat
            placeholder=lambda: placeholder(state),
            bottom_toolbar=toolbar,
            refresh_interval=0.5,
            **kwargs,
        )
        # D-115: the box goes when you press Enter and the chat prints your message, whole words per line
        self.session.app.erase_when_done = True
        self.shown = ""
        bottom.clean_resize(self.session.app)
        keep_together(self.session)

    def remember(self, text: str) -> None:
        """A message sent while CodeMitra worked goes into the ↑ history like any other."""
        self.session.history.append_string(text)

    def prompt(self, default: str = "") -> str:
        """The next message, with folded pastes expanded. Raises EOFError when the user quits."""
        self.shown = ""
        bottom.settle()
        typed = self.session.prompt(default=default)
        self.shown = typed.strip()  # a long paste stays folded on the screen
        text = rating(self.state, typed)
        if text in (RATE_GOOD, RATE_BAD):
            return text
        out = expand_pastes(self.state, text)
        self.state.pastes.clear()
        return out
