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

from app.core import handoff_note as HN
from app.core import libs
from app.core import runlog
from app.core import try_app as TA
from app.plural import counted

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


# ── W9: the run log and the handoff note for Run and Commands (WORKFLOWS "Shared part 1" and "Shared part 2") ────────

class _Writer:
    """Lets `runlog.answer` write through a plain record function."""

    def __init__(self, record: Callable[..., None]):
        self.write = record


def answered(record: Callable[..., None], question: str, choice: str, *, unattended: bool = False, **data) -> None:
    """Every question and its answer also as the shared `answer` row (next to the older row kinds). Never raises."""
    try:
        runlog.answer(_Writer(record), question, choice, unattended=unattended, **data)
    except Exception:
        pass


def begin(rec, workflow: str, **data) -> str:
    """Start a `run` / `command` run on the chat's recorder; '' when there is none. Never raises."""
    if rec is None or not hasattr(rec, "ctx"):
        return ""
    try:
        return runlog.begin(rec, workflow, **data)
    except Exception:
        return ""


def end(rec, outcome: str, **data) -> None:
    """Close the run `begin` started (nothing when none was started). Never raises."""
    if rec is None or not getattr(rec, "ctx", {}).get("run_id"):
        return
    try:
        runlog.end(rec, outcome if outcome in runlog.OUTCOMES else "done", **data)
    except Exception:
        pass


def outcome_of(reply: str) -> str:
    """A command's outcome from its reply: ✓ done; ✗ / failed / could not / cannot = failed; not / no / usage = stopped."""
    lines = [x.strip().lower() for x in (reply or "").strip().splitlines() if x.strip()]
    first, last = (lines[0], lines[-1]) if lines else ("", "")
    if last.startswith(("not added", "not made", "not pushed")):  # a preview, then the answer was no
        return "stopped"
    if first.startswith("✓"):
        return "done"
    # E-310: /pull shows its preview first and /push may name uncommitted files first; what happened is said after
    said = [x for x in lines if x.startswith(("✓ pulled", "pull stopped"))]
    if said:
        return "done" if said[0].startswith("✓") else "failed"
    if any(w in f"{first}\n{last}" for w in ("is not a git repository", "no branch is checked out", "has no remote",
                                             "first, then push", "nothing to push", "so i stopped")):
        return "stopped"
    if first.startswith("✗") or any(w in first for w in ("failed", "could not", "cannot", "timed out", "stopped,")):
        return "failed"
    if first.startswith(("not ", "not.", "no ", "nothing", "usage", "commit cancelled")) or "cancelled" in first:
        return "stopped"
    return "done"


def finish(root: Path, note: HN.Note, rec=None, show: Callable[[str], None] = _noop) -> HN.Note:
    """Save the handoff note (file + `handoff` row) and show its 5 lines in Chat."""
    if not note.run_id and rec is not None:
        note.run_id = str(getattr(rec, "ctx", {}).get("run_id") or "")
    HN.save(Path(root), note, rec)
    try:
        show(HN.short(note))
    except Exception:
        pass
    return note


def logged_command(rec, name: str, fn: Callable[[], str], *, root: Path | None = None,
                   note: Callable[[str, str], HN.Note | None] | None = None,
                   show: Callable[[str], None] = _noop, **data) -> str:
    """Run one command that changes something (`/undo`, `/commit`, `/pull`, `/push`) between `begin` and `end`;
    `note(reply, outcome)` makes its handoff note when the command gets one."""
    begin(rec, "command", command=name, **data)
    try:
        reply = fn()
    except KeyboardInterrupt:
        end(rec, "stopped", command=name, why="stopped by you")
        raise
    except Exception as exc:
        end(rec, "failed", command=name, error=f"{type(exc).__name__}: {exc}"[:300])
        raise
    outcome = outcome_of(reply)
    if note is not None and root is not None:
        made = note(reply, outcome)
        if made is not None:
            finish(root, made, rec, show)
    end(rec, outcome, command=name, reply=(reply or "")[:400])
    return reply


