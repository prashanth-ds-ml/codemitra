"""v1.0 review fixes in Run and Commands (E-300 .. E-315): `/add`, `/new`, `/try`, the replies of `/push` and `/pull`.
No network and no uv: installs are faked; the only processes started are small Python scripts."""
import time
import tomllib

import pytest

from app import main
from app.commands import run_new as RN
from app.core import github as GH
from app.core import libs
from app.core import try_app as TA
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_w6_run import ARGV, FakeProc, Said, _try


def _add(ws, monkeypatch, name="pandas"):
    monkeypatch.setattr(libs, "venv_python", lambda root: "/p/.venv/python")
    installs = []
    monkeypatch.setattr(libs, "install", lambda root, names: installs.append(names) or (True, ""))
    return RN.cmd_add(ws, "", name, Said(yn={"Go?": True}).io), installs


# ── E-300: /add and pyproject.toml ──────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("body,old", [
    ('dependencies = ["uvicorn[standard]", "httpx"]\n', ["uvicorn[standard]", "httpx"]),
    ('dependencies = [\n    "uvicorn[standard]>=0.2",\n    "httpx",\n]\n', ["uvicorn[standard]>=0.2", "httpx"]),
    ('dependencies = [\n    "httpx"  # http, [async]\n]\n', ["httpx"]),
    ('dependencies = [\n    "httpx",  # http\n    # "old",\n]\n', ["httpx"]),
    ("dependencies = [\n]\n", []),
    ('version = "1"\n', []),
])
@pytest.mark.parametrize("head", ["[project]\n", "[project]  # about\n"])
def test_add_keeps_pyproject_valid_and_only_adds_the_library(tmp_path, monkeypatch, head, body, old):
    f = tmp_path / "pyproject.toml"
    f.write_text(head + 'name = "x"\n' + body + "\n[tool.x]\na = 1\n", encoding="utf-8")
    reply, _ = _add(tmp_path, monkeypatch)
    data = tomllib.loads(f.read_text(encoding="utf-8"))
    assert data["project"]["dependencies"] == old + ["pandas"] and data["tool"] == {"x": {"a": 1}}
    assert "listed in pyproject.toml" in reply


@pytest.mark.parametrize("text", [
    '[project]\nname = "x"\ndynamic = ["dependencies"]\n',
    '[project\nname = "x"\n',                                    # not valid before /add either
    '[tool.poetry]\nname = "x"\n\n[tool.poetry.dependencies]\npython = "^3.12"\n',
    'project = { name = "x" }\n',
])
def test_a_pyproject_add_cannot_edit_safely_is_left_alone_and_said(tmp_path, monkeypatch, text):
    f = tmp_path / "pyproject.toml"
    f.write_bytes(text.encode())
    reply, installs = _add(tmp_path, monkeypatch)
    assert f.read_bytes() == text.encode() and installs == [["pandas"]]
    assert reply.startswith("✓") and "not listed" in reply and not (tmp_path / "requirements.txt").exists()


def test_a_pyproject_with_only_tool_settings_leaves_the_list_to_requirements(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text("[tool.ruff]\nline-length = 100\n", encoding="utf-8")
    _add(tmp_path, monkeypatch)
    assert (tmp_path / "pyproject.toml").read_text(encoding="utf-8") == "[tool.ruff]\nline-length = 100\n"
    assert (tmp_path / "requirements.txt").read_text(encoding="utf-8") == "pandas\n"


# ── E-301: requirements.txt as Windows makes it ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,enc", [("flask\r\n".encode("utf-16"), "utf-16"),
                                     (b"\xef\xbb\xbfflask\r\n", "utf-8-sig")])
def test_add_keeps_the_encoding_of_requirements(tmp_path, monkeypatch, raw, enc):
    (tmp_path / "requirements.txt").write_bytes(raw)  # `pip freeze > requirements.txt` in Windows PowerShell
    reply, _ = _add(tmp_path, monkeypatch)
    assert (tmp_path / "requirements.txt").read_bytes().decode(enc) == "flask\r\npandas\r\n"
    assert "listed in requirements.txt" in reply


