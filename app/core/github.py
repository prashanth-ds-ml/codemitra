"""D-099: push and pull with your GitHub account, the one GitHub's official MCP server signs in with.

One setting, one account: the `github` MCP server's token command (`gh auth token -u <account>` in
~/.codemitra/mcp.json). `/github use <account>` sets it. The MCP server (GitHub's own) uses that token for GitHub's side
(who you are, a new repo, issues, PRs); git uses the same token for push and pull, given to gh's git credential helper
as GH_TOKEN for that one command, so the account gh has active for the rest of the machine never matters (live
2026-12-05: gh's active account could not push to the user's repos).

Why git and not the MCP for push / pull: the MCP server has no pull, and its `push_files` writes new commits on
GitHub from file contents, apart from your local history. Your commits go up as they are only through git.

Safe by design: push asks first (what goes where, as whom) and never forces; pull only fast-forwards, and stops with
the reason when both sides have new commits or your changes are in the way. Every git and gh call has a timeout.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from app.plural import counted

GIT_TIMEOUT_S = 120        # fetch, push, pull over the network
GH_TIMEOUT_S = 15          # gh auth token / status: local
_ACCOUNT = re.compile(r"(?:^|\s)-u\s+(\S+)")
_GH_ACCOUNT = re.compile(r"account\s+(\S+)")


# ── the account ──────────────────────────────────────────────────────────────────────────────────────────────────
def _gh(args: list[str]) -> tuple[bool, str]:
    exe = shutil.which("gh")
    if not exe:
        return False, "GitHub CLI (gh) is not installed"
    try:
        p = subprocess.run([exe, *args], capture_output=True, text=True, timeout=GH_TIMEOUT_S, encoding="utf-8",
                           errors="replace", env={**os.environ, "GH_TOKEN": "", "GITHUB_TOKEN": ""})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def account() -> str:
    """The account CodeMitra uses on GitHub ("" = whichever account gh has active)."""
    from app import mcp as M
    spec = M.find(M.discover(None), "github")
    return (_ACCOUNT.search(spec.env_commands.get("GITHUB_TOKEN", "")) or [None, ""])[1] if spec else ""


def accounts() -> list[str]:
    """The GitHub accounts gh is logged in to on this machine."""
    ok, out = _gh(["auth", "status"])
    return list(dict.fromkeys(_GH_ACCOUNT.findall(out))) if out else []


def use(name: str) -> str:
    """Make `name` the account for the MCP server and for push / pull."""
    from app import mcp as M
    have = accounts()
    if name not in have:
        return (f"`{name}` is not logged in with gh here (logged in: {', '.join(have) or 'none'}). Run "
                f"`gh auth login` in a terminal first, then `/github use {name}`.")
    path = M.user_config_path()
    data = M._load_json(path, {}) if path.is_file() else {}
    entry = dict((data.get("mcpServers") or {}).get("github") or {})
    entry["env_commands"] = {**(entry.get("env_commands") or {}), "GITHUB_TOKEN": f"gh auth token -u {name}"}
    data.setdefault("mcpServers", {})["github"] = entry
    M._save_json(path, data)
    M._env_command_cache.clear()
    return f"GitHub account set to **{name}** (the MCP server and push / pull use it)."


def token(name: str | None = None) -> str:
    name = account() if name is None else name
    ok, out = _gh(["auth", "token", *(["-u", name] if name else [])])
    return out.strip() if ok and out.strip() and " " not in out.strip() else ""


def whoami(workspace) -> tuple[str, str]:
    """(login, problem) from GitHub's MCP server: proves the token works, not just that it exists."""
    import json

    from app import mcp as M
    try:
        r = M.call_tool(workspace, "github", "get_me", {})
    except Exception as exc:  # noqa: BLE001 - offline, a broken config: a line, never a crash
        return "", f"{type(exc).__name__}: {exc}"
    if not r.ok:
        return "", r.text[:200]
    try:
        return str(json.loads(r.text).get("login") or ""), ""
    except ValueError:
        return "", r.text[:200]


# ── git with that account ────────────────────────────────────────────────────────────────────────────────────────
def _env(tok: str) -> dict:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}  # never hang on a password prompt
    if tok:
        env["GH_TOKEN"] = tok  # gh's git credential helper hands this token to git
    return env


def git(root, args: list[str], tok: str = "", timeout: int = GIT_TIMEOUT_S) -> tuple[bool, str]:
    try:
        p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace", env=_env(tok))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"git {args[0]} did not finish: {type(exc).__name__}"
    return p.returncode == 0, (p.stdout + p.stderr).rstrip()  # rstrip: `status --porcelain` lines start with a space


