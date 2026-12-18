"""W7 Commands (D-111, docs/WORKFLOWS.md "Workflow 5: Commands"): `/new <name>` makes a project (kind, folder, plan,
Enter = go, a passing test, first commit) and the chat moves into it; `/add <library>` previews, asks y/n (default no),
installs with uv and lists it; `/help` shows the 12 most used commands and `/help all` the rest."""
import subprocess

import pytest

from app import main
from app.commands import run_new as RN
from app.core import libs
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_w6_run import Said


@pytest.fixture
def git_identity(monkeypatch):
    for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.com"), ("GIT_COMMITTER_NAME", "t"),
                 ("GIT_COMMITTER_EMAIL", "t@example.com")):
        monkeypatch.setenv(k, v)


@pytest.fixture
def no_uv(monkeypatch):
    """uv and the network stay out: the .venv step is recorded, the test runs in this Python (it has pytest)."""
    calls = []
    monkeypatch.setattr(libs, "create_venv", lambda root: calls.append(("venv", root)) or (True, ""))
    monkeypatch.setattr(libs, "install", lambda root, names: calls.append(("install", list(names))) or (True, ""))
    return calls


def _rows():
    rows = []
    return rows, lambda kind, **f: rows.append({"kind": kind, **f})


def _log(folder):
    return subprocess.run(["git", "log", "--oneline"], cwd=folder, capture_output=True, text=True, timeout=30).stdout


# ── 1. /new ─────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("kind,starter", [("script", "main.py"), ("streamlit", "app.py"),
                                          ("package", "expense_tracker/__main__.py")])
def test_new_makes_a_project_with_a_passing_test_and_a_first_commit(tmp_path, git_identity, no_uv, kind, starter):
    ws = tmp_path / "current"
    ws.mkdir()
    (ws / ".git").mkdir()  # the current folder is a project: the new one goes next to it
    said = Said(yn={"Make it?": True})
    said.io.pick = lambda q, opts, d: said.asked.append(q) or kind
    lines = []
    rows, record = _rows()
    res = RN.cmd_new(ws, "expense-tracker", said.io, record=record, line=lines.append)
    folder = tmp_path / "expense-tracker"
    assert res.ok, res.text
    assert res.folder == folder and (folder / starter).is_file() and (folder / ".gitignore").is_file()
    assert (folder / "README.md").is_file() and (folder / "pyproject.toml").is_file()
    assert "Start expense-tracker" in _log(folder)
    assert said.asked[0] == "What kind of project?" and any("Folder (Enter = " in q for q in said.asked)
    plan = lines[0]
    assert "`git init`" in plan and "uv venv" in plan and "first commit" in plan and str(folder) in plan
    assert ("venv", folder) in no_uv and ("install", ["pytest", "streamlit"] if kind == "streamlit" else ["pytest"]) \
        in no_uv
    assert any(r["kind"] == "new_project_test" and r["ok"] for r in rows)


def test_new_cancelled_makes_nothing(tmp_path, no_uv):
    said = Said(yn={"Make it?": False})
    said.io.pick = lambda q, opts, d: "script"
    res = RN.cmd_new(tmp_path, "todo", said.io)
    assert not res.ok and not (tmp_path / "todo").exists() and no_uv == []


def test_new_refuses_a_folder_that_has_files(tmp_path, no_uv):
    (tmp_path / "todo").mkdir()
    (tmp_path / "todo" / "x.py").write_text("", encoding="utf-8")
    said = Said(yn={"Make it?": True})
    said.io.pick = lambda q, opts, d: "script"
    assert "already exists" in RN.cmd_new(tmp_path, "todo", said.io).text


def test_the_default_folder_is_a_sibling(tmp_path):
    proj = tmp_path / "proj"
    (proj / ".git").mkdir(parents=True)
    assert RN.default_folder(proj, "new") == tmp_path / "new"
    many = tmp_path / "many"
    (many / "game" / "tests").mkdir(parents=True)  # a folder of projects: next to its projects
    assert RN.default_folder(many, "new") == many / "new"