def test_an_unreadable_requirements_is_left_alone_and_said(tmp_path, monkeypatch):
    (tmp_path / "requirements.txt").write_bytes(b"flask\n# caf\xe9\n")
    reply, _ = _add(tmp_path, monkeypatch)
    assert (tmp_path / "requirements.txt").read_bytes() == b"flask\n# caf\xe9\n" and "not listed" in reply


@pytest.mark.parametrize("name", ["requirements.txt", "pyproject.toml"])
@pytest.mark.parametrize("eol", [b"\n", b"\r\n"])
def test_add_keeps_the_line_endings(tmp_path, monkeypatch, name, eol):
    text = b"flask\nhttpx\n" if name == "requirements.txt" else b'[project]\nname = "x"\ndependencies = [\n    "a",\n]\n'
    (tmp_path / name).write_bytes(text.replace(b"\n", eol))
    _add(tmp_path, monkeypatch)
    after = (tmp_path / name).read_bytes()
    assert b"pandas" in after and after.count(b"\r\n") == (after.count(b"\n") if eol == b"\r\n" else 0)


def test_a_library_listed_with_spaces_is_not_added_twice(tmp_path, monkeypatch):
    f = tmp_path / "pyproject.toml"
    f.write_text('[project]\nname = "x"\ndependencies = ["pandas >= 2"]\n', encoding="utf-8")
    reply, _ = _add(tmp_path, monkeypatch)
    assert "already lists it" in reply and f.read_text(encoding="utf-8").count("pandas") == 1


# ── E-302: /add "pandas>=2" ─────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("typed,want", [('"pandas>=2"', "pandas>=2"), ("'pandas>=2,<3'", "pandas>=2,<3"),
                                        ("pandas >= 2, < 3", "pandas>=2,<3")])
def test_add_takes_a_quoted_name_and_several_limits(tmp_path, monkeypatch, typed, want):
    reply, installs = _add(tmp_path, monkeypatch, typed)
    assert installs == [[want]], reply


@pytest.mark.parametrize("typed", ["numpy pandas", "--index-url=x", "pandas; rm -rf /", "a b >= 2"])
def test_add_still_refuses_what_is_not_one_library(tmp_path, monkeypatch, typed):
    reply, installs = _add(tmp_path, monkeypatch, typed)
    assert reply.startswith("Usage") and installs == []


# ── E-303: a command that runs too long ends with everything it started ─────────────────────────────────────────────

def test_a_timeout_ends_the_whole_tree(tmp_path):
    import sys
    inner = "import time; time.sleep(20)"
    code = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {inner!r}])"
    t0 = time.monotonic()
    ok, out = libs._run([sys.executable, "-c", code], tmp_path, 2)
    assert not ok and "took longer than" in out and time.monotonic() - t0 < 12


# ── E-304: /new ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_unattended_new_never_installs(tmp_path, monkeypatch):
    monkeypatch.setattr(libs, "install", lambda root, names: 1 / 0)
    monkeypatch.setattr(libs, "create_venv", lambda root: 1 / 0)
    res = RN.cmd_new(tmp_path, "todo", Said(interactive=False).io)
    assert not res.ok and "Nobody is here to approve an install" in res.text and "uv pip install pytest" in res.text
    assert (tmp_path / "todo" / "main.py").is_file()
    assert RN.HN.last(tmp_path).status == "stopped"


def test_new_where_a_file_has_that_name(tmp_path):
    (tmp_path / "todo").write_text("notes", encoding="utf-8")
    res = RN.cmd_new(tmp_path, "todo", Said().io)
    assert not res.ok and "already exists" in res.text and (tmp_path / "todo").read_text(encoding="utf-8") == "notes"


# ── E-305: Ctrl+C while /try watches ────────────────────────────────────────────────────────────────────────────────

