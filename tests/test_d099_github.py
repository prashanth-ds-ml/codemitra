"""D-099: push and pull with the GitHub account the official MCP server signs in with (live 2026-12-05: gh's
active account, kprashanth-ai, could not push the user's repos; git used it because nothing chose the account).
The remote here is a local bare repository: the same git commands, no network."""
import json
import subprocess

import pytest

from app import main
from app import mcp as M
from app.core import github as GH
from app.core import intent


def g(cwd, *args):
    p = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "init.defaultBranch=main", *args],
                       cwd=cwd, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def commit(repo, name, text="x"):
    (repo / name).write_text(text, encoding="utf-8")
    g(repo, "add", name)
    g(repo, "commit", "-m", f"add {name}")


@pytest.fixture
def repos(tmp_path):
    """origin (bare, the 'GitHub'), mine (a clone with one pushed commit), theirs (another clone)."""
    origin = tmp_path / "origin.git"
    g(tmp_path, "init", "--bare", str(origin))
    mine = tmp_path / "mine"
    g(tmp_path, "clone", str(origin), str(mine))
    g(mine, "checkout", "-b", "main")
    commit(mine, "a.txt")
    g(mine, "push", "-u", "origin", "main")
    theirs = tmp_path / "theirs"
    g(tmp_path, "clone", str(origin), str(theirs))
    return origin, mine, theirs


def test_plain_push_and_pull_requests_are_the_commands():
    for text in ("push", "push it to github", "please push my changes", "git push", "Push to GitHub.",
                 "lets push the code", "can you push everything to origin"):
        assert intent.git_command(text) == "/push", text
    for text in ("pull", "pull the latest", "git pull", "pull from github please", "pull the latest changes"):
        assert intent.git_command(text) == "/pull", text
    for text in ("push the button colour change into settings", "pull request for the login bug",
                 "why did the push fail", "add a push notification", "pull the data from the api"):
        assert intent.git_command(text) == "", text


def test_push_sends_the_new_commits(repos):
    origin, mine, _ = repos
    commit(mine, "b.txt")
    st = GH.state(mine)
    text, verdict = GH.push_preview(st, "someone")
    assert verdict == "go" and "1 commit(s)" in text and "add b.txt" in text and "as **someone**" in text
    ok, out = GH.push(mine, st, "")
    assert ok, out
    assert "add b.txt" in g(origin, "log", "--oneline", "main")


def test_nothing_to_push_and_behind_stops(repos):
    _, mine, theirs = repos
    assert GH.push_preview(GH.state(mine), "")[1] == "nothing"
    commit(theirs, "c.txt")
    g(theirs, "push")
    commit(mine, "d.txt")
    text, verdict = GH.push_preview(GH.state(mine), "")
    assert verdict == "stop" and "/pull" in text


def test_pull_fast_forwards(repos):
    _, mine, theirs = repos
    commit(theirs, "c.txt")
    g(theirs, "push")
    st = GH.state(mine)
    text, verdict = GH.pull_preview(st, "")
    assert verdict == "go" and "add c.txt" in text
    ok, out = GH.pull(mine, st, "")
    assert ok and (mine / "c.txt").is_file()
    assert GH.pull_preview(GH.state(mine), "")[1] == "nothing"


def test_pull_never_merges_when_both_sides_moved(repos):
    _, mine, theirs = repos
    commit(theirs, "c.txt")
    g(theirs, "push")
    commit(mine, "d.txt")
    head = g(mine, "rev-parse", "HEAD")
    text, verdict = GH.pull_preview(GH.state(mine), "")
    assert verdict == "stop" and "your call" in text
    assert g(mine, "rev-parse", "HEAD") == head


def test_a_new_branch_is_pushed_with_its_upstream(repos):
    origin, mine, _ = repos
    g(mine, "checkout", "-b", "feature")
    commit(mine, "f.txt")
    st = GH.state(mine)
    assert st["tracking"] is False and GH.push_preview(st, "")[1] == "go"
    assert GH.push(mine, st, "")[0]
    assert "add f.txt" in g(origin, "log", "--oneline", "feature")
    assert GH.state(mine)["tracking"] is True