def push_note(reply: str, outcome: str) -> HN.Note:
    """`/push`'s handoff note, from what the push said."""
    first = (reply or "").strip().splitlines()[0] if (reply or "").strip() else "nothing happened"
    status = outcome if outcome in HN.STATUSES else "done"
    return HN.Note("command", status, f"/push: {first[:160]}",
                   changed=[first[2:].strip()] if first.startswith("✓") else [],
                   checked=["git push exit code"] if status in ("done", "failed") and "push" in first.lower() else [],
                   next="nothing" if status == "done" else
                   ("read the reason above, fix it, then `/push` again" if status == "failed" else
                    "`/push` again when you want it on GitHub"),
                   facts={"command": "/push", "reply": (reply or "")[:600]})


def shell_logged(rec, command: str, run: Callable[[str], object]) -> object:
    """`! <command>`: runs as typed (no question) and is logged: a `command` row with the command and its exit code."""
    begin(rec, "command", command="!", typed=command)
    try:
        result = run(command)
    except KeyboardInterrupt:
        if rec is not None:
            rec.write("command", command=command, exit_code=None, by="user", source="user", stopped=True)
        end(rec, "stopped", command="!")
        raise
    code = getattr(result, "exit_code", None)
    timed_out = bool(getattr(result, "timed_out", False))
    if rec is not None:
        rec.write("command", command=command, exit_code=code, timed_out=timed_out, by="user", source="user")
    end(rec, "done" if code == 0 or getattr(result, "still_running", False) else "failed", command="!",
        exit_code=code)
    return result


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
    note: HN.Note | None = None     # W9: how the run ended (a crash's note is Fix's report)


def crash_report(note: HN.Note) -> str:
    """W9: a crash's handoff note becomes Fix's bug report (its facts carry the command and the traceback)."""
    f = note.facts or {}
    report = f"Running `{f.get('command', '?')}` fails:\n{f.get('traceback', '')}"
    if f.get("log"):
        report += f"\n\n(full output: {f['log']})"
    return report


def _run_note(w: TA.Watched, label: str, *, page=None) -> HN.Note:
    """W9: the handoff note of one /try, written by code: ended / still running / crashed, command, log, next."""
    facts = {"command": label, "state": w.state}
    if w.log:
        facts["log"] = w.log
    if w.traceback:
        facts["traceback"] = w.traceback[-4000:]
    checked = [f"watched `{label}` ({w.state})"]
    status, nxt = "done", "nothing"
    if w.traceback:
        status = "failed"
        title = f"`{label}` crashed" if w.state != "running" else f"`{label}` is running but printed an error"
        nxt = "Fix it (offered now), or `/fix`"
    elif w.state == "running":
        title = f"`{label}` is still running"
        nxt = "use it; when you leave, CodeMitra asks whether to stop it"
    elif w.state == "exited":
        title = f"`{label}` ended normally (exit 0)"
    elif w.state == "opened":
        title = f"opened `{label}` in your browser"
        checked = []
    else:
        status, title = "failed", f"`{label}` could not start"
        nxt = "check the command, then `/try` again"
    if page is not None and not getattr(page, "skipped", False):
        bad = len(getattr(page, "errors", []) or []) + len(getattr(page, "failed", []) or [])
        checked.append("the page in a hidden browser: " + ("no errors" if getattr(page, "ok", False) else
                                                            f"{counted(bad, 'problem')}"))
        if not getattr(page, "ok", True) and status == "done":
            status, nxt = "failed", "read the page problems above; describe one and I'll fix it"
    return HN.Note("run", status, title, checked=checked, next=nxt, facts=facts)


def _log_path(root: Path, kind: str = "app") -> Path:
    return root / ".codemitra" / "runs" / f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}.log"


def cmd_try(workspace: Path, focus: str, arg_text: str, io: Asker, *, choice: dict, say: Callable[[str], None],
            line: Callable[[str], None] = _noop, record: Callable[..., None] = _noop,
            on_report: Callable[[TryResult], None] = _noop, debug: Callable[[str], bool] | None = None,
            offer_fix: bool = True, can_pick: bool = True, page_check: bool = True, rec=None,
            show_note: Callable[[str], None] = _noop) -> TryResult:
    """Find how the project starts (or ask you once and remember it), start it with your arguments, watch it, say what
    happened; a missing library can be installed (y/n) and the app rerun once; a crash and a window app that looks
    wrong are offered to the debug flow. W9: with the chat's recorder `rec` it is one `run` in the run log, and it
    always ends with a handoff note (shown through `show_note`)."""
    if rec is not None and record is _noop:
        record = rec.write
    begin(rec, "run", args=(arg_text or "").strip())
    try:
        return _cmd_try(Path(workspace), focus, arg_text, io, choice=choice, say=say, line=line, record=record,
                        on_report=on_report, debug=debug, offer_fix=offer_fix, can_pick=can_pick,
                        page_check=page_check, rec=rec, show_note=show_note)
    except KeyboardInterrupt:
        end(rec, "stopped", why="stopped by you")
        raise
    except Exception as exc:
        end(rec, "failed", error=f"{type(exc).__name__}: {exc}"[:300])
        raise