def test_ctrl_c_while_watching_stops_the_app(tmp_path, monkeypatch):
    import sys
    (tmp_path / "main.py").write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    started = []
    real = TA.subprocess.Popen

    class Popen(real):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            started.append(self)

    def stop(_s):
        raise KeyboardInterrupt

    monkeypatch.setattr(TA.subprocess, "Popen", Popen)
    monkeypatch.setattr(TA.time, "sleep", stop)
    with pytest.raises(KeyboardInterrupt):
        TA.watch(TA.Start([sys.executable, "main.py"], "python main.py"), tmp_path, tmp_path / "a.log")
    monkeypatch.undo()
    try:
        started[0].wait(timeout=10)  # the app (started[0]) ended
    finally:
        started[0].kill()


def test_ctrl_c_in_the_page_check_stops_the_app(tmp_path, monkeypatch):
    from app.core import page_check
    _, _, stops = _streamlit_app(tmp_path, monkeypatch, lambda log: TA.Watched(
        "running", "running", "", str(log), url="http://127.0.0.1:9", proc=FakeProc()))

    def stop(url, shot):
        raise KeyboardInterrupt

    monkeypatch.setattr(page_check, "run", stop)
    with pytest.raises(KeyboardInterrupt):
        RN.cmd_try(tmp_path, "", "", Said().io, choice={}, say=lambda t: None)
    assert stops == [1]


# ── E-306: a second /try while the first app runs ───────────────────────────────────────────────────────────────────

def _two_apps(harness, monkeypatch, answer):  # noqa: F811
    state, ws = harness
    (ws / "game.py").write_text("if __name__ == '__main__':\n    pass\n", encoding="utf-8")
    stopped, asked, n = [], [], []

    def fake_watch(start, root, log, *a, **k):
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("", encoding="utf-8")
        n.append(1)
        proc = FakeProc()
        proc.n = len(n)
        return TA.Watched("running", f"`{start.label}` is running.", "", str(log), proc=proc)

    def stop(self):
        stopped.append(self.proc.n)
        self.proc.code = 1
        return True

    monkeypatch.setattr(TA, "watch", fake_watch)
    monkeypatch.setattr(TA.Running, "stop", stop)
    monkeypatch.setattr(main.ui.menu, "choose", lambda c, q, o, default=None: asked.append(q) or answer(len(asked)))
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)
    Inputs.script = ["/try", "/try", "exit"]
    main._chat()
    return [q for q in asked if "still running" in q], stopped


def test_a_second_try_asks_about_the_first_app(harness, monkeypatch):  # noqa: F811
    asked, stopped = _two_apps(harness, monkeypatch, lambda n: "yes")
    assert len(asked) == 2 and stopped == [1, 2]


def test_a_kept_first_app_is_asked_about_when_you_leave(harness, monkeypatch):  # noqa: F811
    asked, stopped = _two_apps(harness, monkeypatch, lambda n: "no" if n == 1 else "yes")
    assert len(asked) == 3 and sorted(stopped) == [1, 2]


# ── E-307: "try it with <words>" ────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text", ["try it with a larger font", "run it with the new changes", "start this with a plan",
                                  "open it with chrome", "run it with data.csv and a bigger window"])
def test_words_are_not_arguments(text):
    assert TA.args_request(text) == ""


@pytest.mark.parametrize("text,want", [
    ("run it with data.csv", "/try data.csv"), ("run it with data.csv out.csv", "/try data.csv out.csv"),
    ("run it with --rows 5.", "/try --rows 5"), ("run it with --name bob", "/try --name bob"),
    ("run it with 'my file.csv'", "/try 'my file.csv'"), ("run it with rows=5", "/try rows=5"),
    ("run it with in/data", "/try in/data"), ("run it with 5", "/try 5")])
def test_arguments_are_arguments(text, want):
    assert TA.args_request(text) == want