def test_uncommitted_changes_are_named_not_pushed(repos):
    _, mine, _ = repos
    commit(mine, "b.txt")
    (mine / "draft.txt").write_text("wip", encoding="utf-8")
    text, verdict = GH.push_preview(GH.state(mine), "")
    assert verdict == "go" and "uncommitted" in text and "draft.txt" in text
    (mine / "a.txt").write_text("changed", encoding="utf-8")      # " M a.txt": first line starts with a space
    assert GH.state(mine)["dirty"][0] == "a.txt"                   # was "txt"-cut ("pp/core/…" live)


def test_git_gets_the_chosen_accounts_token(monkeypatch, tmp_path):
    """The root cause: without GH_TOKEN, gh's credential helper hands git the machine's active account."""
    seen = {}

    def run(args, **kw):
        seen["env"] = kw["env"]
        return subprocess.CompletedProcess(args, 0, "", "")
    monkeypatch.setattr(GH.subprocess, "run", run)
    GH.git(tmp_path, ["push"], "tok-of-prashanth")
    assert seen["env"]["GH_TOKEN"] == "tok-of-prashanth" and seen["env"]["GIT_TERMINAL_PROMPT"] == "0"


def test_share_pushes_the_logs_as_the_same_account(monkeypatch, tmp_path):
    from app.core import share
    seen = []
    monkeypatch.setattr(GH, "token", lambda name=None: "tok-of-prashanth")
    monkeypatch.setattr(share.subprocess, "run",
                        lambda args, **kw: seen.append((args[1], kw.get("env"))) or subprocess.CompletedProcess(args, 0, "", ""))
    share._git(["push", "--quiet"], tmp_path)
    share._git(["add", "people"], tmp_path)
    assert seen[0][1]["GH_TOKEN"] == "tok-of-prashanth" and seen[1][1] is None   # only the network call


def test_the_account_is_the_mcp_servers_and_use_switches_both(monkeypatch):
    assert GH.account() == ""                                     # built-in default: gh's active account
    monkeypatch.setattr(GH, "accounts", lambda: ["kprashanth-ai", "prashanth-ds-ml"])
    assert "not logged in" in GH.use("nobody")
    assert "prashanth-ds-ml" in GH.use("prashanth-ds-ml")
    assert GH.account() == "prashanth-ds-ml"
    entry = json.loads(M.user_config_path().read_text(encoding="utf-8"))["mcpServers"]["github"]
    assert entry["env_commands"]["GITHUB_TOKEN"] == "gh auth token -u prashanth-ds-ml"
    spec = M.find(M.discover(None), "github")                     # the MCP server keeps its URL and allow list
    assert spec.url.startswith("https://api.githubcopilot.com") and "get_*" in spec.allow


def test_push_in_the_chat_asks_first(repos, monkeypatch):
    origin, mine, _ = repos
    monkeypatch.setattr(GH, "account", lambda: "")
    monkeypatch.setattr(GH, "token", lambda name=None: "")
    commit(mine, "b.txt")
    assert main._cmd_github(str(mine), "/push", ask=lambda q: False) == "Not pushed."
    assert "add b.txt" not in g(origin, "log", "--oneline", "main")
    assert "pushed 1 commit" in main._cmd_github(str(mine), "/push", ask=lambda q: True)
    assert "add b.txt" in g(origin, "log", "--oneline", "main")


def test_a_named_account_without_a_gh_login_says_so(repos, monkeypatch):
    _, mine, _ = repos
    monkeypatch.setattr(GH, "account", lambda: "ghost")
    monkeypatch.setattr(GH, "token", lambda name=None: "")
    assert "gh auth login" in main._cmd_github(str(mine), "/pull", ask=lambda q: True)
