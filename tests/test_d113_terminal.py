"""D-113, the terminal experience of v1.0: type while it works, the live steps, the welcome, suggestions, the menu,
a quick exit, themes, going back to an earlier message, reads on one line."""
import pathlib
import threading
import time

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk
from rich.console import Console

from app import main, ui
from app.core import after_exit, handoff_note, resume, rewind
from app.core import loop as L
from app.core import tools as T
from app.core.cli import EventPrinter
from app.ui import input as uin
from app.ui import keys, prefs, suggest, theme, work
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_chat_core import Model, tc
from tests.test_ui_input import ENTER, ESC, fake_keys, run_prompt
from tests.test_v1_plan_chat import chat  # noqa: F401 - a real git project and a scripted planner


@pytest.fixture(autouse=True)
def _clean():
    yield
    theme.use("phosphor")
    keys.use(None)
    work.Working.active = None


def term():
    return ui.apply(Console(record=True, width=100, color_system=None))


def plain(renderable):
    c = term()
    c.print(renderable)
    return c.export_text()


# ── typing while it works ────────────────────────────────────────────────────

def read(seq, on_esc=None):
    store = keys.TypeAhead()
    keys.read_pending(store, **fake_keys(seq), on_esc=on_esc)
    return store


def test_enter_lines_a_message_up_and_the_rest_stays_a_draft():
    store = keys.TypeAhead()
    for part in ("run the tests\r", "\r", "and th"):  # typed one key at a time: nothing waits behind the Enter
        keys.read_pending(store, **fake_keys(part))
    assert store.queue == ["run the tests"] and store.text == "and th"
    assert store.next() == "run the tests" and store.next() == "" and store.take_text() == "and th"


def test_a_pasted_block_is_one_message():
    store = read("Traceback:\r\tline 1\rValueError\r")
    assert store.queue == ["Traceback:\n    line 1\nValueError"]


def test_up_takes_the_last_message_back_and_other_arrows_do_nothing():
    store = read("first\r")
    keys.read_pending(store, **fake_keys("\xe0P\xe0H"))   # ↓, then ↑
    assert store.queue == [] and store.text == "first"
    assert read("ab\x08c").text == "ac"


def test_keys_typed_before_a_question_never_answer_it(monkeypatch):
    """The Enter waiting in the console approved the next command."""
    waiting = fake_keys("yes do it\r")
    monkeypatch.setattr(keys, "_console_keys", lambda: (waiting["getch"], waiting["kbhit"]))
    store = keys.TypeAhead()
    keys.use(store)
    left = []

    def menu(options, start):
        left.append(waiting["kbhit"]())
        return 1
    assert ui.menu.choose(term(), "Run this command?", [("y", "Yes"), ("n", "No")], runner=menu) == "n"
    assert left == [False] and store.queue == ["yes do it"]


def test_esc_during_a_tool_stops_the_next_model_call(monkeypatch):
    store = read(ESC)
    assert store.stop_asked
    with keys.KeyWatcher(store, **fake_keys("")) as w:
        assert w.stop.is_set() and not store.stop_asked


def test_the_chat_sends_lined_up_messages_in_order_and_keeps_the_draft(harness, monkeypatch, capsys):  # noqa: F811
    seen, sent = [], []
    real = main.ui.stream_reply

    def reply(console, chunks, **kw):
        if not seen:
            for k in ("two\r", "/rate 5\r", "half a thou"):
                keys.read_pending(keys.current(), **fake_keys(k))
        seen.append(1)
        return real(console, chunks, **kw)
    monkeypatch.setattr(main.ui, "stream_reply", reply)
    monkeypatch.setattr(Inputs, "remember", lambda self, t: sent.append(t), raising=False)
    Inputs.script = ["one", "exit"]
    main._chat()
    out = capsys.readouterr().out
    assert sent == ["two", "/rate 5"] and "› two" in out and "5/5 noted" in out
    assert Inputs.defaults == ["", "half a thou"]          # the box opened twice; the draft waits in it


