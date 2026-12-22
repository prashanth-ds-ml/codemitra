"""D-100: `/try` ("run it", "open the app"): start the project the way it starts, watch it for a few seconds, and say
what happened. Code only, no model call.

Why (live 2026-12-05, mitra-try): the calculator GUI was changed and called fixed four times; each time the user ran
it and pasted the error. Starting it is the check that was missing.

- How it starts is read from the project, never guessed by the model: a Streamlit file, main.py / app.py / run.py /
  gui.py / __main__.py, a package's __main__, package.json's dev / start script, else index.html in the browser.
- It runs in the project's own Python, its output to a log file. If it ends in the watch window, its exit and output are
  the answer; if it is still running (a window, a server), it stays open for you and the answer says so, with the log.
- A traceback in the output is offered to the debug flow (the caller asks you).

W6 (D-111, docs/WORKFLOWS.md "Workflow 4: Run"): a start you tell it is remembered in `.codemitra/project.json`
with the last command run (extra arguments too); a server is watched until it says it is ready (or its URL answers),
up to 30 s; an app left running can be stopped when the chat ends; a window app gets "does it look right?".
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

WATCH_S = 8.0          # a script: watched this long
SERVER_WATCH_S = 30.0  # a server: until it says it is ready (or its URL answers), at most this long
STOP_TIMEOUT_S = 15
URL_AFTER_READY_S = 4.0  # a server's address printed just after its ready line
PY_ENTRIES = ("main.py", "app.py", "run.py", "gui.py", "__main__.py")
_URL = re.compile(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0)(?::\d+)?[^\s'\"]*")
SKIP = {".venv", "venv", "env", "node_modules", ".git", "tests", "test", "__pycache__", ".codemitra"}


@dataclass
class Start:
    args: list[str]      # the command; [] = open `page` in the browser
    label: str           # what it is, as the user would type it
    page: str = ""


@dataclass
class Watched:
    state: str           # "running" | "exited" | "crashed" | "opened" | "no_entry" | "error"
    text: str            # the answer
    output: str = ""     # the output tail
    log: str = ""
    traceback: str = ""  # the last traceback in the output, for the debug flow
    url: str = ""        # E-220: the page to check (a local server it printed, or the opened file)
    proc: object = None  # W6: the still-running process, so the chat can stop it when you leave
    ready: str = ""      # W6: a server's ready line, or "url" when its address answered


def _python(root: Path) -> str:
    from app.core import tools as T
    return T.project_python(root)


_MAIN_GUARD = re.compile(r"^if __name__ == ['\"]__main__['\"]\s*:", re.M)
TOOL_DIRS = {"scripts", "tools", "docs", "bench", "examples", "dist", "build"}  # helpers, not the app
MAX_SCRIPTS = 3  # more top-level scripts than this = exercises or tools, not one app (coding_test: 9)


def _text(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _script(p: Path) -> bool:
    return not p.name.startswith(("test_", "conftest", "setup")) and bool(_MAIN_GUARD.search(_text(p)))


def entries(root: Path) -> list[Start]:
    """Every way the project starts, most likely first (E-218: also a script named after its folder, a script with a
    `__main__` block, and one folder down: `gui/calculator_gui.py`, `html/app.py`)."""
    root = Path(root)
    found: list[Start] = []

    def add(s: Start) -> None:
        if not any(x.label == s.label for x in found):
            found.append(s)

    pys = sorted(root.glob("*.py"))
    for p in pys:
        if re.search(r"^\s*(import streamlit|from streamlit)", _text(p)[:4000], re.M):
            add(Start([_python(root), "-m", "streamlit", "run", p.name, "--server.headless", "true"],
                      f"streamlit run {p.name}"))
    for name in PY_ENTRIES:
        if (root / name).is_file():
            add(Start([_python(root), name], f"python {name}"))
    own = root / (root.name.replace("-", "_").lower() + ".py")
    if own.is_file() and _script(own):
        add(Start([_python(root), own.name], f"python {own.name}"))
    scripts = [p for p in pys if _script(p)]
    if len(scripts) <= MAX_SCRIPTS:
        for p in scripts:
            add(Start([_python(root), p.name], f"python {p.name}"))
    subs = sorted(d for d in root.iterdir() if d.is_dir() and d.name not in SKIP | TOOL_DIRS and not d.name.startswith("."))
    for sub in subs:
        if (sub / "__main__.py").is_file():
            add(Start([_python(root), "-m", sub.name], f"python -m {sub.name}"))
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            npm_scripts = json.loads(pkg.read_text(encoding="utf-8")).get("scripts") or {}
        except ValueError:
            npm_scripts = {}
        for s in ("dev", "start"):
            if s in npm_scripts:
                npm = "npm.cmd" if os.name == "nt" else "npm"
                add(Start([npm, "run", s], f"npm run {s}"))
                break
    for sub in subs:
        inner = [sub / n for n in PY_ENTRIES if (sub / n).is_file() and _script(sub / n)] or \
            [p for p in sorted(sub.glob("*.py")) if _script(p)]
        if len(inner) <= MAX_SCRIPTS:
            for p in inner:
                rel = f"{sub.name}/{p.name}"
                add(Start([_python(root), rel], f"python {rel}"))
    if (root / "index.html").is_file():
        add(Start([], "open index.html", page=str(root / "index.html")))
    return found


def entry(root: Path) -> Start | None:
    found = entries(root)
    return found[0] if found else None


def last_traceback(text: str) -> str:
    i = text.rfind("Traceback (most recent call last)")
    return text[i:].strip()[-3000:] if i >= 0 else ""


_READY = re.compile(r"You can now view|Local URL:|Uvicorn running on|Application startup complete|Running on "
                    r"https?://|Serving HTTP on|Listening on|ready in \d|ready - started|compiled successfully|"
                    r"Local:\s+https?://|Server started|Started server", re.I)


def _url_up(url: str, timeout: float = 1.0) -> bool:
    """Any HTTP answer (even a 404 or a 500) means the server is up."""
    try:
        with urllib.request.urlopen(url.replace("0.0.0.0", "127.0.0.1"), timeout=timeout):  # noqa: S310 - localhost
            return True
    except urllib.error.HTTPError:
        return True
    except (OSError, ValueError):
        return False


def watch(start: Start, root: Path, log: Path, seconds: float = WATCH_S, opener=None, server: bool = False) -> Watched:
    if not start.args:
        import webbrowser
        (opener or webbrowser.open)(Path(start.page).as_uri())
        return Watched("opened", f"Opened `{Path(start.page).name}` in your browser.", url=Path(start.page).as_uri())
    log.parent.mkdir(parents=True, exist_ok=True)
    from app.core.scrub import child_env
    env = child_env(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    out = open(log, "w", encoding="utf-8", errors="replace")  # noqa: SIM115 - the app keeps writing after we return
    try:
        proc = subprocess.Popen(start.args, cwd=root, stdout=out, stderr=subprocess.STDOUT, env=env,
                                creationflags=flags, start_new_session=os.name != "nt")
    except OSError as exc:
        out.close()
        return Watched("error", f"Could not start `{start.label}`: {exc}", log=str(log))
    try:
        ready, waited = _wait(proc, log, seconds, server)
    except BaseException:  # E-305: Ctrl+C while watching: nobody would know about the app any more, so it ends too
        from app.core import proc as P
        P.kill_tree(proc)
        out.close()
        raise
    code = proc.poll()
    if code is not None:
        out.close()
    text = log.read_text(encoding="utf-8", errors="replace")
    tail = "\n".join(text.strip().splitlines()[-25:])
    tb = last_traceback(text)
    if code is None:
        urls = _URL.findall(text)
        if tb:
            msg = f"`{start.label}` is running (pid {proc.pid}) but printed an error:"
        elif server and ready:
            msg = (f"`{start.label}` is running (pid {proc.pid}) and ready after {waited:.0f} s"
                   + (f": {urls[-1]}" if urls else "") + ".")
        elif server:
            msg = (f"`{start.label}` is running (pid {proc.pid}) but did not say it is ready in {seconds:.0f} s"
                   + (f" ({urls[-1]} did not answer)" if urls else "") + ".")
        else:
            msg = (f"`{start.label}` is running (pid {proc.pid}) and stays open for you"
                   + (f": {urls[-1]}" if urls else "") + f". No error in its first {seconds:.0f} s.")
        url = urls[-1].replace("0.0.0.0", "127.0.0.1") if urls else ""
        return Watched("running", msg + f" Its output goes to `{log}`.", tail, str(log), tb, url, proc, ready)
    if code == 0 and not tb:
        return Watched("exited", f"`{start.label}` ran and ended normally (exit 0).", tail, str(log))
    return Watched("crashed", f"`{start.label}` failed (exit {code}):", tail, str(log), tb)


def _wait(proc, log: Path, seconds: float, server: bool) -> tuple[str, float]:
    """Watch the app for `seconds`, or until it ends or (a server) is ready: (the ready line or "url", seconds)."""
    t0 = time.monotonic()
    ready = ""
    next_url_try = 0.0
    while time.monotonic() - t0 < seconds and proc.poll() is None:
        time.sleep(0.2)
        if not server:
            continue
        # W6: a server is watched until it says it is ready, or the address it printed answers
        text = log.read_text(encoding="utf-8", errors="replace")
        m = _READY.search(text)
        if m:
            ready = m.group(0)
            # its URL often comes a moment after the ready line (Streamlit: "Uvicorn server started", then the URL)
            until = min(t0 + seconds, time.monotonic() + URL_AFTER_READY_S)
            while time.monotonic() < until and proc.poll() is None and \
                    not _URL.search(log.read_text(encoding="utf-8", errors="replace")[m.start():]):
                time.sleep(0.2)
            break
        urls = _URL.findall(text)
        if urls and time.monotonic() >= next_url_try:
            next_url_try = time.monotonic() + 1.0
            if _url_up(urls[-1]):
                ready = "url"
                break
    return ready, time.monotonic() - t0


@dataclass
class Running:
    """E-219: an app `/try` left running; its later errors (a Tkinter callback after a click) go to its log."""
    log: Path
    label: str
    seen: int = 0   # bytes of the log already shown to the user
    proc: object = None  # W6: the process, to ask "still running. Stop it?" when the chat ends
    name: str = ""       # W6: what the question calls it ("game.py")

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> bool:
        """Stop the app and everything it started (a server's workers). True when it is gone."""
        if not self.alive():
            return True
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True,
                               timeout=STOP_TIMEOUT_S)
            else:
                import signal
                os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
            self.proc.wait(timeout=STOP_TIMEOUT_S)
        except (OSError, subprocess.SubprocessError):
            try:
                self.proc.kill()
                self.proc.wait(timeout=STOP_TIMEOUT_S)
            except (OSError, subprocess.SubprocessError):
                pass
        return not self.alive()