# ── E-308: a start command that does not start ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("typo", ["pythn my_app.py", "python my_ap.py"])
def test_a_mistyped_start_is_asked_again(tmp_path, typo):
    (tmp_path / "my_app.py").write_text("print('hello')\n", encoding="utf-8")
    res, *_ = _try(tmp_path, said=Said(texts=[typo]))
    assert res.state in ("error", "crashed") and not TA.load_project(tmp_path).get("start")
    res, out, _, said = _try(tmp_path, said=Said(texts=["python my_app.py"]))
    assert said.asked and res.state == "exited" and TA.load_project(tmp_path)["start"] == "python my_app.py"


def test_a_saved_start_that_no_longer_starts_is_forgotten(tmp_path):
    TA.save_project(tmp_path, start="pythn my_app.py")
    _try(tmp_path)
    assert not TA.load_project(tmp_path).get("start")


def test_a_start_that_crashes_in_your_code_is_remembered(tmp_path):
    (tmp_path / "my_app.py").write_text("1 / 0\n", encoding="utf-8")
    res, *_ = _try(tmp_path, said=Said(texts=["python my_app.py"]))
    assert res.state == "crashed" and TA.load_project(tmp_path)["start"] == "python my_app.py"


@pytest.mark.parametrize("text", ['{"start": 5}', '{"last": {"start": "python main.py", "args": 7}}', "[]"])
def test_a_damaged_project_file_does_not_stop_try(tmp_path, text):
    (tmp_path / "main.py").write_text(ARGV, encoding="utf-8")
    (tmp_path / ".codemitra").mkdir()
    (tmp_path / ".codemitra" / "project.json").write_text(text, encoding="utf-8")
    res, out, *_ = _try(tmp_path)
    assert res.state == "exited" and "args: []" in out[0]


def test_arguments_with_a_secret_are_not_saved(tmp_path):
    (tmp_path / "main.py").write_text(ARGV, encoding="utf-8")
    secret = "hunter" + "2pw"
    lines = []
    res, out, *_ = _try(tmp_path, f"--token {secret}", line=lines.append)
    assert secret in out[0], "the app itself still gets it"
    for f in (tmp_path / ".codemitra").glob("*.json*"):
        assert secret not in f.read_text(encoding="utf-8"), f.name
    assert any("not remembered" in x for x in lines)


# ── E-309: a missing library, also when the app keeps running ───────────────────────────────────────────────────────

def _streamlit_app(tmp_path, monkeypatch, first):
    (tmp_path / "app.py").write_text("import streamlit as st\nimport plotly\n", encoding="utf-8")
    monkeypatch.setattr(libs, "venv_python", lambda root: "/fake/.venv/python")
    installs, runs, stops = [], [], []
    monkeypatch.setattr(libs, "install", lambda root, names: installs.append(names) or (True, ""))
    monkeypatch.setattr(TA.Running, "stop", lambda self: stops.append(1) or True)

    def fake_watch(start, root, log, *a, **k):
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("", encoding="utf-8")
        runs.append(start.label)
        return first(log) if len(runs) == 1 else TA.Watched("running", "running", "", str(log), proc=FakeProc())

    monkeypatch.setattr(TA, "watch", fake_watch)
    return installs, runs, stops


def test_a_running_app_that_misses_a_library_offers_the_install(tmp_path, monkeypatch):
    tb = (f'Traceback (most recent call last):\n  File "{tmp_path / "app.py"}", line 2, in <module>\n    import plotly\n'
          "ModuleNotFoundError: No module named 'plotly'")
    installs, runs, stops = _streamlit_app(tmp_path, monkeypatch, lambda log: TA.Watched(
        "running", "running but printed an error:", tb, str(log), tb, proc=FakeProc()))
    res, _, _, said = _try(tmp_path, said=Said(yn={"Install plotly?": True}), debug=lambda r: 1 / 0)
    assert installs == [["plotly"]] and len(runs) == 2 and stops == [1], "the first one is stopped before the rerun"
    assert res.state == "running" and not res.watched.traceback and not any("debug flow" in q for q in said.asked)