def _missing_library(w: TA.Watched, start: TA.Start, proj: Path) -> str:
    """The library to install for this run, or "": from a traceback, or from `python -m streamlit` when Streamlit
    itself is missing (Python then prints one line, no traceback)."""
    from app.core.finish_gate import missing_module
    mod = missing_module(w.traceback or w.output, proj)
    if not mod and start.args[1:2] == ["-m"] and len(start.args) > 2:
        top = start.args[2].split(".")[0]
        if re.search(rf": No module named {re.escape(top)}\s*$", w.output or "", re.M) and \
                not (proj / top).exists() and not (proj / f"{top}.py").exists():
            mod = top
    return libs.pip_name(mod) if mod else ""


def _remember_start(proj: Path, w: TA.Watched, base: TA.Start, args: list[str], told: str, saved: dict, line) -> None:
    """After the run: what the next /try starts. A command that did not start is not remembered, a saved one that no
    longer starts is forgotten (E-308); nothing that holds a secret is written (E-313)."""
    from app.core.scrub import scrub
    if TA.did_not_start(w):
        if str(saved.get("start") or "").strip() == base.label:
            TA.save_project(proj, start=None, last=None)
            line(f"forgot `{base.label}`: it does not start. The next `/try` finds the start again, or asks you")
        return
    if told:
        if scrub(told) == told:
            TA.save_project(proj, start=told)
            line(f"✓ remembered: this project starts with `{told}` (.codemitra/project.json)")
        else:
            line("not remembered: the start command holds what looks like a password or key")
            return
    if base.args:
        command = TA.with_args(base, args).label
        if scrub(command) != command:
            line("the arguments are not remembered: they hold what looks like a password or key")
            args, command = [], base.label
        TA.save_project(proj, last={"start": base.label, "args": args, "command": command})


