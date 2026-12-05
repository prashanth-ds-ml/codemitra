"""D-100: `/try` ("run it", "open the app"): start the project the way it starts, watch it for a few seconds, and say
what happened. Code only, no model call.

Why (live 2026-12-05, mitra-try): the calculator GUI was changed and called fixed four times; each time the user ran
it and pasted the error. Starting it is the check that was missing.

- How it starts is read from the project, never guessed by the model: a Streamlit file, main.py / app.py / run.py /
  gui.py / __main__.py, a package's __main__, package.json's dev / start script, else index.html in the browser.
- It runs in the project's own Python, its output to a log file. If it ends in the watch window, its exit and output are
  the answer; if it is still running (a window, a server), it stays open for you and the answer says so, with the log.
- A traceback in the output is offered to the debug flow (the caller asks you).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

WATCH_S = 8.0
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


def watch(start: Start, root: Path, log: Path, seconds: float = WATCH_S, opener=None) -> Watched:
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
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds and proc.poll() is None:
        time.sleep(0.2)
    code = proc.poll()
    if code is not None:
        out.close()
    text = log.read_text(encoding="utf-8", errors="replace")
    tail = "\n".join(text.strip().splitlines()[-25:])
    tb = last_traceback(text)
    if code is None:
        urls = _URL.findall(text)
        msg = (f"`{start.label}` is running (pid {proc.pid}) and stays open for you"
               + (f": {urls[-1]}" if urls else "") + f". No error in its first {seconds:.0f} s."
               if not tb else f"`{start.label}` is running (pid {proc.pid}) but printed an error:")
        url = urls[-1].replace("0.0.0.0", "127.0.0.1") if urls else ""
        return Watched("running", msg + f" Its output goes to `{log}`.", tail, str(log), tb, url)
    if code == 0 and not tb:
        return Watched("exited", f"`{start.label}` ran and ended normally (exit 0).", tail, str(log))
    return Watched("crashed", f"`{start.label}` failed (exit {code}):", tail, str(log), tb)


@dataclass
class Running:
    """E-219: an app `/try` left running; its later errors (a Tkinter callback after a click) go to its log."""
    log: Path
    label: str
    seen: int = 0   # bytes of the log already shown to the user


def follow(w: Watched, label: str) -> Running | None:
    if w.state != "running" or not w.log:
        return None
    log = Path(w.log)
    return Running(log, label, log.stat().st_size if log.is_file() else 0)


def new_traceback(run: Running) -> str:
    """The last traceback the app wrote since the log was last read ('' = none); everything so far counts as seen."""
    try:
        data = run.log.read_bytes()
    except OSError:
        return ""
    new, run.seen = data[run.seen:], len(data)
    return last_traceback(new.decode("utf-8", errors="replace"))
