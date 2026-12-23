"""Audit 2026-12-10, Kaggle in the chat.
E-236: ctrl+c while `/kaggle start` waited left the run unfollowed: the chat never switched to it when it was ready.
E-237: a timed-out Kaggle API call ran in a ThreadPoolExecutor, whose worker is joined at exit: the command hung.
E-238: every push replaced the whole state, so "5. First GPU run" said "not yet" after any run that never got ready.
Also: hints in the chat say `/kaggle …`, not the terminal's `codemitra kaggle …`; an unknown subcommand gets usage."""
import threading
import time

import pytest

from app import kaggle, main, remote
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_kaggle import FakeApi


def _held_back(monkeypatch):
    """Keep only the background Kaggle start from running; every other thread runs."""
    started, real_start = [], threading.Thread.start

    def fake_start(self):
        if self.name == "codemitra-kaggle-start":
            started.append(self)
        else:
            real_start(self)
    monkeypatch.setattr(threading.Thread, "start", fake_start)
    return started


def test_kaggle_start_runs_in_the_background_once(harness, monkeypatch, capsys):  # noqa: F811
    """E-331 (was E-236): a 30-minute queue held the chat until ctrl+c; a second start is not a second follower."""
    monkeypatch.setattr(kaggle, "start", lambda *a, **kw: 1 / 0)  # never called in the chat's own thread
    started = _held_back(monkeypatch)
    Inputs.script = ["/kaggle start", "/kaggle start", "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert len(started) == 1 and "in the background" in out and "starting already: uploading the notebook" in out


def test_kaggle_stop_ends_the_background_start_without_an_error(harness, monkeypatch, capsys):  # noqa: F811
    stopped, seen = threading.Event(), []

    def start(*a, cancel=None, **kw):
        assert cancel.wait(20)
        seen.append("cancelled")
        stopped.set()
        raise kaggle.Cancelled("you stopped it")

    def after_stop():
        assert stopped.wait(20)
        return "hello"
    monkeypatch.setattr(kaggle, "start", start)
    monkeypatch.setattr(kaggle, "stop", lambda echo=print: echo("asked"))
    Inputs.script = ["/kaggle start", "/kaggle stop", after_stop, "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert seen == ["cancelled"] and "no longer waiting" in out and "did not start" not in out


def test_an_old_failed_start_is_not_reported_once_connected(harness, monkeypatch, capsys):  # noqa: F811
    """Live 2026-12-23: "Kaggle is ready", then "Kaggle did not start: getaddrinfo failed" with the next message."""
    failed = threading.Event()

    def start(*a, **kw):
        failed.set()
        raise kaggle.KaggleError("address does not answer")

    def connected():
        assert failed.wait(20)
        for t in threading.enumerate():
            if t.name == "codemitra-kaggle-start":
                t.join(20)
        remote.set_remote("https://k.trycloudflare.com/tok", 262144, "kaggle")
        return "/kaggle start"
    monkeypatch.setattr(kaggle, "start", start)
    Inputs.script = ["/kaggle start", connected, "write the feature", "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert "Kaggle is ready" in out and "did not start" not in out
    remote.clear()


def test_an_unknown_kaggle_subcommand_shows_usage_not_status(harness, monkeypatch, capsys):  # noqa: F811
    called = []
    monkeypatch.setattr(kaggle, "status", lambda echo=print, api=None: called.append(1))
    Inputs.script = ["/kaggle strat", "exit"]
    main._chat()
    assert not called and "/kaggle start" in " ".join(capsys.readouterr().out.split())


def test_kaggle_lines_in_the_chat_use_chat_syntax(capsys):
    main._kaggle_echo("Ready (or now: `codemitra kaggle start`). `codemitra remote off` goes back.")
    out = " ".join(capsys.readouterr().out.split())
    assert "/kaggle start" in out and "codemitra kaggle" not in out and "/kaggle stop" in out
    assert "`" not in out  # code spans are styled, not printed with backticks


def test_a_hung_kaggle_call_times_out_on_a_daemon_thread():
    gate = threading.Event()
    t0 = time.monotonic()
    with pytest.raises(kaggle.KaggleError, match="did not answer"):
        kaggle._timed(gate.wait, 30, timeout=0.3)
    assert time.monotonic() - t0 < 5
    hung = [t for t in threading.enumerate() if t.name == "codemitra-kaggle-call"]
    assert hung and all(t.daemon for t in hung)  # never joined at exit
    gate.set()


def test_first_ready_survives_a_new_push(monkeypatch):
    kaggle.save_state({"ref": "someone/codemitra-gpu-server", "token": "t", "started": 1_796_000_000.0})
    monkeypatch.setattr(kaggle, "quota", lambda api: {"used_h": 1.0, "total_h": 30.0, "left_h": 29.0, "refresh": None})
    monkeypatch.setattr(kaggle, "internet_known", lambda user: True)
    monkeypatch.setattr(kaggle, "granted", lambda api, ref: {"enable_internet": True})
    monkeypatch.setattr(remote, "probe", lambda url, timeout=20: ([{"name": "m"}], ""))
    api = FakeApi([], statuses=["COMPLETE", "ERROR"])  # the old run ended; the new one fails before ready
    with pytest.raises(kaggle.KaggleError):
        kaggle.start("m", echo=lambda s: None, api=api, sleep=lambda s: None, wait_min=0.01)
    state = kaggle.load_state()
    assert "started" not in state and state["first_ready"] == 1_796_000_000.0  # step 5 reads it (checklist)


def test_a_slow_kaggle_check_does_not_hold_the_first_prompt(harness, monkeypatch, tmp_path, capsys):  # noqa: F811
    """E-242: the start's Kaggle check (two 60 s API calls) held the first prompt; now it waits a few seconds."""
    from app import backend
    from tests.test_backend_chat import _key_ready
    backend.save_prefs(kaggle_use="when-needed")
    _key_ready(monkeypatch, tmp_path)
    gate = threading.Event()
    monkeypatch.setattr(kaggle, "readiness", lambda **k: gate.wait(20) or {})
    monkeypatch.setattr(main, "KAGGLE_START_CHECK_S", 0.2)
    Inputs.script = ["exit"]
    t0 = time.monotonic()
    main._chat()
    gate.set()
    assert time.monotonic() - t0 < 15
    assert "did not answer in 0 s" in " ".join(capsys.readouterr().out.split())


def test_commit_flag_is_a_whole_word(harness, monkeypatch):  # noqa: F811
    """E-244: "/commit fix log-gen" turned on --generate (substring "-g") and dropped the message."""
    seen = []
    monkeypatch.setattr(main, "_cmd_commit", lambda ws, llm, **kw: seen.append(kw) or "ok")
    Inputs.script = ["/commit fix log-gen", "/commit -g", "exit"]
    main._chat()
    assert seen[0]["message"] == "fix log-gen" and not seen[0]["generate"]
    assert seen[1]["generate"] and seen[1]["message"] is None


def test_clear_says_what_it_did(harness, capsys):  # noqa: F811
    Inputs.script = ["/clear", "exit"]
    main._chat()
    assert "Conversation cleared" in capsys.readouterr().out


def test_chat_commands_typed_as_text_are_put_in_the_input_box():
    from app.core import intent
    cmds = {"/kaggle", "/status", "/help"}
    assert intent.chat_command("codemitra kaggle status", cmds) == "/kaggle status"
    assert intent.chat_command("kaggle status", cmds) == "/kaggle status"
    assert intent.chat_command("Kaggle", cmds) == "/kaggle"
    assert intent.chat_command("codemitra score --remote", cmds) == ""  # a terminal-only command
    assert intent.chat_command("kaggle is slow today, why?", cmds) == ""
    assert intent.chat_command("help me fix the kaggle bug", cmds) == ""


def test_kaggle_status_typed_without_slash_is_prefilled(harness, capsys):  # noqa: F811
    Inputs.script = ["kaggle status", "exit"]
    main._chat()
    assert "In the chat that is /kaggle status" in " ".join(capsys.readouterr().out.replace("`", "").split())


def test_no_dead_command_in_replies():
    import pathlib
    for f in ("app/commands/status_model.py", "app/commands/approvals.py", "app/main.py"):
        text = pathlib.Path(f).read_text(encoding="utf-8")
        for dead in ("/resources", "/make-space", "agent init", "Use /reset", "Tab to amend"):
            assert dead not in text, (f, dead)


def test_the_header_keeps_the_project_name_and_drops_developer_rows(harness, capsys):  # noqa: F811
    assert main._tail_display("C:/Users/someone/projects/a/very/long/path/to/the/project/calculator_app", 30) \
        .endswith("calculator_app")
    Inputs.script = ["exit"]
    main._chat()
    out = capsys.readouterr().out
    assert "learning" not in out and "dashboard (not running)" not in out
    tips_at = out.rfind("rate an answer")
    assert tips_at > out.rfind("╰")  # the tips line comes after the header box