def _cmd_try(workspace: Path, focus: str, arg_text: str, io: Asker, *, choice: dict, say, line, record, on_report,
             debug, offer_fix: bool, can_pick: bool, page_check: bool, rec, show_note) -> TryResult:
    def noted(res: TryResult, note: HN.Note) -> HN.Note:
        res.note = finish(workspace, note, rec, show_note)
        return res.note

    def close(res: TryResult) -> TryResult:
        end(rec, res.note.status if res.note else "done", state=res.state, command=res.label,
            log=(res.watched.log if res.watched else ""))
        return res

    proj = workspace / focus if focus else workspace
    where = f" in `{focus}`" if focus else ""
    saved = TA.load_project(proj)
    starts = TA.entries(proj)
    told = ""
    if isinstance(saved.get("start"), str) and saved["start"].strip():  # the command you told /try comes first
        mine = TA.from_command(saved["start"], proj)
        starts = [mine] + [s for s in starts if s.label != mine.label]
    if not starts:
        told = io.ask(f"I can't tell how this project{where} starts. How do you start it? (e.g. `python my_app.py`; "
                      "Enter skips)")
        record("try_start_asked", answer=told or "", by="user", source="user")
        answered(record, "How do you start it?", told or "", unattended=not io.interactive, about="try_start")
        if not told:
            say("I can't tell how this project starts (no main.py, app.py, a script with a `__main__` block, "
                "package.json script or index.html" + where + "). Tell me with `/try` in a terminal chat, or run it "
                "yourself with `! <command>`, e.g. `! python my_app.py`.")
            res = TryResult()
            noted(res, HN.Note("run", "stopped", "no start command: the project was not started",
                               not_checked=["the app (not started)"],
                               next="tell me how it starts with `/try` in a terminal chat, or `! <command>`"))
            return close(res)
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
        args = [str(a) for a in last["args"]] if last.get("start") == start.label and \
            isinstance(last.get("args"), list) else []
    base = start
    start = TA.with_args(base, args)

    server = TA.is_server(start, proj)
    window = TA.is_window_app(start, proj)

    def run_once() -> TA.Watched:
        line(f"▶ {start.label}" + (f"  (in {focus})" if focus else "")
             + ("  · a server: waiting until it is ready, up to 30 s" if server else ""))
        return TA.watch(start, proj, _log_path(workspace), seconds=TA.SERVER_WATCH_S if server else TA.WATCH_S,
                        server=server)

    def offer_library(w: TA.Watched, res: TryResult) -> tuple[bool, str]:
        """W6 ready check: a library the project's .venv lacks. (installed, what to add to the answer)."""
        lib = _missing_library(w, base, proj)
        if not lib:
            return False, ""
        if not libs.venv_python(proj):
            return False, (f"\n\n`{lib}` is not installed and the project has no .venv: `/add {lib}` makes one and "
                           "installs it.")
        said = io.yn(f"`{start.label}` needs `{lib}`, which is not installed in {proj.name}'s .venv. "
                     f"Install {lib}?", False)
        record("try_install_offer", lib=lib, answer="yes" if said else ("no" if io.interactive else
                                                                          "not asked"), by="user", source="user")
        answered(record, f"Install {lib}?", "yes" if said else ("no" if io.interactive else "not asked"),
                 default="no", unattended=not io.interactive, about="try_install", lib=lib)
        if not said:
            return False, f"\n\n`{lib}` is not installed in the project's .venv: `/add {lib}` installs it."
        ok, out = libs.install(proj, [lib])
        record("try_install", lib=lib, ok=ok, output=out[-400:])
        if not ok:
            return False, f"\n\nInstalling `{lib}` failed:\n```\n{out[-800:]}\n```"
        if res.running is not None:  # E-309: a server that is up but misses it: stopped, then started again
            res.running.stop()
        line(f"✓ installed {lib}; running it again")
        return True, ""

    def watched_once() -> TryResult:
        w = run_once()
        res = TryResult(w.state, w.text + (f"\n```\n{w.output}\n```" if w.output else ""), start.label, watched=w)
        entry = TA.entry_file(start, proj)
        res.running = TA.follow(w, start.label, entry.name if entry else start.label)
        if w.url and not w.traceback and page_check:  # E-220: a web page: what a person would see go wrong
            from app.core import page_check as page_mod
            line(f"◌ checking the page in a headless browser: {w.url}")
            try:
                res.page = page_mod.run(w.url, workspace / ".codemitra" / "runs" /
                                        f"page-{time.strftime('%Y%m%d-%H%M%S')}.png")
            except KeyboardInterrupt:  # E-305: as while watching: the chat would not know about the app
                if res.running is not None:
                    res.running.stop()
                raise
            res.reply += "\n\n" + res.page.text()
            if res.running is not None:  # loading the page can make the server fail (a 500 with a traceback)
                w.traceback = TA.new_traceback(res.running)
                if w.traceback:
                    res.reply += "\n\nThe server printed an error while the page loaded:\n```\n" + \
                        "\n".join(w.traceback.splitlines()[-12:]) + "\n```"
        return res

    res = watched_once()
    if res.watched.state == "crashed" or res.watched.traceback:
        installed, note = offer_library(res.watched, res)
        if installed:
            res = watched_once()  # once, whatever it says
        else:
            res.reply += note
    w = res.watched
    _remember_start(proj, w, base, args, told, saved, line)
    say(res.reply)
    on_report(res)
    if w.traceback:
        note = noted(res, _run_note(w, start.label, page=res.page))
        go = offer_fix and debug is not None and io.yn("It printed an error. Fix it with the debug flow?", True)
        if offer_fix and debug is not None:
            answered(record, "It printed an error. Fix it with the debug flow?",
                     "yes" if go else ("no" if io.interactive else "not asked"), default="yes",
                     unattended=not io.interactive, about="try_fix")
        close(res)
        if go and not debug(crash_report(note)):  # W9: the crash's note is Fix's report
            say("The debug flow does not fit this project: describe the error and I'll work on it.")
        return res
    if w.state == "running" and window:  # W6: only you can see a window
        note = _run_note(w, start.label, page=res.page)
        if not io.interactive:
            record("looks_right", app=start.label, answer="not checked", by="harness")
            answered(record, f"Does `{start.label}` look right?", "not checked", unattended=True, about="looks_right")
            note.status = "not_checked"
            note.not_checked.append("does the window look right (nobody was here to see it)")
            noted(res, note)
            return close(res)
        good = io.yn(f"Does `{start.label}` look right?", True)
        words = "" if good else io.ask("What looks wrong?")
        record("looks_right", app=start.label, answer="yes" if good else "no", note=words, by="user", source="user")
        answered(record, f"Does `{start.label}` look right?", "yes" if good else "no", default="yes",
                 about="looks_right", note=words)
        if good:
            note.checked.append("you: the window looks right")
        else:
            note.status = "failed"
            note.title = f"`{start.label}` runs but does not look right"
            note.facts["your words"] = words or "It does not look right."
            note.next = "Fix it (offered now): your words are the bug report"
        noted(res, note)
        fix = False
        if not good and offer_fix and debug is not None:
            fix = io.yn("Fix it with the debug flow? (your words are the bug report)", True)
            answered(record, "Fix it with the debug flow?", "yes" if fix else "no", default="yes", about="try_fix")
        close(res)
        if fix:
            report = f"{words or 'It does not look right.'}\n\nRunning `{start.label}` (a window app), it looks wrong."
            if w.output:
                report += f"\nIts output so far:\n{w.output[-1500:]}"
            if not debug(report):
                say("The debug flow does not fit this project: describe what is wrong and I'll work on it.")
        return res
    noted(res, _run_note(w, start.label, page=res.page))
    return close(res)