def state(root, tok: str = "", fetch: bool = True) -> dict:
    """Branch, remote, upstream, uncommitted files, commits ahead / behind (after a fetch)."""
    root = Path(root)
    ok, inside = git(root, ["rev-parse", "--is-inside-work-tree"], timeout=30)
    if not ok or inside != "true":
        return {"repo": False}
    _, branch = git(root, ["branch", "--show-current"], timeout=30)
    _, remotes = git(root, ["remote"], timeout=30)
    remote = "origin" if "origin" in remotes.split() else (remotes.split() or [""])[0]
    _, url = git(root, ["remote", "get-url", remote], timeout=30) if remote else (False, "")
    _, dirty = git(root, ["status", "--porcelain"], timeout=30)
    out = {"repo": True, "branch": branch, "remote": remote, "url": url if remote else "",
           "dirty": [line[3:] for line in dirty.splitlines() if line.strip()], "fetched": None,
           "upstream": "", "ahead": [], "behind": []}
    if not remote or not branch:
        return out
    if fetch:
        out["fetched"], out["fetch_error"] = git(root, ["fetch", remote], tok)
    ok, up = git(root, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"], timeout=30)
    if not ok:
        ok, _ = git(root, ["rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{branch}"], timeout=30)
        up = f"{remote}/{branch}" if ok else ""
        out["tracking"] = False
    else:
        out["tracking"] = True
    out["upstream"] = up
    base = up or ""
    if base:
        _, a = git(root, ["log", "--oneline", f"{base}..HEAD"], timeout=30)
        _, b = git(root, ["log", "--oneline", f"HEAD..{base}"], timeout=30)
        out["ahead"], out["behind"] = a.splitlines(), b.splitlines()
    else:
        _, a = git(root, ["log", "--oneline", "-n", "50"], timeout=30)
        out["ahead"] = a.splitlines()
    return out


def _who(name: str) -> str:
    return f" as **{name}**" if name else " with gh's active account"


def push_preview(st: dict, name: str) -> tuple[str, str]:
    """(text, verdict): verdict is "go", "nothing" or "stop"."""
    if not st.get("repo"):
        return "This folder is not a git repository (`git init` first).", "stop"
    if not st.get("branch"):
        return "No branch is checked out (a detached HEAD): check out a branch first.", "stop"
    if not st.get("remote"):
        return "This repository has no remote yet.", "no_remote"
    if st.get("fetched") is False:
        return f"Could not reach `{st['remote']}`: {st.get('fetch_error', '')[:300]}", "stop"
    lines = []
    if st["dirty"]:
        lines.append(f"{counted(len(st['dirty']), 'uncommitted change')} stay here (only commits are pushed; `/commit` "
                     f"first to include them): {', '.join(st['dirty'][:5])}{' …' if len(st['dirty']) > 5 else ''}")
    if st["behind"]:
        return "\n".join(lines + [f"`{st['upstream']}` has {counted(len(st['behind']), 'commit')} you don't have: `/pull` "
                                  "first, then push."]), "stop"
    if not st["ahead"]:
        return "\n".join(lines + [f"Nothing to push: `{st['branch']}` matches `{st['upstream']}`."]), "nothing"
    target = st["upstream"] or f"{st['remote']}/{st['branch']} (new on GitHub)"
    shown = "\n".join(f"  {c}" for c in st["ahead"][:10]) + (f"\n  … {len(st['ahead']) - 10} more"
                                                               if len(st["ahead"]) > 10 else "")
    return "\n".join(lines + [f"Push {counted(len(st['ahead']), 'commit')} from `{st['branch']}` to `{target}`"
                              f"{_who(name)} ({st['url']}):", "```", shown, "```"]), "go"


def push(root, st: dict, tok: str) -> tuple[bool, str]:
    args = ["push"] + (["-u", st["remote"], st["branch"]] if not st.get("tracking") else [])
    ok, out = git(root, args, tok)
    if ok:
        return True, f"✓ pushed {counted(len(st['ahead']), 'commit')} to `{st['remote']}/{st['branch']}`."
    hint = " (that account may not have write access to this repository: `/github use <account>`)" \
        if re.search(r"403|denied|not found|Authentication failed", out, re.I) else ""
    return False, f"Push failed{hint}:\n```\n{out[-1200:]}\n```"


def pull_preview(st: dict, name: str) -> tuple[str, str]:
    if not st.get("repo"):
        return "This folder is not a git repository.", "stop"
    if not st.get("remote"):
        return "This repository has no remote: nothing to pull from.", "stop"
    if st.get("fetched") is False:
        return f"Could not reach `{st['remote']}`: {st.get('fetch_error', '')[:300]}", "stop"
    if not st.get("upstream"):
        return f"`{st['branch']}` is not on `{st['remote']}` yet: nothing to pull (`/push` puts it there).", "nothing"
    if not st["behind"]:
        return f"Up to date: `{st['branch']}` has everything in `{st['upstream']}`.", "nothing"
    if st["ahead"]:
        return (f"Both sides have new commits ({len(st['ahead'])} here, {len(st['behind'])} on `{st['upstream']}`). "
                "I only fast-forward, so I stopped: merging or rebasing is your call (`! git pull --rebase` or "
                "`! git pull --no-rebase`)."), "stop"
    shown = "\n".join(f"  {c}" for c in st["behind"][:10])
    return f"Pulling {counted(len(st['behind']), 'commit')} from `{st['upstream']}`{_who(name)}:\n```\n{shown}\n```", "go"


def pull(root, st: dict, tok: str) -> tuple[bool, str]:
    ok, out = git(root, ["pull", "--ff-only", st["remote"], st["branch"]], tok)
    if ok:
        return True, f"✓ pulled {counted(len(st['behind']), 'commit')}; `{st['branch']}` now matches `{st['upstream']}`."
    why = " Your uncommitted changes touch the same files: commit or stash them, then `/pull` again." \
        if re.search(r"would be overwritten|commit your changes or stash", out, re.I) else ""
    return False, f"Pull stopped, nothing changed.{why}\n```\n{out[-1200:]}\n```"


def create_repo(workspace, name: str, private: bool, approve) -> tuple[str, str]:
    """A new repository on GitHub through the MCP server (it asks you first). Returns (clone_url, problem)."""
    import json

    from app import mcp as M
    r = M.call_tool(workspace, "github", "create_repository", {"name": name, "private": private}, approve=approve)
    if not r.ok:
        return "", r.text[:300]
    try:
        data = json.loads(r.text)
    except ValueError:
        data = {}
    url = data.get("clone_url") or (data.get("html_url") and data["html_url"] + ".git") or data.get("url") or ""
    if not url.startswith("https://github.com/"):
        login, _ = whoami(workspace)
        url = f"https://github.com/{login}/{name}.git" if login else ""
    return url, "" if url else "GitHub did not say where the new repository is"
