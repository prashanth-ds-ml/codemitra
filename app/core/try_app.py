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


def _python(root: Path) -> str:
    from app.core import tools as T
    return T.project_python(root)


def entry(root: Path) -> Start | None:
    root = Path(root)
    pys = [p for p in sorted(root.glob("*.py"))]
    for p in pys:
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:4000]
        except OSError:
            continue
        if re.search(r"^\s*(import streamlit|from streamlit)", head, re.M):
            return Start([_python(root), "-m", "streamlit", "run", p.name, "--server.headless", "true"],
                         f"streamlit run {p.name}")
    for name in PY_ENTRIES:
        if (root / name).is_file():
            return Start([_python(root), name], f"python {name}")
    for sub in sorted(d for d in root.iterdir() if d.is_dir() and d.name not in SKIP):
        if (sub / "__main__.py").is_file():
            return Start([_python(root), "-m", sub.name], f"python -m {sub.name}")
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            scripts = json.loads(pkg.read_text(encoding="utf-8")).get("scripts") or {}
        except ValueError:
            scripts = {}
        for s in ("dev", "start"):
            if s in scripts:
                npm = "npm.cmd" if os.name == "nt" else "npm"
                return Start([npm, "run", s], f"npm run {s}")
    if (root / "index.html").is_file():
        return Start([], "open index.html", page=str(root / "index.html"))
    return None


def last_traceback(text: str) -> str:
    i = text.rfind("Traceback (most recent call last)")
    return text[i:].strip()[-3000:] if i >= 0 else ""


def watch(start: Start, root: Path, log: Path, seconds: float = WATCH_S, opener=None) -> Watched:
    if not start.args:
        import webbrowser
        (opener or webbrowser.open)(Path(start.page).as_uri())
        return Watched("opened", f"Opened `{Path(start.page).name}` in your browser.")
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
        return Watched("running", msg + f" Its output goes to `{log}`.", tail, str(log), tb)
    if code == 0 and not tb:
        return Watched("exited", f"`{start.label}` ran and ended normally (exit 0).", tail, str(log))
    return Watched("crashed", f"`{start.label}` failed (exit {code}):", tail, str(log), tb)