def stop_at_exit(running: TA.Running | None, io: Asker, record: Callable[..., None] = _noop,
                 line: Callable[[str], None] = _noop) -> str:
    """W6: an app /try started that still runs when the chat ends: "<name> is still running. Stop it? y/n"."""
    if running is None or not running.alive():
        return ""
    said = io.yn(f"{running.name} is still running. Stop it?", False)
    record("try_stop", app=running.label, answer="yes" if said else ("no" if io.interactive else "not asked"),
           by="user", source="user")
    answered(record, f"{running.name} is still running. Stop it?",
             "yes" if said else ("no" if io.interactive else "not asked"), default="no",
             unattended=not io.interactive, about="try_stop")
    if not said:
        return "kept"
    stopped = running.stop()
    line(f"{'✓ stopped' if stopped else '✗ could not stop'} {running.name}")
    return "stopped" if stopped else "failed"


def before_another(running: TA.Running | None, io: Asker, record: Callable[..., None] = _noop,
                   line: Callable[[str], None] = _noop) -> TA.Running | None:
    """E-306: a new /try while the last app still runs: the same question first. Returns the app when it is kept, so
    the chat asks about it again when it ends."""
    return running if stop_at_exit(running, io, record, line) in ("kept", "failed") else None


# ── W7: /add <library> ───────────────────────────────────────────────────────────────────────────────────────────────

def cmd_add(workspace: Path, focus: str, name: str, io: Asker, *, record: Callable[..., None] = _noop,
            line: Callable[[str], None] = _noop, rec=None, show_note: Callable[[str], None] = _noop) -> str:
    """Preview, y/n (default no), install with uv into the project's .venv, list it in pyproject.toml or
    requirements.txt. W9: with the chat's recorder `rec` it is one `command` run, ended with a handoff note."""
    if rec is not None and record is _noop:
        record = rec.write
    name = libs.clean_name(name)
    return logged_command(rec, "/add", lambda: _cmd_add(workspace, focus, name, io, record=record, line=line),
                          root=Path(workspace), note=lambda reply, outcome: add_note(name, reply, outcome),
                          show=show_note, lib=(name or "").strip())


def add_note(name: str, reply: str, outcome: str) -> HN.Note | None:
    """`/add`'s handoff note (none for a usage message)."""
    name = (name or "").strip()
    if not name or (reply or "").startswith("Usage"):
        return None
    first = (reply or "").strip().splitlines()[0] if (reply or "").strip() else ""
    if outcome == "done":
        listed = [] if "not listed" in reply else ["the dependency file"]
        return HN.Note("command", "done", f"/add {name}: installed", changed=[f"{name} in the project's .venv", *listed],
                       not_checked=[] if listed else ["the dependency file does not list it yet"],
                       checked=["uv pip install exit code"], next="use it; `/try` or `/test` to see it work",
                       facts={"command": f"/add {name}"})
    if outcome == "stopped":
        return HN.Note("command", "stopped", f"/add {name}: not added", next=f"`/add {name}` again and answer yes",
                       facts={"command": f"/add {name}"})
    return HN.Note("command", "failed", f"/add {name}: {first[:140]}", checked=["uv pip install exit code"],
                   next="check the name on pypi.org or your network, then `/add` again",
                   facts={"command": f"/add {name}", "reply": (reply or "")[-600:]})


