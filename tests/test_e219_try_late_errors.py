"""E-219: an error a running app prints after `/try` returned (a Tkinter callback after a click) went only to its
log; you had to find it and paste it. Now the next message shows it and offers the debug flow."""
from app import main
from app.core import try_app as A
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture

TB = ("Exception in Tkinter callback\nTraceback (most recent call last):\n  File \"gui.py\", line 9, in on_equals\n"
      "    show(evaluate(expr))\nValueError: cannot read 2pi\n")


def test_only_errors_written_after_the_start_are_new(tmp_path):
    log = tmp_path / "app.log"
    log.write_text("started\nTraceback (most recent call last):\nOldError: shown at start\n", encoding="utf-8")
    run = A.follow(A.Watched("running", "ok", log=str(log)), "python gui.py")
    assert A.new_traceback(run) == ""                               # what /try already showed is not new
    with open(log, "a", encoding="utf-8") as fh:
        fh.write("clicked\n" + TB)
    assert "ValueError: cannot read 2pi" in A.new_traceback(run) and "OldError" not in A.new_traceback(run) + ""
    assert A.new_traceback(run) == ""                               # shown once
    assert A.follow(A.Watched("crashed", "x", log=str(log)), "python gui.py") is None


def test_the_next_message_shows_the_apps_late_error_and_offers_the_debug_flow(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    (ws / "main.py").write_text("print('started')\n", encoding="utf-8")
    log = ws / "app.log"

    def fake_watch(start, root, path, *a, **k):
        log.write_text("started\n", encoding="utf-8")
        return A.Watched("running", f"`{start.label}` is running.", "started", str(log))

    def click_then(text):
        def step():
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(TB)
            return text
        return step

    reports = []
    monkeypatch.setattr(A, "watch", fake_watch)
    monkeypatch.setattr(main.ui.menu, "choose", lambda console, q, opts, default=None: "yes")
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)
    import app.core.debug_flow as D
    monkeypatch.setattr(D, "debug", lambda report, ws, llm, **k: reports.append(report) or (None, "", ""))
    Inputs.script = ["/try", click_then("pressing = after 2π does nothing"), "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert "`python main.py` printed an error since it started" in out and "ValueError: cannot read 2pi" in out
    assert len(reports) == 1 and reports[0].startswith("pressing = after 2π does nothing")
    assert "ValueError: cannot read 2pi" in reports[0]