def test_after_an_error_nothing_lined_up_is_sent_by_itself(harness, monkeypatch, capsys):  # noqa: F811
    def boom(console, chunks, **kw):
        keys.read_pending(keys.current(), **fake_keys("delete the old files\r"))
        raise RuntimeError("broken")
    monkeypatch.setattr(main.ui, "stream_reply", boom)
    monkeypatch.setattr(Inputs, "remember", lambda self, t: pytest.fail("sent"), raising=False)
    Inputs.script = ["one", "exit"]
    main._chat()
    assert Inputs.defaults[-1] == "delete the old files"


# ── the live part ────────────────────────────────────────────────────────────

def test_the_live_part_shows_the_steps_what_it_does_and_what_you_typed():
    steps = work.Steps([("T1", "Settings page"), ("T2", "Save the choice"), ("T3", "Tests")])
    store = keys.TypeAhead()
    store.queue, store.text = ["also add a reset button"], "and"
    w = work.Working(term(), "Building", steps=steps, store=store, on_esc=lambda: None)
    steps.start("T1")
    steps.end("T1", "done")
    steps.start("T2")
    w.say(work.label_for("edit_file", {"path": "settings.py"}))
    out = plain(w)
    assert "✓ 1 Settings page" in out and "◐ 2 Save the choice" in out and "○ 3 Tests" in out
    assert "Editing settings.py" in out and "esc to stop" in out
    assert "next: also add a reset button" in out and "› and" in out


def test_a_long_plan_shows_the_steps_around_the_current_one():
    steps = work.Steps([(f"T{i}", f"step {i}") for i in range(1, 21)])
    steps.start("T12")
    out = "\n".join(t.plain for t in steps.lines())
    assert "◐ 12 step 12" in out and "before" in out and "more" in out and len(out.splitlines()) <= 10


def test_the_plan_runner_says_how_each_step_ended(tmp_path):
    """The real runner, a scripted model: T1 passes, T2 fails, T3 needs T2 and is skipped."""
    plan = ("## Tasks\n\n### T1: one\n- Files: a.py\n- Do: x\n- Done when: `python -c \"open('a.py')\"` passes\n- Needs: -\n\n"
            "### T2: two\n- Files: b.py\n- Do: x\n- Done when: `python -c \"open('no.py')\"` passes\n- Needs: -\n\n"
            "### T3: three\n- Files: c.py\n- Do: x\n- Done when: `python -c \"open('a.py')\"` passes\n- Needs: T2\n")
    got = []
    ws = T.Workspace(tmp_path)
    from tests.test_core import Scripted, call, tool_msg
    L.run_plan(plan, ws, Scripted(tool_msg(call("write_file", 1, path="a.py", content="x = 1\n")),
                                  *[tool_msg(call("finish", n, summary="ok")) for n in range(2, 20)]),
               full_test_command="python -c \"open('a.py')\"", git=False, max_steps=3,
               on_event=lambda e: got.append((e.data["id"], e.data["status"])) if e.kind == "task_end" else None)
    assert got[0] == ("T1", "passed") and got[1][0] == "T2" and got[1][1] != "passed" and got[2] == ("T3", "skipped")


def test_a_question_takes_the_live_part_off_the_screen_and_back():
    with work.Working(term(), "Building") as w:
        assert w._live is not None
        with work.hold():
            assert w._live is None
        assert w._live is not None
        with work.Working(w.console, "Running tests"):
            assert w._live is None
        assert w._live is not None
    assert w._live is None and work.Working.active is None


def test_the_live_part_goes_away_when_stopped():
    with pytest.raises(KeyboardInterrupt):
        with work.Working(term(), "Building") as w:
            raise KeyboardInterrupt
    assert w._live is None and work.Working.active is None


def test_esc_stops_a_workflow_like_ctrl_c(monkeypatch):
    monkeypatch.setattr(keys, "_is_console", lambda: True)
    hit = threading.Event()
    with keys.KeyWatcher(keys.TypeAhead(), on_esc=hit.set, poll=0.01, **fake_keys("x\x1b\x1b")):
        assert hit.wait(2)


def test_ctrl_c_between_the_parts_of_a_plan_keeps_the_chat(chat, monkeypatch, capsys):  # noqa: F811
    """E-317: the final checks of a build had no handler: Ctrl+C there closed CodeMitra."""
    from app.core import handoff_note as hn

    def stop(*a, **k):
        raise KeyboardInterrupt
    monkeypatch.setattr(hn, "save", stop)
    chat["talk"]("/do add a report", "/rate 3")
    out = capsys.readouterr().out
    assert "Interrupted." in out and "3/5 noted" in out