def test_a_library_missing_only_when_the_page_loads_offers_the_install(tmp_path, monkeypatch):
    from app.core import page_check
    tb = (f'Traceback (most recent call last):\n  File "{tmp_path / "app.py"}", line 2, in <module>\n    import plotly\n'
          "ModuleNotFoundError: No module named 'plotly'")
    installs, runs, stops = _streamlit_app(tmp_path, monkeypatch, lambda log: TA.Watched(
        "running", "running", "", str(log), url="http://127.0.0.1:9", proc=FakeProc()))
    monkeypatch.setattr(page_check, "run", lambda url, shot: page_check.PageCheck(True, "t", 5))
    monkeypatch.setattr(TA, "new_traceback", lambda run: tb)
    said = Said(yn={"Install plotly?": True})
    RN.cmd_try(tmp_path, "", "", said.io, choice={}, say=lambda t: None)
    assert installs == [["plotly"]] and len(runs) == 2 and stops == [1]


def test_a_failed_install_leaves_the_running_app_alone(tmp_path, monkeypatch):
    tb = (f'Traceback (most recent call last):\n  File "{tmp_path / "app.py"}", line 2, in <module>\n    import plotly\n'
          "ModuleNotFoundError: No module named 'plotly'")
    installs, runs, stops = _streamlit_app(tmp_path, monkeypatch, lambda log: TA.Watched(
        "running", "running but printed an error:", tb, str(log), tb, proc=FakeProc()))
    monkeypatch.setattr(libs, "install", lambda root, names: (False, "no network"))
    res, out, *_ = _try(tmp_path, said=Said(yn={"Install plotly?": True}))
    assert stops == [] and len(runs) == 1 and res.running is not None and "failed" in out[0]


def test_streamlit_itself_missing_offers_the_install(tmp_path, monkeypatch):
    installs, runs, _ = _streamlit_app(tmp_path, monkeypatch, lambda log: TA.Watched(
        "crashed", "failed (exit 1):", r"C:\p\.venv\Scripts\python.exe: No module named streamlit", str(log)))
    _try(tmp_path, said=Said(yn={"Install streamlit?": True}))
    assert installs == [["streamlit"]] and len(runs) == 2


# ── E-310: what /push and /pull say happened ────────────────────────────────────────────────────────────────────────

ST = {"repo": True, "branch": "main", "remote": "origin", "url": "u", "dirty": [], "fetched": True, "upstream":
      "origin/main", "ahead": [], "behind": [], "tracking": True}


@pytest.mark.parametrize("change,push,pull", [
    ({"repo": False}, "stopped", "stopped"),
    ({"branch": ""}, "stopped", None),
    ({"remote": ""}, None, "stopped"),
    ({"fetched": False, "fetch_error": "x"}, "failed", "failed"),
    ({"behind": ["a"]}, "stopped", None),
    ({"behind": ["a"], "dirty": ["f.py"]}, "stopped", None),
    ({}, "stopped", "done"),
    ({"dirty": ["f.py"]}, "stopped", None),
    ({"ahead": ["a"], "behind": ["b"]}, "stopped", "stopped"),
])
def test_a_push_or_pull_that_did_nothing_is_not_done(change, push, pull):
    st = {**ST, **change}
    if push:
        assert RN.outcome_of(GH.push_preview(st, "me")[0]) == push
    if pull:
        assert RN.outcome_of(GH.pull_preview(st, "me")[0]) == pull


@pytest.mark.parametrize("ok,want", [(True, "done"), (False, "failed")])
def test_a_pull_is_judged_by_its_result_not_its_preview(monkeypatch, tmp_path, ok, want):
    from app.commands import git_cmds
    monkeypatch.setattr(GH, "account", lambda: "")
    monkeypatch.setattr(GH, "token", lambda name: "")
    monkeypatch.setattr(GH, "state", lambda ws, tok="", fetch=True: {**ST, "behind": ["a fix the failed login"]})
    monkeypatch.setattr(GH, "git", lambda *a, **k: (ok, "error: x"))
    assert RN.outcome_of(git_cmds._cmd_github(str(tmp_path), "/pull", ask=lambda q: False)) == want
