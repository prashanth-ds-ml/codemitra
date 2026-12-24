"""Work branches for Change and Fix (D-111, WORKFLOWS.md rule 2): your main code stays untouched until you keep the work.

    start(root, "fix", title)  -> a branch `codemitra/fix-<slug>-<time>` from where you are (uncommitted work comes
                                  along, as with `git switch -c`)
    commit(root, files, msg)   -> one commit with only those files (a passed task, a fix)
    finish(root, wb, choice)   -> keep (your branch moves to the work, fast-forward), squash (one commit on your
                                  branch), drop (back to your branch, the work branch deleted; with the journal your
                                  own unsaved edits are put back) or leave (back to your branch, the work stays on its)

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
from app.plural import counted

TIMEOUT = 60
PREFIX = "codemitra/"
CHOICES = ("keep", "squash", "drop", "leave")


@dataclasses.dataclass
class WorkBranch:
    name: str        # the work branch
    base: str        # the branch you were on
    base_sha: str    # where it started
    commits: int = 0
    dirty: tuple[str, ...] = ()   # files with your own unsaved edits when it started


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


# never in a first commit made for you (E-289): secrets, environments, CodeMitra's own records (rules may be shared)
IGNORE = (".env", ".env.*", "!.env.example", "*.pem", "*.key", ".venv/", "venv/", "node_modules/", "__pycache__/",
          ".codemitra/*", "!.codemitra/rules/")


def protect(root: Path) -> None:
    """Add the IGNORE lines that `.gitignore` does not have yet (its own lines stay as they are, and win)."""
    p = Path(root) / ".gitignore"
    old = p.read_bytes() if p.is_file() else b""
    have = {x.strip().rstrip("/") for x in old.decode("utf-8", errors="replace").splitlines()}
    new = [x for x in IGNORE if x.rstrip("/") not in have]
    if not new:
        return
    nl = b"\r\n" if b"\r\n" in old else b"\n"
    block = nl.join(x.encode() for x in ["# added by CodeMitra", *new]) + nl
    # before your lines: in .gitignore the last match wins, so a line of yours is never overruled
    p.write_bytes(block + (nl + old if old else b""))


def init(root: Path) -> bool:
    """`git init` + a first commit of what is there (the user said yes to the offer), without secrets or .venv."""
    ok, _ = git(root, "init")
    if not ok:
        return False
    try:
        protect(root)
    except OSError:
        return False  # without the ignore lines nothing is committed
    git(root, "add", "-A")
    return git(root, "-c", "user.name=CodeMitra", "-c", "user.email=codemitra@localhost", "commit", "-q",
               "--allow-empty", "-m", "First commit (CodeMitra: before the first workflow)")[0]


def start(root: Path, kind: str, title: str) -> WorkBranch | None:
    """A new work branch, or None when there is no git or no first commit (the caller falls back to snapshots).
    Already on a work branch: keep using it (a Fix inside a Change)."""
    if not is_repo(root) or not has_commit(root):
        return None
    base = current(root)
    if base in ("", "HEAD"):  # a detached HEAD: there is no branch to come back to
        return None
    ok, sha = git(root, "rev-parse", "HEAD")
    if base.startswith(PREFIX):
        return WorkBranch(name=base, base=base, base_sha=sha.strip())
    name = f"{PREFIX}{kind}-{slug(title)}-{time.strftime('%m%d-%H%M%S')}"
    ok, out = git(root, "switch", "-c", name)
    if not ok:
        ok, out = git(root, "checkout", "-b", name)
    if not ok:
        return None
    return WorkBranch(name=name, base=base, base_sha=sha.strip(), dirty=dirty_files(root))


def dirty_files(root: Path) -> tuple[str, ...]:
    """Files with unsaved edits, new ones included, relative to `root` (a new folder is one entry, `name/`)."""
    out: list[str] = []
    for args in (("diff", "--name-only", "--relative", "-z", "HEAD"),
                 ("ls-files", "--others", "--exclude-standard", "--directory", "-z")):
        ok, text = git(root, *args)
        if ok:
            out += [x for x in text.split("\0") if x and not x.startswith(".codemitra/")]
    return tuple(out)


def mixed(wb: WorkBranch | None, files: list[str]) -> list[str]:
    """The files of the work that also had your own unsaved edits: the commits hold both."""
    if wb is None:
        return []
    return [f for f in files if any(f == d or (d.endswith("/") and f.startswith(d)) for d in wb.dirty)]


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


def count(root: Path, wb: WorkBranch) -> int:
    """The commits on the work branch, asked from git (a stopped run reports none of its own)."""
    ok, out = git(root, "rev-list", "--count", f"{wb.base_sha}..{wb.name}")
    return int(out) if ok and out.strip().isdigit() else wb.commits


def _move_base(root: Path, wb: WorkBranch, sha: str) -> bool:
    """Your branch points at `sha` and you are on it. No file and nothing staged is touched: `sha` has the same files
    as the work branch you are on. Refused by git when your branch moved since the work started."""
    ok, _ = git(root, "update-ref", "-m", "codemitra: keep the work", f"refs/heads/{wb.base}", sha, wb.base_sha)
    return ok and git(root, "symbolic-ref", "HEAD", f"refs/heads/{wb.base}")[0]


def finish(root: Path, wb: WorkBranch | None, choice: str, journal: list[dict] | None = None) -> str:
    """keep / squash / drop / leave. Returns one line for the handoff note. Never forces anything.
    `journal` (drop, leave): the work's file changes; they are undone on disk, so your own unsaved edits come back (E-286)."""
    if wb is None:
        return "no work branch (changes are on disk; /undo takes them back)"
    if choice not in CHOICES:
        raise ValueError(choice)
    if wb.base == wb.name:  # started on a work branch (a paused plan): it is not ours to end
        return f"kept on {wb.name}, which is not merged into your own branch yet"
    n = count(root, wb)
    moved = f"{wb.base} moved on, so nothing was merged; the work stays on {wb.name}"
    if choice == "keep":
        ok, sha = git(root, "rev-parse", wb.name)
        if not ok or not _move_base(root, wb, sha.strip()):
            return moved
        git(root, "branch", "-D", wb.name)
        return f"kept: {counted(n, 'commit')} on {wb.base}"
    if choice == "squash":
        ok, log = git(root, "log", "--reverse", "--format=%s", f"{wb.base_sha}..{wb.name}")
        title = (log.splitlines() or ["CodeMitra work"])[0]
        args = ("commit-tree", f"{wb.name}^{{tree}}", "-p", wb.base_sha, "-m", f"{title} (squashed {n} commits)")
        ok, sha = git(root, *args)
        if not ok:
            ok, sha = git(root, "-c", "user.name=CodeMitra", "-c", "user.email=codemitra@localhost", *args)
        if not ok:
            return f"could not squash ({sha[:120]}); the work stays on {wb.name}"
        if not _move_base(root, wb, sha.strip()):
            return moved
        git(root, "branch", "-D", wb.name)
        return f"squashed into one commit on {wb.base}"
    if n == 0:  # nothing was committed: the same files, so only the branch name changes
        ok, out = git(root, "symbolic-ref", "HEAD", f"refs/heads/{wb.base}")
    else:
        ok, out = git(root, "switch", wb.base)
    if not ok:
        return f"could not switch back to {wb.base}: {out[:200]}; the work is on {wb.name}"
    if journal:  # your own unsaved edits went into the commits: back on disk as they were
        from app.core import tools as T
        T.rollback(journal)
        journal.clear()
    if choice == "leave" and n:
        return f"{wb.base} is as it was; the work stays on {wb.name} (`git merge {wb.name}` takes it)"
    git(root, "branch", "-D", wb.name)
    return f"dropped {wb.name}; {wb.base} is as it was"