def test_a_stopped_build_never_says_it_passed(chat, monkeypatch, capsys):  # noqa: F811
    """E-318 (seen in a real console): esc in a build wrote "all tasks passed" and "failed: 0 of 0 tasks"."""
    from app.core import specs

    def build(plan_text, ws, llm, on_event=None, **kw):
        first, second = L.parse_plan(plan_text)[1][:2]
        for kind, d in (("task", {"id": first.id, "title": first.title}),
                        ("task_end", {"id": first.id, "status": "passed"}),
                        ("task", {"id": second.id, "title": second.title})):
            on_event(L.Event(kind, d))
        raise KeyboardInterrupt
    monkeypatch.setattr(L, "run_plan", build)
    monkeypatch.setattr(specs, "verify", lambda *a: pytest.fail("checks ran after you stopped it"))
    st = chat["talk"]("/do add a report")
    note = handoff_note.last(st["ws"])
    resume_md = (st["ws"] / ".codemitra" / "resume.md").read_text(encoding="utf-8")
    assert note.status == "stopped" and note.not_checked[1] == "1 of 2 steps finished" and "stopped it at T2" in note.not_checked[0]
    assert "all tasks passed" not in resume_md + capsys.readouterr().out and "T1 ✓" in resume_md
    assert "you stopped it at T2" in resume_md


# ── reads on one line ────────────────────────────────────────────────────────

def test_reads_become_one_line_and_come_before_what_follows():
    c = term()
    p = EventPrinter(c)
    for name in ("a.py", "b.py", "a.py"):
        p(L.Event("tool", {"name": "read_file", "args": {"path": name}}))
        p(L.Event("result", {"name": "read_file", "args": {"path": name}, "output": "x\ny", "ok": True}))
    p(L.Event("result", {"name": "read_file", "args": {"path": "no.py"}, "output": "✗ No file", "ok": False}))
    out = c.export_text()
    assert "Read 2 files" in out and "a.py, b.py" in out and out.index("2 files") < out.index("no.py")
    assert out.count("✓") == 1 and out.count("✗") == 1


def test_the_chat_shows_held_reads_even_when_the_turn_breaks(harness, monkeypatch, capsys):  # noqa: F811
    _, ws = harness
    (ws / "app.py").write_text("x = 1\n")
    model = Model(AIMessage(content="", tool_calls=[tc("look_at_code", 1, what="app")]),
                  AIMessage(content="", tool_calls=[tc("read_file", 2, path="app.py")]))
    turns = []

    def turn(self, messages, **kw):
        self.hooks.show("read_file", {"path": "app.py"}, "x = 1", True)
        turns.append(1)
        raise RuntimeError("broken")
    monkeypatch.setattr(main, "get_local_llm", lambda *a, **k: model)
    from app.core.chat import ChatSession
    for name in ("phased", "converse", "turn", "reply", "explain"):
        monkeypatch.setattr(ChatSession, name, turn)
    Inputs.script = ["what is in app.py", "exit"]
    main._chat()
    assert turns and "Read app.py" in capsys.readouterr().out


# ── the start ────────────────────────────────────────────────────────────────

def test_last_time_is_the_newest_note_with_its_next_step(tmp_path):
    assert resume.last_time(tmp_path) == []
    now = time.time()
    handoff_note.save(tmp_path, handoff_note.Note("change", "failed", "add dark mode", next="read the report", t=now - 60))
    lines = resume.last_time(tmp_path, now)
    assert lines[0].startswith("Last time (") and "add dark mode → ✗ not finished" in lines[0]
    assert lines[1] == "Next: read the report"
    handoff_note.save(tmp_path, handoff_note.Note("fix", "done", "the crash", next="nothing", t=now))
    assert len(resume.last_time(tmp_path, now)) == 1 and "✓ done" in resume.last_time(tmp_path, now)[0]


