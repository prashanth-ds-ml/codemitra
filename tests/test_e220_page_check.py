"""E-220: `/try` saw crashes and tracebacks but not a web page that is broken in the browser (an error in its own
JavaScript, a request that 404s, a blank page). A headless browser now loads the page and says what went wrong."""
import socket
import subprocess
import sys
import time

import pytest

from app import main
from app.core import page_check as P
from app.core import try_app as A
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture

BROKEN = """<html><head><title>Calc</title></head><body><h1>Calculator</h1>
<script>fetch('/missing.json'); undefinedFunction();</script></body></html>"""
GOOD = "<html><head><title>Calc</title></head><body><h1>Calculator</h1></body></html>"


def _browser_ready() -> bool:
    r = P.run("data:text/html,<p>x</p>", __import__("pathlib").Path(__import__("tempfile").mkdtemp()) / "x.png")
    return not r.skipped


needs_browser = pytest.mark.skipif(not _browser_ready(), reason="Playwright or its browser is not installed here")


@pytest.fixture
def server(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    proc = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=tmp_path,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    yield f"http://127.0.0.1:{port}/"
    proc.kill()


@needs_browser
def test_a_broken_page_shows_its_script_error_and_failed_request(tmp_path, server):
    (tmp_path / "index.html").write_text(BROKEN, encoding="utf-8")
    r = P.run(server, tmp_path / "shots" / "p.png")
    assert not r.ok and r.title == "Calc" and r.text_chars > 0
    assert any("undefinedFunction" in e for e in r.errors)
    assert any("/missing.json" in f and "404" in f for f in r.failed)
    assert (tmp_path / "shots" / "p.png").is_file() and "failed request" in r.text()


@needs_browser
def test_a_working_page_passes_and_a_blank_one_is_named(tmp_path, server):
    (tmp_path / "index.html").write_text(GOOD, encoding="utf-8")
    assert P.run(server, tmp_path / "a.png").ok
    (tmp_path / "index.html").write_text("<html><body></body></html>", encoding="utf-8")
    blank = P.run(server, tmp_path / "b.png")
    assert not blank.ok and "looks blank" in blank.text()


@needs_browser
def test_a_canvas_game_with_no_text_is_not_blank(tmp_path, server):
    """Live 2026-12-06: neon_chomp's index.html draws the whole game on a canvas: 0 characters, not blank."""
    (tmp_path / "index.html").write_text(
        "<html><body style='background:#000'><canvas id=c width=200 height=200></canvas><script>"
        "const x=document.getElementById('c').getContext('2d');x.fillStyle='#ff0';x.fillRect(20,20,50,50);"
        "</script></body></html>", encoding="utf-8")
    r = P.run(server, tmp_path / "c.png")
    assert r.ok and r.text_chars == 0 and not r.blank and "blank" not in r.text()


def test_without_playwright_the_check_is_skipped_and_says_how_to_add_it():
    r = P.PageCheck(False, skipped=f"Playwright is not installed for CodeMitra ({P.INSTALL_HINT})")
    assert r.text().startswith("Page check skipped") and "--with playwright" in r.text()


def test_try_checks_a_web_app_and_shows_the_server_error_the_page_caused(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    (ws / "app.py").write_text("print('serving')\n", encoding="utf-8")
    log = ws / "app.log"
    tb = "Traceback (most recent call last):\n  File \"app.py\", line 9, in calc\nZeroDivisionError: division by zero\n"

    def fake_watch(start, root, path, *a, **k):
        log.write_text(" * Running on http://127.0.0.1:5000\n", encoding="utf-8")
        return A.Watched("running", f"`{start.label}` is running.", "serving", str(log), "", "http://127.0.0.1:5000")

    def fake_check(url, shot, **k):
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(tb)                                      # the page's request made the server fail
        return P.PageCheck(False, title="Calc", text_chars=40, failed=["POST http://127.0.0.1:5000/calculate 500"])

    asked = []
    monkeypatch.setattr(A, "watch", fake_watch)
    monkeypatch.setattr(P, "run", fake_check)
    monkeypatch.setattr(main.ui.menu, "choose", lambda console, q, opts, default=None: asked.append(q) or "no")
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)
    Inputs.script = ["/try", "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert "1 failed request(s)" in out and "/calculate 500" in out
    assert "printed an error while the page loaded" in out and "ZeroDivisionError" in out
    assert asked == ["It printed an error. Fix it with the debug flow?"]
