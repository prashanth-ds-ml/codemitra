"""D-104 B4: a backup before a model-run shell command changes files, so /undo and rollback take it back."""
import subprocess
from types import SimpleNamespace

import pytest

from app import memory
from app.agents import filesystem
from app.core import chat as C
from app.core import shell_backup as SB
from app.core import tools as T
from app.core.score import _run_shell

SCRIPT = (
    "from pathlib import Path\n"
    "Path('a.txt').write_bytes(b'changed by the command\\n')\n"
    "Path('bin.dat').write_bytes(b'\\x00\\xff new')\n"
    "Path('b.txt').unlink()\n"
    "Path('c.txt').write_bytes(b'created\\n')\n"
)
A_OLD = b"line one\r\nline two\r\n"   # CRLF: restored byte for byte
BIN_OLD = b"\x00\x01\x02\xfe\xff"
B_OLD = b"to be deleted\n"


def _git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, timeout=30)


def _project(root, git: bool):
    (root / "mod.py").write_text(SCRIPT, encoding="utf-8")
    (root / "a.txt").write_bytes(b"committed\n" if git else A_OLD)
    (root / "b.txt").write_bytes(B_OLD)
    (root / "bin.dat").write_bytes(BIN_OLD)
    if git:
        _git(root, "init", "-q")
        _git(root, "config", "core.autocrlf", "false")
        _git(root, "add", "mod.py", "a.txt", "b.txt")
        _git(root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "init")
        (root / "a.txt").write_bytes(A_OLD)  # an uncommitted change: the stash commit must hold it


def _session(root):
    hooks = C.Hooks(stream=lambda chunks, step=1: SimpleNamespace(message=None, text="", stopped=False, printed=True),
                    show=lambda *a: None, confirm=lambda *a: True, run_shell=_run_shell(root),
                    web_search=lambda q: "", fetch_url=lambda u: "", mcp_find=lambda q: "", mcp_call=lambda *a: "")
    s = C.ChatSession(workspace=root, llm=object(), hooks=hooks, mode="auto")
    s.ws.journal = []
    return s


def _assert_restored(root):
    assert (root / "a.txt").read_bytes() == A_OLD
    assert (root / "bin.dat").read_bytes() == BIN_OLD
    assert (root / "b.txt").read_bytes() == B_OLD
    assert not (root / "c.txt").exists()


@pytest.mark.parametrize("git", [True, False])
@pytest.mark.parametrize("undo", ["rollback", "slash_undo"])
def test_a_command_s_changes_are_undone(tmp_path, git, undo):
    root = tmp_path / "proj"
    root.mkdir()
    _project(root, git)
    s = _session(root)
    out, ok = s._run_tool("run_command", {"command": "python mod.py"}, None)
    assert ok, out
    assert (root / "c.txt").exists() and not (root / "b.txt").exists()
    assert "backup: 4 file(s)" in out
    assert {T.Path(e["path"]).name for e in s.ws.journal} == {"a.txt", "bin.dat", "b.txt", "c.txt"}
    assert not (root / ".codemitra" / "backup").exists()  # the copies are removed once the entries hold the bytes
    if undo == "rollback":
        assert T.rollback(s.ws.journal) == 4
    else:  # the /undo path: the turn's journal saved as the last change set, then undone
        memory.record_last_change_set(str(root), {"entries": list(s.ws.journal)})
        assert filesystem.undo_last_change_set(str(root)).startswith("Undid 4")
    _assert_restored(root)


def test_too_large_project_runs_without_a_backup(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    root.mkdir()
    _project(root, git=False)
    monkeypatch.setattr(SB, "MAX_FILES", 2)
    s = _session(root)
    out, ok = s._run_tool("run_command", {"command": "python mod.py"}, None)
    assert ok, out
    assert (root / "c.txt").exists()  # the command still ran
    assert "no backup: project too large" in out
    assert s.ws.journal == []
    assert not (root / ".codemitra" / "backup").exists()


def test_a_read_only_command_takes_no_snapshot(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    root.mkdir()
    _project(root, git=True)
    taken = []
    real = SB.take
    monkeypatch.setattr(SB, "take", lambda r: taken.append(r) or real(r))
    s = _session(root)
    for cmd in ("git status", "ls", "git log --oneline", "pip list"):
        assert SB.read_only(cmd), cmd
    s._run_tool("run_command", {"command": "git status"}, None)
    assert taken == []
    s._run_tool("run_command", {"command": "python mod.py"}, None)  # a command that may write: snapshot
    assert len(taken) == 1
    assert not SB.read_only("git checkout -- a.txt") and not SB.read_only("python mod.py")