def test_days_are_counted_by_the_calendar_also_over_new_year():
    def at(*a):
        return time.mktime((*a, 0, 0, 0, 0, -1))
    assert resume._ago(at(2027, 1, 1, 9), at(2027, 1, 1, 22)) == "today 09:00"
    assert resume._ago(at(2026, 12, 31, 23), at(2027, 1, 1, 1)) == "yesterday"
    assert resume._ago(at(2026, 12, 30, 23), at(2027, 1, 2, 1)) == "3 days ago"


def test_the_start_welcomes_you_back_and_suggests(harness, monkeypatch, capsys):  # noqa: F811
    _, ws = harness
    handoff_note.save(ws, handoff_note.Note("change", "done", "add dark mode", next="/try"))
    seen = []
    monkeypatch.setattr(main.ui, "UiState", lambda **k: seen.append(uin.UiState(**k)) or seen[-1])
    Inputs.script = [lambda: seen.append(seen[0].suggestion) or "exit"]
    main._chat()
    out = capsys.readouterr().out
    assert "add dark mode → ✓ done" in out and "tip: " in out and seen[1] == "where did we stop?"
    assert prefs.load()["starts"] == 1


def test_every_tip_names_a_command_that_exists():
    import re
    known = {w for c in main._COMMAND_HELP for w in re.findall(r"/[\w-]+", c[0])}
    said = {w for t in ui.header.TIPS for w in re.findall(r"(?<!\w)/[a-z]+", t)}
    assert said and said <= known
    assert ui.header.tip(0).plain != ui.header.tip(1).plain and ui.header.tip(len(ui.header.TIPS)).plain == ui.header.tip(0).plain


# ── suggestions ──────────────────────────────────────────────────────────────

def test_suggestions_follow_the_facts():
    assert suggest.at_start(has_past_work=True, has_files=True) == "where did we stop?"
    assert suggest.at_start(has_past_work=False, has_files=False) == ""
    after = dict(files_changed=1, tests_run=1, last_test_ok=True)
    assert suggest.after_turn(**after) == "/diff"
    assert suggest.after_turn(**{**after, "last_test_ok": False}) == "fix the failing test"
    assert suggest.after_turn(**{**after, "tests_run": 0, "last_test_ok": None}) == "/test"
    assert suggest.after_turn(files_changed=0, tests_run=0, last_test_ok=None) == ""
    assert suggest.after_workflow("change", "failed") == "/last" and suggest.after_workflow("change", "done") == "/try"


@pytest.mark.parametrize("key", ["\t", "\x1b[C"])
def test_tab_or_right_takes_the_suggestion_and_only_enter_sends(tmp_path, key):
    text, _ = run_prompt(key + " now" + ENTER, tmp_path, uin.UiState(suggestion="run it"))
    assert text == "run it now"


def test_typing_ignores_the_suggestion(tmp_path):
    text, _ = run_prompt("hello" + ENTER, tmp_path, uin.UiState(suggestion="run it"))
    assert text == "hello"
    assert "run it" in uin.placeholder(uin.UiState(suggestion="run it"))[0][1]


def test_esc_esc_on_the_empty_line_goes_back(tmp_path):
    text, _ = run_prompt(ESC + ESC, tmp_path)
    assert text == "/rewind"


# ── commands ─────────────────────────────────────────────────────────────────

def words(text):
    from prompt_toolkit.document import Document
    comp = uin.CodeMitraCompleter(list(main._COMMAND_HELP), None, main._HELP_TOP)
    return [c.text.strip() for c in comp.get_completions(Document(text), None)]


def test_the_menu_finds_a_command_by_any_part_of_it():
    assert words("/")[:3] == ["/help", "/plan", "/do"] or words("/")[0] == "/help"
    assert set(words("/")[:12]) <= {w for t in main._HELP_TOP for w in __import__("re").findall(r"/[\w-]+", t)} | {"/do"}
    assert "/undo" in words("/ndo") and "/theme" in words("/colour") and words("/th")[0] in ("/think", "/theme")
    assert len(words("/")) == len(set(words("/")))


def test_help_all_shows_every_command_once_in_groups():
    rows = [c for _, group in main._help_groups() for c in group]
    assert sorted(rows) == sorted(main._COMMAND_HELP) and [t for t, _ in main._help_groups()][-1] != "More"


