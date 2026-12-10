"""E-235 (audit 2026-12-10): Ctrl+C during `! cmd` or a slash command (/test, /fix, /review, /try, /free, …) was caught by
nothing in the chat loop: typer turned it into exit 130 and CodeMitra closed silently, skipping its exit work. Now it
stops that command, says "Interrupted." and the chat goes on."""
from app import main
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture


def test_ctrl_c_in_a_bang_command_keeps_the_chat(harness, monkeypatch, capsys):  # noqa: F811
    ran = []

    def cmd_run(command, folded=False):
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