def test_in_the_chat_new_moves_the_chat_into_the_project(harness, monkeypatch, capsys, git_identity, no_uv):  # noqa: F811
    state, ws = harness
    (ws / "game" / "tests").mkdir(parents=True)  # ws is a folder of projects
    (ws / "game" / "main.py").write_text("print('game')\n", encoding="utf-8")
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(main.ui.menu, "choose", lambda c, q, o, default=None: "script" if "kind" in q else "yes")
    monkeypatch.setattr(main.console, "input", lambda prompt="": "")
    Inputs.script = ["/new todo-list", "/try", "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert (ws / "todo-list" / "main.py").is_file() and "Start todo-list" in _log(ws / "todo-list")
    assert "The chat works on todo-list/ now" in out and "(in todo-list)" in out
    assert "Hello, world!" in out  # /try ran the new project, not game/


# ── 2. /add ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_add_previews_asks_installs_and_lists_it(tmp_path, monkeypatch):
    (tmp_path / "requirements.txt").write_text("requests\n", encoding="utf-8")
    monkeypatch.setattr(libs, "venv_python", lambda root: "/p/.venv/python")
    installs = []
    monkeypatch.setattr(libs, "install", lambda root, names: installs.append(names) or (True, ""))
    said = Said(yn={"Go?": True})
    rows, record = _rows()
    reply = RN.cmd_add(tmp_path, "", "pandas", said.io, record=record)
    assert said.asked == [f"Add `pandas` to {tmp_path.name}'s .venv and requirements.txt. Go?"]
    assert installs == [["pandas"]] and reply.startswith("✓")
    assert (tmp_path / "requirements.txt").read_text(encoding="utf-8") == "requests\npandas\n"
    assert rows[0] == {"kind": "add_library", "lib": "pandas", "answer": "yes", "by": "user", "source": "user"}


def test_add_default_is_no_and_unattended_never_installs(tmp_path, monkeypatch):
    monkeypatch.setattr(libs, "install", lambda root, names: 1 / 0)
    monkeypatch.setattr(libs, "create_venv", lambda root: 1 / 0)
    said = Said()  # Enter = the default: no
    assert "Not added." in RN.cmd_add(tmp_path, "", "pandas", said.io)
    assert "no .venv, so one is made first" in said.asked[0]
    quiet = Said(interactive=False)
    assert "Nobody is here" in RN.cmd_add(tmp_path, "", "pandas", quiet.io) and not quiet.asked
    assert not (tmp_path / "requirements.txt").exists()


def test_add_makes_the_venv_first_and_lists_it_in_pyproject(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\ndependencies = [\n    "requests",\n]\n\n'
                                             "[tool.pytest.ini_options]\n", encoding="utf-8")
    made = []
    monkeypatch.setattr(libs, "create_venv", lambda root: made.append(root) or (True, ""))
    monkeypatch.setattr(libs, "install", lambda root, names: (True, ""))
    reply = RN.cmd_add(tmp_path, "", "rich", Said(yn={"Go?": True}).io)
    text = (tmp_path / "pyproject.toml").read_text(encoding="utf-8")
    assert made == [tmp_path] and "listed in pyproject.toml" in reply
    assert 'dependencies = [\n    "requests",\n    "rich",\n]' in text and "[tool.pytest.ini_options]" in text


def test_a_failed_install_lists_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(libs, "venv_python", lambda root: "/p/.venv/python")
    monkeypatch.setattr(libs, "install", lambda root, names: (False, "No solution found for nosuchlib"))
    reply = RN.cmd_add(tmp_path, "", "nosuchlib", Said(yn={"Go?": True}).io)
    assert "failed" in reply and "No solution" in reply and not (tmp_path / "requirements.txt").exists()


@pytest.mark.parametrize("before,after", [
    ('[project]\nname = "x"\ndependencies = []\n', '[project]\nname = "x"\ndependencies = ["rich"]\n'),
    ('[project]\nname = "x"\ndependencies = ["a"]\n', '[project]\nname = "x"\ndependencies = ["a", "rich"]\n'),
    ('[project]\nname = "x"\n\n[tool.x]\n', '[project]\nname = "x"\ndependencies = ["rich"]\n\n[tool.x]\n'),
    ('[project]\nname = "x"\ndependencies = ["Rich>=13"]\n', '[project]\nname = "x"\ndependencies = ["Rich>=13"]\n'),
])
def test_pyproject_dependencies(tmp_path, before, after):
    (tmp_path / "pyproject.toml").write_text(before, encoding="utf-8")
    libs.record_dependency(tmp_path, "rich")
    assert (tmp_path / "pyproject.toml").read_text(encoding="utf-8") == after


def test_in_the_chat_add_is_a_command(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    Inputs.script = ["/add pandas", "exit"]  # no terminal: nothing is asked, nothing installed
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert "Unknown command" not in out and "Not added." in out


# ── 3. /help: the 12 most used; /help all: the rest ─────────────────────────────────────────────────────────────────

def test_help_shows_the_12_most_used_and_help_all_the_rest(capsys):
    assert len(main._HELP_TOP) == 12 and all(any(c[0] == k for c in main._COMMAND_HELP) for k in main._HELP_TOP)
    main._print_help()
    short = capsys.readouterr().out
    shown = [c[0] for c in main._COMMAND_HELP if c[0] in short]
    assert set(main._HELP_TOP) <= set(shown) and "/mcp" not in short and "/help all" in short
    main._print_help(show_all=True)
    every = capsys.readouterr().out
    assert all(c[0] in every for c in main._COMMAND_HELP)


def test_in_the_chat_help_all(harness, capsys):  # noqa: F811
    Inputs.script = ["/help", "/help all", "exit"]
    main._chat()
    out = capsys.readouterr().out
    assert "`/help all` shows all" in out and out.count("/kaggle [start|stop") == 1  # only /help all lists it