def did_not_start(w: Watched) -> bool:
    """The command itself was wrong (no such program, no such file), not the app."""
    return w.state == "error" or (w.state == "crashed" and not w.traceback and "can't open file" in w.output)


def follow(w: Watched, label: str, name: str = "") -> Running | None:
    if w.state != "running" or not w.log:
        return None
    log = Path(w.log)
    return Running(log, label, log.stat().st_size if log.is_file() else 0, w.proc, name or label)


def new_traceback(run: Running) -> str:
    """The last traceback the app wrote since the log was last read ('' = none); everything so far counts as seen."""
    try:
        data = run.log.read_bytes()
    except OSError:
        return ""
    new, run.seen = data[run.seen:], len(data)
    return last_traceback(new.decode("utf-8", errors="replace"))


# ── W6 (D-111): the project's own start command, the last run, servers and window apps ─────────────────────────────

PROJECT_FILE = Path(".codemitra") / "project.json"


def load_project(root: Path) -> dict:
    """`.codemitra/project.json`: `start` (the command you told /try) and `last` (the last run: start + arguments)."""
    try:
        data = json.loads((Path(root) / PROJECT_FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_project(root: Path, **fields) -> Path:
    p = Path(root) / PROJECT_FILE
    data = {k: v for k, v in {**load_project(root), **fields}.items() if v is not None}  # None = forget it
    from app.core.runlog import ignore_private
    ignore_private(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def split_args(text: str) -> list[str]:
    try:
        parts = shlex.split(text or "", posix=os.name != "nt")
    except ValueError:
        parts = (text or "").split()
    return [p[1:-1] if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'" else p for p in parts]


def from_command(command: str, root: Path) -> Start:
    """A start command you typed ("python my_app.py", "streamlit run dash.py", "my_app.py") in the project's Python."""
    parts = split_args(command)
    if not parts:
        return Start([], command)
    first = parts[0].lower()
    if first in ("python", "python3", "py", "python.exe"):
        parts[0] = _python(root)
    elif first in ("streamlit", "uvicorn", "flask", "gunicorn"):
        parts = [_python(root), "-m", *parts]
    elif first.endswith(".py"):
        parts = [_python(root), *parts]
    elif first == "npm" and os.name == "nt":
        parts[0] = "npm.cmd"
    return Start(parts, command.strip())


def with_args(start: Start, args: list[str]) -> Start:
    """W6: extra arguments (`/try data.csv`, "run it with data.csv"); Streamlit takes the script's after `--`."""
    if not args or not start.args:
        return start
    extra = (["--"] if "streamlit" in start.args and "--" not in start.args else []) + list(args)
    return Start(start.args + extra, f"{start.label} {' '.join(args)}", start.page)


_WITH = re.compile(r"^\s*(?:please\s+|pls\s+|now\s+|can you\s+)?(?:run|start|try|open)\s+(?:it|the app|the script|"
                   r"the program|this|that)\s+with\s+(.+?)\s*[.!]?\s*$", re.I)


_ARGUMENT = re.compile(r"""^(?:-|["'].*["']$|\d+$|.*[=\\/]|.*\.\w+$)""")  # -x, "a b", 5, a=b, a/b, data.csv


def args_request(text: str) -> str:
    """"run it with data.csv" -> "/try data.csv"; '' when the message is not that. Every word must look like an
    argument (or follow a `--name`): "try it with a larger font" is a change request, not `/try a larger font` (E-307)."""
    m = _WITH.match(text or "")
    if not m:
        return ""
    words = re.findall(r"\"[^\"]*\"|'[^']*'|\S+", m.group(1))
    if not all(_ARGUMENT.match(w) or (i and words[i - 1].startswith("-") and "=" not in words[i - 1])
               for i, w in enumerate(words)):
        return ""
    return f"/try {m.group(1).strip()}"


def entry_file(start: Start, root: Path) -> Path | None:
    """The Python file a start runs (`python game.py`, `python -m calc` -> calc/__main__.py), or None."""
    args = list(start.args)
    for i, a in enumerate(args):
        if a == "-m" and i + 1 < len(args) and args[i + 1] not in ("streamlit", "uvicorn", "flask", "gunicorn"):
            p = Path(root) / args[i + 1].replace(".", "/") / "__main__.py"
            return p if p.is_file() else None
        if a.endswith(".py") and (Path(root) / a).is_file():
            return Path(root) / a
    return None


_SERVER_CODE = re.compile(r"^\s*(?:import|from)\s+(?:flask|fastapi|uvicorn|aiohttp|django|http\.server|bottle|"
                          r"sanic|gradio)\b|\.serve_forever\(|uvicorn\.run\(", re.M)
_WINDOW_CODE = re.compile(r"^\s*(?:import|from)\s+(?:tkinter|Tkinter|pygame|PyQt5|PyQt6|PySide2|PySide6|wx|kivy|"
                          r"turtle|customtkinter|arcade|pyglet|pyray|raylib)\b", re.M)


def is_server(start: Start, root: Path) -> bool:
    """A server (Streamlit, uvicorn / flask / an http server, an npm dev or start script) is watched until ready."""
    words = " ".join(start.args).lower()
    if any(w in words for w in ("streamlit", "uvicorn", "flask", "gunicorn", "http.server")) or \
            start.label.startswith("npm run"):
        return True
    f = entry_file(start, root)
    return bool(f and _SERVER_CODE.search(_text(f)[:20000]))


def is_window_app(start: Start, root: Path) -> bool:
    """A program that opens a window (Tkinter, pygame, Qt, ...): its entry file or a module next to it imports one."""
    f = entry_file(start, root)
    if f is None or is_server(start, root):
        return False
    files = [f] + [p for p in sorted(f.parent.glob("*.py"))[:30] if p != f and not p.name.startswith(("test_", "conftest"))]
    return any(_WINDOW_CODE.search(_text(p)[:20000]) for p in files)
