"""W9 (D-111, docs/WORKFLOWS.md "Shared part 1" and "Shared part 2"): Run (`/try`) and the Commands that change
something write one run in the run log (`run_start` ... `run_end`, every question as an `answer` row) and end with a
handoff note; `! <command>` runs as typed and is logged with its exit code; a `/try` crash's note is Fix's report;
`/doctor` checks `npx` and `uvx`."""
import json
import types

from app import doctor
from app import main
from app.commands import run_new as RN
from app.core import handoff_note as HN
from app.core import libs
from app.core import loop as L
from app.core import try_app as TA
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_w6_run import FakeProc, Said

TB = 'Traceback (most recent call last):\n  File "main.py", line 1, in <module>\nZeroDivisionError: division by zero'


def _rec(tmp_path):
    return L.Recorder(tmp_path / "log" / "chat.jsonl", traces=False)


def _rows(rec):
    return [json.loads(x) for x in rec.path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _fake_watch(monkeypatch, watched):
    monkeypatch.setattr(TA, "watch", lambda start, root, log, *a, **k: watched(start, log))


def _try(ws, rec, said=None, **kw):
    said = said or Said()
    out, notes = [], []
    res = RN.cmd_try(ws, "", "", said.io, choice={}, say=out.append, rec=rec, show_note=notes.append,
                     page_check=False, **kw)
    return res, out, notes, said


# ── A. /try: one `run` in the run log, ended with a note ────────────────────────────────────────────────────────────

def test_try_that_ends_is_one_run_with_a_done_note(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text("print('hi')\n", encoding="utf-8")
    _fake_watch(monkeypatch, lambda s, log: TA.Watched("exited", f"`{s.label}` ran and ended normally (exit 0).",
                                                       "hi", str(log)))
    rec = _rec(tmp_path)
    res, out, notes, _ = _try(tmp_path, rec)
    rows = _rows(rec)
    kinds = [r["kind"] for r in rows]
    assert kinds[0] == "run_start" and kinds[-1] == "run_end" and "handoff" in kinds
    assert all(r["workflow"] == "run" for r in rows) and len({r["run_id"] for r in rows}) == 1
    assert rows[-1]["outcome"] == "done" and rows[-1]["command"] == "python main.py" and rows[-1]["log"]
    assert res.note.status == "done" and "ended normally" in res.note.title
    assert res.note.facts["command"] == "python main.py" and res.note.facts["log"]
    assert notes and notes[0].startswith("[run] done:")
    assert HN.last(tmp_path).title == res.note.title  # saved in the project's handoffs.jsonl
    assert "run_id" not in rec.ctx  # later chat rows are not labelled as this run


def test_try_still_running_note_says_so(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text("print('hi')\n", encoding="utf-8")
    _fake_watch(monkeypatch, lambda s, log: TA.Watched("running", f"`{s.label}` is running.", "started", str(log),
                                                       proc=FakeProc()))
    res, out, notes, _ = _try(tmp_path, _rec(tmp_path))
    assert res.note.status == "done" and "still running" in res.note.title and "stop it" in res.note.next


def test_try_crash_note_is_fixs_report(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text("1/0\n", encoding="utf-8")
    _fake_watch(monkeypatch, lambda s, log: TA.Watched("crashed", f"`{s.label}` failed (exit 1):", TB, str(log), TB))
    rec = _rec(tmp_path)
    reports = []
    res, out, notes, said = _try(tmp_path, rec, said=Said(yn={"debug flow": True}),
                                 debug=lambda r: reports.append(r) or True)
    assert res.note.status == "failed" and "crashed" in res.note.title
    assert res.note.facts["traceback"] == TB and res.note.facts["command"] == "python main.py"
    assert reports == [RN.crash_report(res.note)] and "ZeroDivisionError" in reports[0]
    assert reports[0].startswith("Running `python main.py` fails:")
    rows = _rows(rec)
    fix = [r for r in rows if r["kind"] == "answer" and r.get("about") == "try_fix"]
    assert fix and fix[0]["choice"] == "yes" and fix[0]["workflow"] == "run"
    assert rows[-1]["kind"] == "run_end" and rows[-1]["outcome"] == "failed"
    assert HN.last(tmp_path).facts["traceback"] == TB  # the note the next workflow starts from


def test_try_questions_are_answer_rows_next_to_the_old_rows(tmp_path):
    rec = _rec(tmp_path)  # nothing to start and nobody answers: the question is still recorded
    res, out, notes, _ = _try(tmp_path, rec, said=Said(texts=[""]))
    rows = _rows(rec)
    assert any(r["kind"] == "try_start_asked" for r in rows)
    ans = [r for r in rows if r["kind"] == "answer"]
    assert ans and "How do you start it?" in ans[0]["question"] and ans[0]["choice"] == ""
    assert res.note.status == "stopped" and rows[-1]["outcome"] == "stopped"


def test_unattended_window_app_is_not_checked(tmp_path, monkeypatch):
    (tmp_path / "main.py").write_text("import tkinter as tk\n", encoding="utf-8")
    _fake_watch(monkeypatch, lambda s, log: TA.Watched("running", f"`{s.label}` is running.", "", str(log),
                                                       proc=FakeProc()))
    rec = _rec(tmp_path)
    res, *_ = _try(tmp_path, rec, said=Said(interactive=False), debug=lambda r: 1 / 0)
    rows = _rows(rec)
    assert res.note.status == "not_checked" and res.note.not_checked
    assert any(r["kind"] == "answer" and r["unattended"] and r["choice"] == "not checked" for r in rows)
    assert any(r["kind"] == "looks_right" for r in rows)  # the old row kind stays


def test_stop_at_exit_writes_an_answer_row():
    rows = []
    run = TA.Running(log=None, label="python game.py", proc=FakeProc(), name="game.py")
    RN.stop_at_exit(run, Said(yn={"Stop it?": False}).io, lambda kind, **f: rows.append({"kind": kind, **f}))
    assert [r["kind"] for r in rows] == ["try_stop", "answer"] and rows[1]["choice"] == "no"


# ── A. /new and /add: a `command` run and a note ────────────────────────────────────────────────────────────────────

def test_add_declined_is_a_stopped_command_with_a_note(tmp_path):
    rec = _rec(tmp_path)
    notes = []
    reply = RN.cmd_add(tmp_path, "", "pandas", Said(yn={"Go?": False}).io, rec=rec, show_note=notes.append)
    rows = _rows(rec)
    assert "Not added" in reply
    assert rows[0]["kind"] == "run_start" and rows[0]["workflow"] == "command" and rows[0]["command"] == "/add"
    assert any(r["kind"] == "answer" and r["choice"] == "no" for r in rows)
    assert rows[-1]["kind"] == "run_end" and rows[-1]["outcome"] == "stopped"
    assert notes and notes[0].startswith("[command] stopped: /add pandas")


def test_add_installed_is_done(tmp_path, monkeypatch):
    monkeypatch.setattr(libs, "venv_python", lambda root: "/fake/python")
    monkeypatch.setattr(libs, "install", lambda root, names: (True, ""))
    rec = _rec(tmp_path)
    RN.cmd_add(tmp_path, "", "pandas", Said(yn={"Go?": True}).io, rec=rec)
    assert HN.last(tmp_path).status == "done" and _rows(rec)[-1]["outcome"] == "done"


def test_new_cancelled_has_a_note_and_a_run(tmp_path):
    said = Said(yn={"Make it?": False})
    said.io.pick = lambda q, opts, d: "script"
    rec = _rec(tmp_path)
    notes = []
    res = RN.cmd_new(tmp_path, "todo", said.io, rec=rec, show_note=notes.append)
    rows = _rows(rec)
    assert not res.ok and rows[0]["command"] == "/new" and rows[-1]["outcome"] == "stopped"
    assert any(r["kind"] == "answer" and r["choice"] == "cancel" for r in rows)
    assert notes and notes[0].startswith("[command] stopped: /new")


def test_new_made_note_lists_what_changed():
    res = RN.NewResult(True, "✓ ready", folder=None)
    note = RN.new_note(res, "done")
    assert note.status == "done" and "first commit (local only)" in note.changed and note.not_checked


# ── A. /undo, /commit, /pull, /push: logged; /push ends with a note ─────────────────────────────────────────────────

def test_outcome_of_command_replies():
    assert RN.outcome_of("✓ pushed 1 commit(s) to `origin/main`.") == "done"
    assert RN.outcome_of("Push failed:\n```\nx\n```") == "failed"
    assert RN.outcome_of("Cannot undo the last change set safely.") == "failed"
    assert RN.outcome_of("Not pushed.") == "stopped"
    assert RN.outcome_of("Add `pandas` to x's .venv. Go?\n\nNot added.") == "stopped"
    assert RN.outcome_of("No undoable change set is available yet.") == "stopped"
    assert RN.outcome_of("Undid 2 change steps from the last change set.") == "done"


def test_push_is_logged_and_ends_with_a_note(tmp_path):
    rec = _rec(tmp_path)
    notes = []
    reply = RN.logged_command(rec, "/push", lambda: "✓ pushed 1 commit(s) to `origin/main`.", root=tmp_path,
                              note=RN.push_note, show=notes.append)
    rows = _rows(rec)
    assert reply.startswith("✓") and [rows[0]["kind"], rows[-1]["kind"]] == ["run_start", "run_end"]
    assert rows[-1]["outcome"] == "done" and any(r["kind"] == "handoff" and r["workflow"] == "command" for r in rows)
    assert notes[0].startswith("[command] done: /push") and HN.last(tmp_path).next == "nothing"


def test_undo_is_logged_without_a_note(tmp_path):
    rec = _rec(tmp_path)
    RN.logged_command(rec, "/undo", lambda: "No undoable change set is available yet.")
    rows = _rows(rec)
    assert [r["kind"] for r in rows] == ["run_start", "run_end"] and rows[-1]["outcome"] == "stopped"
    assert HN.last(tmp_path) is None


def test_bang_command_row_has_command_and_exit_code(tmp_path):
    rec = _rec(tmp_path)
    RN.shell_logged(rec, "python -c pass", lambda c: types.SimpleNamespace(exit_code=3, timed_out=False,
                                                                          still_running=False))
    rows = _rows(rec)
    cmd = [r for r in rows if r["kind"] == "command"]
    assert cmd and cmd[0]["command"] == "python -c pass" and cmd[0]["exit_code"] == 3
    assert rows[0]["workflow"] == "command" and rows[-1]["outcome"] == "failed"


def _chat_rows(ws):
    rows = []
    for p in (ws / ".codemitra" / "runs").glob("chat-*.jsonl"):
        rows += [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    return rows


def test_bang_in_the_chat_runs_as_typed_and_is_logged(harness, monkeypatch):  # noqa: F811
    state, ws = harness
    asked = []
    monkeypatch.setattr(main.ui.menu, "choose", lambda console, q, opts, default=None: asked.append(q) or "no")
    Inputs.script = ['! python -c "import sys; sys.exit(4)"', "exit"]
    main._chat()
    rows = _chat_rows(ws)
    cmd = [r for r in rows if r["kind"] == "command"]
    assert cmd and "sys.exit(4)" in cmd[0]["command"] and cmd[0]["exit_code"] not in (0, None)
    assert any(r["kind"] == "run_end" and r["workflow"] == "command" and r["outcome"] == "failed" for r in rows)
    assert not [q for q in asked if "sys.exit" in q]  # run as typed: no question


def test_push_in_the_chat_shows_its_note(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    monkeypatch.setattr(main, "_cmd_github", lambda w, line, ask: "✓ pushed 2 commit(s) to `origin/main`.")
    Inputs.script = ["/push", "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert "[command] done: /push" in out
    rows = _chat_rows(ws)
    assert any(r["kind"] == "run_end" and r.get("command") == "/push" and r["outcome"] == "done" for r in rows)


# ── B. /doctor: npx and uvx ─────────────────────────────────────────────────────────────────────────────────────────

def test_doctor_finds_npx_and_uvx():
    text = doctor.launchers_report(which=lambda n: f"/usr/bin/{n}")
    lines = text.splitlines()
    assert len(lines) == 2 and "`npx`" in lines[0] and "`uvx`" in lines[1] and "Warning" not in text


def test_doctor_missing_launcher_is_a_warning_not_a_failure():
    def which(name):
        if name == "uvx":
            raise OSError("broken PATH")
        return None
    text = doctor.launchers_report(which=which)
    assert text.count("**Warning:**") == 2 and "nodejs.org" in text and "astral.sh/uv" in text
