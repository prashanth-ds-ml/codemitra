"""Keys while CodeMitra works (D-035, D-113): what you type is shown, Enter lines it up as your next message.

    esc         stop; a message you lined up is then sent
    enter       line up what you typed (it is sent when the turn ends)
    backspace   delete; ↑ takes the last lined-up message back to edit it

Windows only (msvcrt); elsewhere the watcher does nothing and ctrl+c still stops the model.
"""
from __future__ import annotations

import sys
import threading
import time


class TypeAhead:
    """What you typed while CodeMitra worked: the line being typed and the messages lined up with Enter."""

    def __init__(self) -> None:
        self.text = ""
        self.queue: list[str] = []
        self.stop_asked = False      # esc pressed while nothing was listening for it (a tool was running)
        self._lock = threading.Lock()

    def key(self, ch: str, more: bool = False) -> None:
        """One printable key, backspace or Enter. `more`: other keys are already waiting behind it, so an Enter is a
        line break in pasted text, not "send" (a pasted traceback is one message, not twenty)."""
        with self._lock:
            if ch == "\x08":
                self.text = self.text[:-1]
            elif ch == "\t":
                self.text += "    "
            elif ch == "\n" or (ch == "\r" and more):
                self.text += "\n"
            elif ch == "\r":
                if self.text.strip():
                    self.queue.append(self.text.strip())
                self.text = ""
            elif ch.isprintable():
                self.text += ch

    def take_back(self) -> None:
        """↑: the last lined-up message goes back to the line being typed."""
        with self._lock:
            if self.queue and not self.text:
                self.text = self.queue.pop()

    def next(self) -> str:
        """The next lined-up message, '' when there is none."""
        with self._lock:
            return self.queue.pop(0) if self.queue else ""

    def take_text(self) -> str:
        """The unfinished line, for the input box."""
        with self._lock:
            text, self.text = self.text, ""
            return text

    def take_all(self) -> str:
        """Everything (lined up and unfinished) as one text: after ctrl+c or an error nothing is sent by itself."""
        with self._lock:
            text = "\n".join([*self.queue, *([self.text] if self.text else [])])
            self.queue, self.text = [], ""
            return text

    def __bool__(self) -> bool:
        return bool(self.text or self.queue)


def _console_keys():
    if sys.platform != "win32" or not _is_console():
        return None, None
    import msvcrt
    return msvcrt.getwch, msvcrt.kbhit


def can_read() -> bool:
    """What you type while CodeMitra works can be read here (a Windows console)."""
    return _console_keys()[0] is not None


def read_pending(store: TypeAhead, getch, kbhit, on_esc=None) -> None:
    """Read every key waiting in the console into `store`, without waiting for more."""
    while kbhit():
        ch = getch()
        if ch in ("\x00", "\xe0"):      # arrow / function key: a second code follows
            if getch() == "H":
                store.take_back()
        elif ch == "\x1b":
            if on_esc is not None:
                on_esc()
            else:
                store.stop_asked = True
        else:
            store.key(ch, more=ch == "\r" and bool(kbhit()))


# the session's store: the chat sets it, and every question reads the waiting keys into it before it opens
_current: TypeAhead | None = None


def use(store: TypeAhead | None) -> None:
    global _current
    _current = store


def current() -> TypeAhead | None:
    return _current


def drain(getch=None, kbhit=None) -> None:
    """Before a question opens: keys typed before you could see it are text for the next message, never an answer
    (a waiting Enter approved the next command)."""
    if getch is None:
        getch, kbhit = _console_keys()
    if getch is None:
        return
    try:
        read_pending(_current if _current is not None else TypeAhead(), getch, kbhit)
    except Exception:  # noqa: BLE001 - a console that cannot be read never stops the question
        pass


class KeyWatcher:
    """Context manager: reads the console while CodeMitra works. `stop` is set when esc is pressed (and `on_esc`
    called); everything else goes to `store`."""

    def __init__(self, store: TypeAhead | None = None, *, on_esc=None, late_stop: bool = True,
                 poll: float = 0.05, getch=None, kbhit=None) -> None:
        self.stop = threading.Event()
        self.store = store if store is not None else TypeAhead()
        self._on_esc = on_esc
        self._late_stop = late_stop  # an esc pressed while a tool ran stops this
        self._poll = poll
        self._done = threading.Event()
        self._thread: threading.Thread | None = None
        if getch is None and sys.platform == "win32":
            import msvcrt
            getch, kbhit = msvcrt.getwch, msvcrt.kbhit
        self._getch, self._kbhit = getch, kbhit

    def _esc(self) -> None:
        first = not self.stop.is_set()
        self.stop.set()
        if first and self._on_esc is not None:
            self._on_esc()

    def _run(self) -> None:
        while not self._done.is_set():
            try:
                read_pending(self.store, self._getch, self._kbhit, self._esc)
            except Exception:
                return
            time.sleep(self._poll)

    def __enter__(self) -> "KeyWatcher":
        if self._late_stop and self.store.stop_asked:
            self.store.stop_asked = False
            self.stop.set()
        if self._getch is not None and self._kbhit is not None and sys.stdin is not None and _is_console():
            self._thread = threading.Thread(target=self._run, name="codemitra-keys", daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._done.set()
        if self._thread is not None:
            self._thread.join(timeout=1)


def _is_console() -> bool:
    try:
        return sys.stdin.isatty()
    except Exception:
        return False


def one_key(allowed: str, timeout: float = 20.0, getch=None, kbhit=None) -> str:
    """D-079: wait for one key in `allowed` (Enter, esc or any other key skips; nothing after `timeout` s skips).
    Returns the key, or '' when skipped or when this is not an interactive Windows console."""
    if getch is None:
        if sys.platform != "win32" or not _is_console():
            return ""
        import msvcrt
        getch, kbhit = msvcrt.getwch, msvcrt.kbhit
        drain(getch, kbhit)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if kbhit():
            ch = getch()
            if ch in ("\x00", "\xe0"):
                getch()
                return ""
            return ch if ch in allowed else ""
        time.sleep(0.05)
    return ""