def test_a_mistyped_command_is_offered_not_run(harness, capsys):  # noqa: F811
    Inputs.script = ["/udno", "?", "exit"]
    main._chat()
    out = capsys.readouterr().out
    assert "Did you mean" in out and Inputs.defaults[1] == "/undo" and "Undid" not in out
    assert "Take the grey suggestion" in out               # ? shows the keys


# ── themes ───────────────────────────────────────────────────────────────────

def _contrast(a, b):
    def lum(h):
        v = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def test_every_theme_has_every_colour_and_the_new_ones_are_readable():
    for scheme in theme.SCHEMES.values():
        assert scheme.keys() == theme.PHOSPHOR.keys()
    for name in ("light", "contrast"):
        s = theme.SCHEMES[name]
        for part in ("text", "dim", "faint", "accent", "ok", "err", "info", "you"):
            assert _contrast(s[part], s["bg"]) >= 4.5, (name, part)
        assert _contrast(s["ok"], s["add_bg"]) >= 4.5 and _contrast(s["err"], s["del_bg"]) >= 4.5


def test_theme_changes_the_running_chat_and_is_kept(harness, capsys):  # noqa: F811
    Inputs.script = ["/theme light", "/theme purple", "exit"]
    main._chat()
    assert theme.P == theme.LIGHT and prefs.load()["theme"] == "light" and "No theme purple" in capsys.readouterr().out
    assert main.console.get_style("m.accent").color.name == theme.LIGHT["accent"]
    theme.use("phosphor")
    ui.apply(Console())
    assert theme.name() == "light"


# ── leaving ──────────────────────────────────────────────────────────────────

def test_leaving_hands_the_model_work_to_the_background(harness, monkeypatch, capsys):  # noqa: F811
    from app.core import threads
    jobs = []
    monkeypatch.setattr(after_exit, "start", lambda job: jobs.append(job) or True)
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(threads, "summarize", lambda *a, **k: pytest.fail("the exit waited for the model"))
    Inputs.script = ["hello there", "exit"]
    main._chat()
    assert len(jobs) == 1 and pathlib.Path(jobs[0]["record"]).is_file() and jobs[0]["model"] == "mimo-v2.6:9b"
    import json
    json.dumps(jobs[0])
    assert "saved · 1 message" in capsys.readouterr().out


def test_nothing_was_said_so_nothing_runs_after(harness, monkeypatch):  # noqa: F811
    monkeypatch.setattr(after_exit, "start", lambda job: pytest.fail("started"))
    Inputs.script = ["/help", "exit"]
    main._chat()


def test_the_background_work_does_each_part_even_when_one_fails(tmp_path, monkeypatch):
    from app.core import dashboard, threads
    from app.core.loop import Recorder
    rec = Recorder(tmp_path / "chat-1.jsonl", traces=False)
    rec.write("session")
    for n, said in ((1, "make it blue"), (2, "no, that is wrong, still red")):
        rec.write("turn_start", turn=n, user=said)
        rec.write("turn_end", turn=n, text=f"answer {n}")
    monkeypatch.setattr(threads, "summarize", lambda *a: (_ for _ in ()).throw(RuntimeError("no model")))
    monkeypatch.setattr(dashboard, "build", lambda: (tmp_path / "d.html", {}))
    done = after_exit.run({"record": str(rec.path), "threads": True, "ctx": {"session_id": "s1"}},
                          llm=type("M", (), {"invoke": lambda self, m: AIMessage(content='[{"n": 1, "verdict": "bad", '
                                                                                        '"why": "still red"}]')})())
    assert done["threads"] == "failed: RuntimeError" and done["dashboard"].endswith("d.html")
    rows = rec.path.read_text(encoding="utf-8")
    assert '"model_labels"' in rows and '"session_id": "s1"' in rows
    assert isinstance(prefs.load()["review_waiting"], int)


def test_the_next_start_leaves_a_record_the_background_is_on(tmp_path):
    import json
    import os
    rec = tmp_path / "chat.jsonl"
    assert not after_exit.busy(rec)
    after_exit._marker().parent.mkdir(parents=True, exist_ok=True)
    after_exit._marker().write_text(json.dumps({"record": str(rec), "t": time.time(), "pid": os.getpid()}))
    assert after_exit.busy(rec) and not after_exit.busy(tmp_path / "other.jsonl")
    after_exit._marker().write_text(json.dumps({"record": str(rec), "t": time.time() - 9999, "pid": os.getpid()}))
    assert not after_exit.busy(rec)


