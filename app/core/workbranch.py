"""Work branches for Change and Fix (D-111, WORKFLOWS.md rule 2): your main code stays untouched until you keep the work.

    start(root, "fix", title)  -> a branch `codemitra/fix-<slug>-<time>` from where you are (uncommitted work comes
                                  along, as with `git switch -c`)
    commit(root, files, msg)   -> one commit with only those files (a passed task, a fix)
    finish(root, wb, choice)   -> keep (merge into your branch, fast-forward), squash (one commit on your branch) or
                                  drop (back to your branch, the work branch deleted)

A folder that is not a git repository: `start` returns None and the workflow runs on today's snapshots (`/undo`);
the caller offers `git init` once (fit rule 8). Every git call has a timeout.
"""
from __future__ import annotations

import dataclasses
import re
import subprocess
import time
from pathlib import Path

from app.core import proc as P

TIMEOUT = 60
PREFIX = "codemitra/"
CHOICES = ("keep", "squash", "drop")


@dataclasses.dataclass
class WorkBranch:
    name: str        # the work branch
    base: str        # the branch you were on
    base_sha: str    # where it started
    commits: int = 0


def git(root: Path, *args: str, timeout: float = TIMEOUT) -> tuple[bool, str]:
    try:
        r = P.run(["git", *args], cwd=str(root), capture_output=True, text=True, encoding="utf-8", errors="replace",
                  timeout=timeout)
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)


def is_repo(root: Path) -> bool:
    ok, out = git(root, "rev-parse", "--is-inside-work-tree")
    return ok and out.strip() == "true"


def has_commit(root: Path) -> bool:
    return git(root, "rev-parse", "--verify", "HEAD")[0]


def current(root: Path) -> str:
    ok, out = git(root, "rev-parse", "--abbrev-ref", "HEAD")
    return out.strip() if ok else ""


def slug(title: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s[:30].rstrip("-") or "work"


def init(root: Path) -> bool:
    """`git init` + a first commit of what is there (the user said yes to the offer)."""
    ok, _ = git(root, "init")
    if not ok:
        return False
    git(root, "add", "-A")
    return git(root, "-c", "user.name=CodeMitra", "-c", "user.email=codemitra@localhost", "commit", "-q",
               "--allow-empty", "-m", "First commit (CodeMitra: before the first workflow)")[0]


def start(root: Path, kind: str, title: str) -> WorkBranch | None:
    """A new work branch, or None when there is no git or no first commit (the caller falls back to snapshots).
    Already on a work branch: keep using it (a Fix inside a Change)."""
    if not is_repo(root) or not has_commit(root):
        return None
    base = current(root)
    ok, sha = git(root, "rev-parse", "HEAD")
    if base.startswith(PREFIX):
        return WorkBranch(name=base, base=base, base_sha=sha.strip())
    name = f"{PREFIX}{kind}-{slug(title)}-{time.strftime('%m%d-%H%M%S')}"
    ok, out = git(root, "switch", "-c", name)
    if not ok:
        ok, out = git(root, "checkout", "-b", name)
    if not ok:
        return None
    return WorkBranch(name=name, base=base, base_sha=sha.strip())


def commit(root: Path, wb: WorkBranch | None, files: list[str], message: str) -> str:
    """Commit only `files` on the work branch. Returns the short sha, or "" when nothing was committed."""
    if wb is None or not files:
        return ""
    git(root, "add", "--", *files)
    ok, _ = git(root, "diff", "--cached", "--quiet")
    if ok:  # nothing staged
        return ""
    ok, out = git(root, "commit", "-q", "-m", message, "--", *files)
    if not ok:
        ok, out = git(root, "-c", "user.name=CodeMitra", "-c", "user.email=codemitra@localhost", "commit", "-q",
                      "-m", message, "--", *files)
    if not ok:
        return ""
    wb.commits += 1
    return git(root, "rev-parse", "--short", "HEAD")[1].strip()


def finish(root: Path, wb: WorkBranch | None, choice: str) -> str:
    """keep / squash / drop. Returns one line for the handoff note. Never forces anything."""
    if wb is None:
        return "no work branch (changes are on disk; /undo takes them back)"
    if choice not in CHOICES:
        raise ValueError(choice)
    if wb.base == wb.name:  # a Fix inside a Change: the outer workflow decides
        return f"kept on {wb.name}"
    if choice == "drop":
        ok, out = git(root, "switch", wb.base)
        if not ok:
            return f"could not switch back to {wb.base}: {out[:200]}; the work is on {wb.name}"
        git(root, "branch", "-D", wb.name)
        return f"dropped {wb.name}; {wb.base} is as it was"
    ok, out = git(root, "switch", wb.base)
    if not ok:
        return f"could not switch back to {wb.base}: {out[:200]}; the work is on {wb.name}"
    if choice == "keep":
        ok, out = git(root, "merge", "--ff-only", wb.name)
        if not ok:
            git(root, "switch", wb.name)
            return f"{wb.base} moved on, so it was not merged; the work stays on {wb.name}"
        git(root, "branch", "-d", wb.name)
        return f"kept: {wb.commits} commit(s) on {wb.base}"
    ok, out = git(root, "merge", "--squash", wb.name)
    if not ok:
        git(root, "merge", "--abort")
        git(root, "switch", wb.name)
        return f"could not squash ({out[:120]}); the work stays on {wb.name}"
    msg = git(root, "log", "--format=%s", f"{wb.base_sha}..{wb.name}")[1].splitlines()
    title = msg[-1] if msg else "CodeMitra work"
    ok, _ = git(root, "commit", "-q", "-m", f"{title} (squashed {len(msg)} commits)")
    if not ok:
        git(root, "-c", "user.name=CodeMitra", "-c", "user.email=codemitra@localhost", "commit", "-q", "-m",
            f"{title} (squashed {len(msg)} commits)")
    git(root, "branch", "-D", wb.name)
    return f"squashed into one commit on {wb.base}"
