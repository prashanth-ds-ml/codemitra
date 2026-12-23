"""E-235 (audit 2026-12-10): Ctrl+C during `! cmd` or a slash command (/test, /fix, /review, /try, /free, …) was caught by
nothing in the chat loop: typer turned it into exit 130 and CodeMitra closed silently, skipping its exit work. Now it
stops that command, says "Interrupted." and the chat goes on."""
from app import main
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture


def test_ctrl_c_in_a_bang_command_keeps_the_chat(harness, monkeypatch, capsys):  # noqa: F811
    ran = []

    def cmd_run(command, folded=False, **kw):  # W9: the chat passes its recorder
        ran.append(command)
        if len(ran) == 1:
            raise KeyboardInterrupt
    monkeypatch.setattr(main, "_cmd_run", cmd_run)
    Inputs.script = ["! sleep 100", "! echo after", "exit"]
    main._chat()  # returns normally: the chat was not closed by the first Ctrl+C
    out = " ".join(capsys.readouterr().out.split())
    assert ran == ["sleep 100", "echo after"]
    assert "Interrupted." in out


def test_ctrl_c_in_a_slash_command_keeps_the_chat(harness, monkeypatch, capsys):  # noqa: F811
    calls = []

    def free(*a, **kw):
        calls.append(1)
        raise KeyboardInterrupt
    monkeypatch.setattr(main, "_cmd_free", free)
    Inputs.script = ["/free", "exit"]
    main._chat()
    assert calls and "Interrupted." in " ".join(capsys.readouterr().out.split())


def test_esc_on_the_write_approval_is_a_plain_no():
    """E-243: Esc on "Apply this edit?" asked "why?" as if the user had picked "No, and tell why"."""
    from app import main

    def never():
        raise AssertionError("asked why")
    assert main._edit_answer(None, never) == "no: "
    assert main._edit_answer("no", lambda: " use a dataclass ") == "no: use a dataclass"
    assert main._edit_answer("all", never) == "all"


def test_leaving_asks_nothing(harness, monkeypatch, capsys):  # noqa: F811
    """D-113 (was E-247): the exit no longer asks for a rating, so there is no key to wait for; /rate does it."""
    def never(*a, **k):
        raise AssertionError("the exit waited for a key")
    monkeypatch.setattr(main.ui.keys, "one_key", never)
    Inputs.script = ["hello there", "/rate 4", "/rate great", "/quit"]
    main._chat()
    out = capsys.readouterr().out
    assert "Bye." in out and "4/5 noted" in out and "from 1 (bad) to 5" in out