def _cmd_add(workspace: Path, focus: str, name: str, io: Asker, *, record, line) -> str:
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
    answered(record, preview + " Go?", "yes" if said else ("no" if io.interactive else "not asked"), default="no",
             unattended=not io.interactive, about="add_library", lib=name)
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
    path, how = libs.record_dependency(proj, name)
    return f"✓ `{name}` is installed in {proj.name}'s .venv" + {
        "listed": f" and listed in {path.name}.", "already": f"; {path.name} already lists it."}.get(
        how, f", but not listed: I could not change {path.name} safely, so it is as it was. Add `{name}` to it "
             "yourself.")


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
    stopped: bool = False   # E-304: files made, but the installs need a person


def cmd_new(workspace: Path, name: str, io: Asker, *, record: Callable[..., None] = _noop,
            line: Callable[[str], None] = _noop, rec=None, show_note: Callable[[str], None] = _noop) -> NewResult:
    """Ask the kind and the folder, show the plan, Enter = go; make it, check its test passes, first commit.
    W9: with the chat's recorder `rec` it is one `command` run, ended with a handoff note."""
    if rec is not None and record is _noop:
        record = rec.write
    begin(rec, "command", command="/new", name=(name or "").strip())
    try:
        res = _cmd_new(workspace, name, io, record=record, line=line)
    except KeyboardInterrupt:
        end(rec, "stopped", command="/new", why="stopped by you")
        raise
    except Exception as exc:
        end(rec, "failed", command="/new", error=f"{type(exc).__name__}: {exc}"[:300])
        raise
    outcome = "done" if res.ok else ("stopped" if res.folder is None or res.stopped else "failed")
    if not (res.text or "").startswith("Usage"):
        finish(Path(workspace), new_note(res, outcome), rec, show_note)
    end(rec, outcome, command="/new", folder=str(res.folder or ""))
    return res


def new_note(res: "NewResult", outcome: str) -> HN.Note:
    """`/new`'s handoff note."""
    first = (res.text or "").strip().splitlines()[0] if (res.text or "").strip() else ""
    where = str(res.folder) if res.folder else ""
    if outcome == "done":
        return HN.Note("command", "done", f"/new: made `{where}`",
                       changed=[where, "git repo", ".venv", "first commit (local only)"],
                       checked=["the starter test passes"], not_checked=["GitHub (the first `/push` makes the repo)"],
                       next="describe the first thing it should do", facts={"command": "/new", "folder": where})
    if outcome == "stopped":
        return HN.Note("command", "stopped", f"/new: {first[:160]}", changed=[where] if where else [],
                       next=res.text.split("Next: ", 1)[1].splitlines()[0] if "Next: " in res.text else
                       "`/new <name>` again", facts={"command": "/new"})
    return HN.Note("command", "failed", f"/new: {first[:160]}", changed=[where] if where else [],
                   next=(res.text.split("Next: ", 1)[1].splitlines()[0] if "Next: " in res.text else
                         "read the reason above and fix it"), facts={"command": "/new", "folder": where,
                                                                      "reply": res.text[-600:]})


def _cmd_new(workspace: Path, name: str, io: Asker, *, record, line) -> NewResult:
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
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        return NewResult(False, f"`{folder}` already exists and is not an empty folder: pick another name or folder.")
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
    answered(record, "Make it? (Enter = go)", "go" if go else "cancel", default="go", unattended=not io.interactive,
             about="new_project", kind_picked=kind, folder=str(folder))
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
    if not io.interactive:  # E-304: unattended, every install is a "no"
        return NewResult(False, f"The files are in `{folder}`, not finished: nothing was installed, tested or committed. "
                                f"(Nobody is here to approve an install.)\n\nNext: in that folder run `uv venv` and "
                                f"`uv pip install {extra.replace(',', '')}`, then `pytest -q` and `/commit`.", folder,
                         stopped=True)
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
