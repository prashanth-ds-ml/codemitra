"""W6 Run (`/try`) and W7's new commands (`/new`, `/add`): code only, no model call (D-111, docs/WORKFLOWS.md).

The chat (app/main.py) gives each command an `Asker` (its menus and input line, or none when nobody is there) and a
`record` function (the chat record's row writer). Unattended (no terminal): nothing is asked, every y/n is "no", and
"does it look right?" is recorded as "not checked".
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from app.core import libs
from app.core import try_app as TA

GIT_TIMEOUT_S = 30
TEST_TIMEOUT_S = 120


@dataclass
class Asker:
    interactive: bool
    yes_no: Callable[[str, bool], bool] | None = None          # (question, default) -> answer
    text: Callable[[str], str] | None = None                   # a typed answer ('' = Enter)
    pick: Callable[[str, list[tuple[str, str]], str], str | None] | None = None

    def yn(self, question: str, default: bool = False) -> bool:
        """y/n; unattended it is never asked and is "no"."""
        if not self.interactive or self.yes_no is None:
            return False
        return bool(self.yes_no(question, default))

    def ask(self, question: str) -> str:
        if not self.interactive or self.text is None:
            return ""
        try:
            return (self.text(question) or "").strip()
        except (EOFError, KeyboardInterrupt):
            return ""

    def choose(self, question: str, options: list[tuple[str, str]], default: str) -> str | None:
        if not self.interactive or self.pick is None:
            return default
        return self.pick(question, options, default)


def _noop(*a, **k) -> None:
    return None


# ── W6: /try ─────────────────────────────────────────────────────────────────────────────────────────────────────────

@dataclass
class TryResult:
    state: str = "no_entry"
    reply: str = ""
    label: str = ""
    running: TA.Running | None = None
    watched: TA.Watched | None = None
    page: object = None
    rows: list = field(default_factory=list)


def _log_path(root: Path, kind: str = "app") -> Path:
    return root / ".codemitra" / "runs" / f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}.log"


def cmd_try(workspace: Path, focus: str, arg_text: str, io: Asker, *, choice: dict, say: Callable[[str], None],
            line: Callable[[str], None] = _noop, record: Callable[..., None] = _noop,
            on_report: Callable[[TryResult], None] = _noop, debug: Callable[[str], bool] | None = None,
            offer_fix: bool = True, can_pick: bool = True, page_check: bool = True) -> TryResult:
    """Find how the project starts (or ask you once and remember it), start it with your arguments, watch it, say what
    happened; a missing library can be installed (y/n) and the app rerun once; a crash and a window app that looks
    wrong are offered to the debug flow."""
    workspace = Path(workspace)
    proj = workspace / focus if focus else workspace
    where = f" in `{focus}`" if focus else ""
    saved = TA.load_project(proj)
    starts = TA.entries(proj)
    if saved.get("start"):  # the command you told /try comes first
        mine = TA.from_command(saved["start"], proj)
        starts = [mine] + [s for s in starts if s.label != mine.label]
    if not starts:
        told = io.ask(f"I can't tell how this project{where} starts. How do you start it? (e.g. `python my_app.py`; "
                      "Enter skips)")
        record("try_start_asked", answer=told or "", by="user", source="user")
        if not told:
            say("I can't tell how this project starts (no main.py, app.py, a script with a `__main__` block, "
                "package.json script or index.html" + where + "). Tell me with `/try` in a terminal chat, or run it "
                "yourself with `! <command>`, e.g. `! python my_app.py`.")
            return TryResult()
        TA.save_project(proj, start=told)
        line(f"✓ remembered: this project starts with `{told}` (.codemitra/project.json)")
        starts = [TA.from_command(told, proj)]

    arg_text = (arg_text or "").strip()
    last = saved.get("last") if isinstance(saved.get("last"), dict) else {}
    key = str(proj)
    start = starts[0]
    if key in choice:  # E-218: the way you picked earlier in this session
        start = next((s for s in starts if s.label == choice[key]), start)
    elif last.get("start") and any(s.label == last["start"] for s in starts):  # W6: the last run, from any session
        start = next(s for s in starts if s.label == last["start"])
    elif len(starts) > 1 and can_pick and io.interactive:
        picked = io.choose("This project starts more than one way. Which one?",
                           [(s.label, s.label) for s in starts[:6]], starts[0].label)
        start = next((s for s in starts if s.label == picked), start)
        choice[key] = start.label
    if arg_text == "-":
        args: list[str] = []
    elif arg_text:
        args = TA.split_args(arg_text)
    else:
        args = list(last.get("args") or []) if last.get("start") == start.label else []
    base = start
    start = TA.with_args(base, args)
    if base.args:
        TA.save_project(proj, last={"start": base.label, "args": args, "command": start.label})

    server = TA.is_server(start, proj)
    window = TA.is_window_app(start, proj)

    def run_once() -> TA.Watched:
        line(f"▶ {start.label}" + (f"  (in {focus})" if focus else "")
             + ("  · a server: waiting until it is ready, up to 30 s" if server else ""))
        return TA.watch(start, proj, _log_path(workspace), seconds=TA.SERVER_WATCH_S if server else TA.WATCH_S,
                        server=server)

    w = run_once()
    note = ""
    if w.state == "crashed":  # W6 ready check: a library the project's .venv lacks
        from app.core.finish_gate import missing_module
        mod = missing_module(w.traceback or w.output, proj)
        if mod:
            lib = libs.pip_name(mod)
            if libs.venv_python(proj):
                said = io.yn(f"`{start.label}` needs `{lib}`, which is not installed in {proj.name}'s .venv. "
                             f"Install {lib}?", False)
                record("try_install_offer", lib=lib, answer="yes" if said else ("no" if io.interactive else
                                                                                  "not asked"), by="user", source="user")
                if said:
                    ok, out = libs.install(proj, [lib])
                    record("try_install", lib=lib, ok=ok, output=out[-400:])
                    if ok:
                        line(f"✓ installed {lib}; running it again")
                        w = run_once()
                    else:
                        note = f"\n\nInstalling `{lib}` failed:\n```\n{out[-800:]}\n```"
                else:
                    note = f"\n\n`{lib}` is not installed in the project's .venv: `/add {lib}` installs it."
            else:
                note = (f"\n\n`{lib}` is not installed and the project has no .venv: `/add {lib}` makes one and "
                        "installs it.")

    res = TryResult(w.state, w.text + (f"\n```\n{w.output}\n```" if w.output else "") + note, start.label, watched=w)
    entry = TA.entry_file(start, proj)
    res.running = TA.follow(w, start.label, entry.name if entry else start.label)
    if w.url and not w.traceback and page_check:  # E-220: a web page: what a person would see go wrong
        from app.core import page_check as page_mod
        line(f"◌ checking the page in a headless browser: {w.url}")
        res.page = page_mod.run(w.url, workspace / ".codemitra" / "runs" / f"page-{time.strftime('%Y%m%d-%H%M%S')}.png")
        res.reply += "\n\n" + res.page.text()
        if res.running is not None:  # loading the page can make the server fail (a 500 with a traceback)
            w.traceback = TA.new_traceback(res.running)
            if w.traceback:
                res.reply += "\n\nThe server printed an error while the page loaded:\n```\n" + \
                    "\n".join(w.traceback.splitlines()[-12:]) + "\n```"
    say(res.reply)
    on_report(res)
    if w.traceback:
        if offer_fix and debug is not None and io.yn("It printed an error. Fix it with the debug flow?", True):
            if not debug(f"Running `{start.label}` fails:\n{w.traceback}"):
                say("The debug flow does not fit this project: describe the error and I'll work on it.")
        return res
    if w.state == "running" and window:  # W6: only you can see a window
        if not io.interactive:
            record("looks_right", app=start.label, answer="not checked", by="harness")
            return res
        good = io.yn(f"Does `{start.label}` look right?", True)
        words = "" if good else io.ask("What looks wrong?")
        record("looks_right", app=start.label, answer="yes" if good else "no", note=words, by="user", source="user")
        if not good and offer_fix and debug is not None and \
                io.yn("Fix it with the debug flow? (your words are the bug report)", True):
            report = f"{words or 'It does not look right.'}\n\nRunning `{start.label}` (a window app), it looks wrong."
            if w.output:
                report += f"\nIts output so far:\n{w.output[-1500:]}"
            if not debug(report):
                say("The debug flow does not fit this project: describe what is wrong and I'll work on it.")
    return res


def stop_at_exit(running: TA.Running | None, io: Asker, record: Callable[..., None] = _noop,
                 line: Callable[[str], None] = _noop) -> str:
    """W6: an app /try started that still runs when the chat ends: "<name> is still running. Stop it? y/n"."""
    if running is None or not running.alive():
        return ""
    said = io.yn(f"{running.name} is still running. Stop it?", False)
    record("try_stop", app=running.label, answer="yes" if said else ("no" if io.interactive else "not asked"),
           by="user", source="user")
    if not said:
        return "kept"
    stopped = running.stop()
    line(f"{'✓ stopped' if stopped else '✗ could not stop'} {running.name}")
    return "stopped" if stopped else "failed"


# ── W7: /add <library> ───────────────────────────────────────────────────────────────────────────────────────────────

def cmd_add(workspace: Path, focus: str, name: str, io: Asker, *, record: Callable[..., None] = _noop,
            line: Callable[[str], None] = _noop) -> str:
    """Preview, y/n (default no), install with uv into the project's .venv, list it in pyproject.toml or
    requirements.txt."""
    name = (name or "").strip()
    if not name or not libs.valid_name(name):
        return "Usage: `/add <library>`, e.g. `/add pandas` or `/add \"pandas>=2\"`."
    proj = Path(workspace) / focus if focus else Path(workspace)
    deps = libs.dependency_file(proj)
    has_venv = bool(libs.venv_python(proj))
    preview = (f"Add `{name}` to {proj.name}'s .venv and {deps.name}"
               + ("" if deps.is_file() else " (new file)")
               + ("" if has_venv else "; the project has no .venv, so one is made first with `uv venv`") + ".")
    said = io.yn(preview + " Go?", False)
    record("add_library", lib=name, answer="yes" if said else ("no" if io.interactive else "not asked"),
           by="user", source="user")
    if not said:
        return preview + "\n\nNot added." + ("" if io.interactive else " (Nobody is here to approve an install.)")
    if not has_venv:
        ok, out = libs.create_venv(proj)
        if not ok:
            return f"Could not make the .venv: {out[-600:]}\n\nNext: install uv, then `/add {name}` again."
        line("✓ made .venv with uv")
    ok, out = libs.install(proj, [name])
    record("add_library_done", lib=name, ok=ok)
    if not ok:
        return (f"Installing `{name}` failed; nothing was listed in {deps.name}:\n```\n{out[-1200:]}\n```\n\n"
                "Next: check the name on pypi.org, or your network, then `/add` again.")
    path, changed = libs.record_dependency(proj, name)
    return (f"✓ `{name}` is installed in {proj.name}'s .venv"
            + (f" and listed in {path.name}." if changed else f"; {path.name} already lists it."))


# ── W7: /new <name> ──────────────────────────────────────────────────────────────────────────────────────────────────

KINDS = [("script", "Python script"), ("streamlit", "Streamlit app"), ("package", "Python package")]
_NEW_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{0,60}$")
GITIGNORE = ".venv/\n__pycache__/\n*.pyc\n.pytest_cache/\n.codemitra/\n.env\n"


def default_folder(workspace: Path, name: str) -> Path:
    """A sibling of the current project: next to it when the workspace is one project, inside it when it is a folder
    of projects (or a plain folder)."""
    from app.core import tools as T
    ws = Path(workspace)
    if T.is_multi_project(ws):
        return ws / name
    marks = (".git", "pyproject.toml", "setup.py", "requirements.txt", "package.json", "tests")
    return (ws.parent / name) if any((ws / m).exists() for m in marks) else ws / name


def _files(kind: str, name: str) -> dict[str, str]:
    mod = re.sub(r"\W", "_", name.lower().replace("-", "_"))
    deps = '"streamlit"' if kind == "streamlit" else ""
    files = {
        ".gitignore": GITIGNORE,
        "README.md": f"# {name}\n\nMade with CodeMitra `/new` ({dict(KINDS)[kind]}).\n\n"
                     "```\nuv venv\nuv pip install -e . pytest\npytest -q\n```\n",
        "pyproject.toml": f'[project]\nname = "{name}"\nversion = "0.1.0"\nrequires-python = ">=3.10"\n'
                          f"dependencies = [{deps}]\n\n[tool.pytest.ini_options]\npythonpath = [\".\"]\n"
                          'testpaths = ["tests"]\n',
    }
    greet = ('def greet(name: str = "world") -> str:\n    """A starting point: replace it with your own code."""\n'
             '    return f"Hello, {name}!"\n')
    if kind == "script":
        files["main.py"] = (f'"""{name}: a Python script."""\n\n\n{greet}\n\ndef main() -> None:\n    print(greet())\n\n\n'
                            'if __name__ == "__main__":\n    main()\n')
        files["tests/test_main.py"] = ("from main import greet\n\n\ndef test_greet():\n"
                                       '    assert greet("CodeMitra") == "Hello, CodeMitra!"\n')
    elif kind == "streamlit":
        files["app.py"] = (f'"""{name}: a Streamlit app. Start it with `/try` (streamlit run app.py)."""\n\n\n{greet}\n\n'
                           "def main() -> None:\n    import streamlit as st\n\n"
                           f'    st.title("{name}")\n    who = st.text_input("Your name", "world")\n'
                           "    st.write(greet(who))\n\n\n"
                           'if __name__ == "__main__":\n    main()\n')
        files["tests/test_app.py"] = ("from app import greet\n\n\ndef test_greet():\n"
                                      '    assert greet("CodeMitra") == "Hello, CodeMitra!"\n')
    else:
        files[f"{mod}/__init__.py"] = f'"""{name}."""\n\n\n{greet}'
        files[f"{mod}/__main__.py"] = f"from {mod} import greet\n\nprint(greet())\n"
        files[f"tests/test_{mod}.py"] = (f"from {mod} import greet\n\n\ndef test_greet():\n"
                                         '    assert greet("CodeMitra") == "Hello, CodeMitra!"\n')
    return files


@dataclass
class NewResult:
    ok: bool
    text: str
    folder: Path | None = None


def cmd_new(workspace: Path, name: str, io: Asker, *, record: Callable[..., None] = _noop,
            line: Callable[[str], None] = _noop) -> NewResult:
    """Ask the kind and the folder, show the plan, Enter = go; make it, check its test passes, first commit."""
    name = (name or "").strip() or io.ask("Name of the new project?")
    if not _NEW_NAME.match(name or ""):
        return NewResult(False, "Usage: `/new <name>`, e.g. `/new expense-tracker` (letters, digits, - and _).")
    kind = io.choose("What kind of project?", [(k, f"{i}. {label}") for i, (k, label) in enumerate(KINDS, 1)],
                     "script") or ""
    if kind not in dict(KINDS):
        return NewResult(False, "Not made (no kind picked).")
    default = default_folder(workspace, name)
    typed = io.ask(f"Folder (Enter = {default})")
    folder = Path(typed).expanduser() if typed else default
    if not folder.is_absolute():
        folder = Path(workspace) / folder
    if folder.exists() and any(folder.iterdir()):
        return NewResult(False, f"`{folder}` already exists and is not empty: pick another name or folder.")
    files = _files(kind, name)
    extra = "pytest, streamlit" if kind == "streamlit" else "pytest"
    plan = (f"Plan for `{name}` ({dict(KINDS)[kind]}):\n"
            f"- folder: `{folder}`\n- `git init`\n- `.venv` with `uv venv`, then {extra} installed into it with uv\n"
            f"- files: {', '.join(f'`{f}`' for f in files)}\n"
            "- check: its one test passes\n- first commit (local only: the first `/push` makes the GitHub repo)")
    line(plan)
    go = io.interactive and io.yn("Make it? (Enter = go)", True)
    if not io.interactive:
        go = True  # unattended: a local change's plan is approved automatically (WORKFLOWS "How it fits" 1)
    record("new_project", name=name, project_kind=kind, folder=str(folder), answer="go" if go else "cancel",
           by="user" if io.interactive else "harness", source="user" if io.interactive else "harness")
    if not go:
        return NewResult(False, "Not made.")
    folder.mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        p = folder / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    ok, out = libs._run(["git", "init"], folder, GIT_TIMEOUT_S)
    if not ok:
        return NewResult(False, f"`git init` failed in `{folder}`: {out[-400:]}\n\nNext: install git, then try again.",
                         folder)
    line("✓ files written · git init")
    ok, out = libs.create_venv(folder)
    if ok:
        ok, out = libs.install(folder, extra.split(", "))
    if not ok:
        return NewResult(False, f"The files are in `{folder}`, but the .venv step failed: {out[-600:]}\n\n"
                                f"Next: in that folder run `uv venv` and `uv pip install {extra.replace(',', '')}`, "
                                "then `pytest -q` and `/commit`.", folder)
    line("✓ .venv made with uv")
    from app.core import tools as T
    py = libs.venv_python(folder) or T.project_python(folder)
    ok, out = libs._run([py, "-m", "pytest", "-q"], folder, TEST_TIMEOUT_S)
    summary = T.test_summary(out)
    record("new_project_test", name=name, ok=ok, summary=summary)
    if not ok:
        return NewResult(False, f"The starter test did not pass ({summary}); nothing was committed.\n```\n{out[-1200:]}\n```",
                         folder)
    line(f"✓ test passes ({summary})")
    ok, out = libs._run(["git", "add", "-A"], folder, GIT_TIMEOUT_S)
    if ok:
        ok, out = libs._run(["git", "commit", "-q", "-m", f"Start {name} (CodeMitra /new, {dict(KINDS)[kind]})"],
                            folder, GIT_TIMEOUT_S)
    if not ok:
        return NewResult(False, f"`{name}` is made and its test passes, but the first commit failed: {out[-400:]}\n\n"
                                "Next: set `git config user.name` and `user.email`, then `/commit`.", folder)
    record("new_project_done", name=name, folder=str(folder))
    return NewResult(True, f"✓ `{name}` is ready in `{folder}`: git repo, .venv, a passing test, first commit.", folder)