# ── /rewind ──────────────────────────────────────────────────────────────────

def _change(ws, name, new):
    w = T.Workspace(ws, journal=[])
    if (ws / name).exists():
        T.read_file(w, name)
    T.write_file(w, name, new)
    return w.journal


@pytest.fixture
def two_changes(harness, monkeypatch):  # noqa: F811
    """A chat whose first message writes a.py and whose second changes it and adds b.py."""
    from app.core.chat import ChatSession, TurnResult
    _, ws = harness
    st = {"ws": ws, "sent": [], "answers": [], "asked": []}

    def turn(self, messages, *a, **kw):
        self.turn_no += 1
        st["sent"].append([m.content for m in messages[1:]])
        n = len(st["sent"])
        journal = _change(ws, "a.py", f"x = {n}\n") + (_change(ws, "b.py", "y = 1\n") if n == 2 else []) if n < 3 else []
        messages.append(AIMessage(content=f"answer {n}"))
        return TurnResult(text=f"answer {n}", steps=1, journal=journal)
    for name in ("phased", "converse", "turn", "reply", "explain"):
        monkeypatch.setattr(ChatSession, name, turn)

    def choose(console, q, options, default=None, **k):
        st["asked"].append((q, [o[0] for o in options], default))
        return st["answers"].pop(0) if st["answers"] else default
    monkeypatch.setattr(main.ui.menu, "choose", choose)
    return st


def test_rewind_takes_files_and_conversation_back(two_changes, capsys):
    st = two_changes
    st["answers"] = ["1", "both"]
    Inputs.script = ["write the first thing", "write the second thing", "/rewind", "another way", "exit"]
    main._chat()
    ws = st["ws"]
    assert (ws / "a.py").read_text() == "x = 1\n" and not (ws / "b.py").exists()
    assert st["sent"][2] == ["write the first thing", "answer 1", "another way"]
    assert "write the second thing" in Inputs.defaults       # back in the box, to change and send again


def test_rewind_only_the_conversation_leaves_the_files(two_changes):
    st = two_changes
    st["answers"] = ["0", "chat"]
    Inputs.script = ["write the first thing", "write the second thing", "/rewind", "fresh", "exit"]
    main._chat()
    assert (st["ws"] / "a.py").read_text() == "x = 2\n" and st["sent"][2] == ["fresh"]


def test_rewind_names_your_own_later_edits_and_does_not_default_to_losing_them(two_changes):
    st = two_changes

    def edit_then_rewind():
        (st["ws"] / "a.py").write_text("x = 2\nmine = 1\n")
        return "/rewind"
    st["answers"] = ["0"]
    Inputs.script = ["write the first thing", "write the second thing", edit_then_rewind, "exit"]
    main._chat()
    q, options, default = st["asked"][-1]
    assert "Your own later edits in a.py would be lost" in q and default == "chat" and "both" in options
    assert "mine = 1" in (st["ws"] / "a.py").read_text()


def test_after_clear_only_files_can_go_back(two_changes):
    st = two_changes
    st["answers"] = ["0", None]
    Inputs.script = ["write the first thing", "/clear", "/rewind", "exit"]
    main._chat()
    assert st["asked"][-1][1] == ["files"]


def test_edited_since_ignores_line_endings(tmp_path):
    f = tmp_path / "a.py"
    f.write_bytes(b"x = 1\r\n")
    change = [{"path": str(f), "after": "x = 1\n"}]
    assert rewind.edited_since(change) == []
    f.unlink()
    assert rewind.edited_since(change) == ["a.py (deleted)"]


# ── the note ─────────────────────────────────────────────────────────────────

def test_the_note_card_says_how_it_ended_and_leaves_empty_lines_out():
    note = handoff_note.Note("fix", "done", "the crash", changed=["a.py"], next="/diff")
    assert [x.strip() for x in ui.note_card(handoff_note.short(note)).plain.splitlines()] == \
        ["✓ Done · the crash", "Changed: a.py", "Next: /diff"]


def test_the_answer_shows_what_was_read_first():
    c = term()
    order = []
    ui.stream_reply(c, iter([AIMessageChunk(content="Hi "), AIMessageChunk(content="there")]),
                    before_answer=lambda: order.append(c.export_text(clear=False)), under=lambda speed: [])
    assert order == [""] and "Hi there" in c.export_text()


# ── a big folder, and a sign of life from Enter on (E-320, E-321) ────────────────────────────────────────────

def test_a_big_folder_is_not_read_for_the_turn_record(tmp_path, monkeypatch):
    """E-320 (live, 2026-12-23): 75,000 files were read before the first answer, for a result that was thrown away."""
    from app.core import turnfacts as TF
    monkeypatch.setattr(TF, "MAX_FILES", 3)
    monkeypatch.setattr(TF, "MAX_LISTED", 6)
    for d in "abcd":
        (tmp_path / d).mkdir()
        for n in range(3):
            (tmp_path / d / f"{n}.txt").write_text(d * n)
    monkeypatch.setattr(pathlib.Path, "read_bytes", lambda self: pytest.fail(f"read {self}"))
    snap = TF.snapshot(tmp_path)
    assert set(snap) == {"_tree", "_count", "_more"} and snap["_count"] < 12  # the listing stops too
    assert TF.snapshot(tmp_path) == snap


def test_a_snapshot_reads_a_limited_amount_and_still_sees_a_change(tmp_path, monkeypatch):
    from app.core import turnfacts as TF
    monkeypatch.setattr(TF, "MAX_READ_BYTES", 10)
    (tmp_path / "a.txt").write_text("x" * 8)
    (tmp_path / "b.txt").write_text("y" * 8)
    cache = {}
    first = TF.snapshot(tmp_path, cache)
    assert first["a.txt"] == TF.text_hash("x" * 8) and first["b.txt"].startswith("big-")
    assert TF.snapshot(tmp_path, cache) == first  # nothing changed, so nothing looks changed
    (tmp_path / "b.txt").write_text("z" * 9)
    assert TF.changed_between(first, TF.snapshot(tmp_path, cache)) == ["b.txt"]


def test_a_search_that_stops_early_says_so(tmp_path, monkeypatch):
    """E-321: in a big folder a search ran for minutes; now it stops, and never reads like "it is not there"."""
    (tmp_path / "a.py").write_text("needle = 1\n")
    (tmp_path / "pic.png").write_bytes(b"\0needle")
    (tmp_path / "log.txt").write_text("needle\n" * 20)
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "b.py").write_text("needle\n")
    ws = T.Workspace(tmp_path)
    monkeypatch.setattr(T, "SEARCH_MAX_BYTES", 50)
    out = T.search(ws, "needle")
    assert out.startswith("a.py:1: needle = 1\n(1 file over 5 MB not searched") and "b.py" not in out and "pic" not in out
    assert "log.txt:1" in T.search(ws, "needle", "log.txt")
    monkeypatch.setattr(T, "SEARCH_SECONDS", -1)
    out = T.search(ws, "needle")
    assert "so far" in out and "Not everything was searched" in out


def test_a_question_inside_a_question_brings_the_live_line_back_once():
    w = work.Working(Console(file=open("nul" if work.keys.sys.platform == "win32" else "/dev/null", "w", encoding="utf-8"),
                             force_terminal=True), "Working", store=keys.TypeAhead())
    with w:
        first = w._live
        with work.hold():
            with work.hold():
                assert w._live is None
            assert w._live is None  # the outer question is still open
            with work.Working(w.console, "Running", store=w.store):
                assert w._live is None
            assert w._live is None
        assert w._live is not None and w._live is not first
    assert w._live is None and work.Working.active is None


def test_the_live_line_is_on_from_enter_to_the_end_of_the_turn(harness, monkeypatch):  # noqa: F811
    """E-320: the work before the first model call showed nothing at all, so the chat looked dead."""
    from app.core import turnfacts as TF
    seen, real = [], TF.snapshot

    def snapshot(*a, **kw):
        seen.append(work.Working.active.label if work.Working.active else None)
        return real(*a, **kw)
    monkeypatch.setattr(TF, "snapshot", snapshot)
    Inputs.script = ["hello there", "exit"]
    main._chat()
    assert seen == ["Getting ready", "Working"] and work.Working.active is None
