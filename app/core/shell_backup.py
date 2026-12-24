"""D-104 B4: a backup before a model-run shell command changes project files, so `/undo` can take it back.

Before the command: a (size, mtime_ns) map of the project's files. The old bytes come from git when it can give them
(`git stash create`: a commit of the working tree, tracked files included with their uncommitted changes, without
touching the working tree) and from plain copies under `.codemitra/backup/<stamp>/` for the rest (untracked files,
or every file when the project is not a git repo). After the command: each changed, created or deleted file becomes a
journal entry in the write tools' format (`create_file`, `existed`, `before`, `after`), so `/undo` and `rollback`
restore it; the copies are removed at once (the entry holds the old bytes).

Over the caps (files, bytes) no backup is taken: the command still runs and its result says so.
Read-only commands (`git status`, `ls`, `pip list`, ...) take no snapshot.
"""
from __future__ import annotations

import base64
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.core import tools as T
from app.plural import counted

MAX_FILES = 2000            # more files than this: no backup
MAX_FILE_BYTES = 1_000_000  # a bigger file is not backed up (and not journaled)
MAX_COPY_BYTES = 20_000_000  # copies of files git cannot give back, in all
GIT_TIMEOUT_S = 15

_READ_ONLY_EXES = {"ls", "dir", "ll", "tree", "cat", "type", "pwd", "cd", "echo", "where", "which", "head", "tail",
                   "wc", "rg", "grep", "findstr"}
_READ_ONLY_GIT = {"status", "diff", "log", "show", "blame", "grep", "ls-files", "rev-parse", "describe", "shortlog"}
_READ_ONLY_PIP = {"list", "show", "freeze", "check"}


def read_only(command: str) -> bool:
    """A command that cannot change project files, so it needs no snapshot. Unknown means not read-only."""
    from app.agents import shell as S
    parts_of_chain = S.split_chain(command) or [command]
    if S.has_pipe_or_redirect(command):
        return False
    for part in parts_of_chain:
        try:
            argv = S._split_command(part)
        except ValueError:
            return False
        if not argv:
            continue
        exe = Path(argv[0]).name.lower()
        for ext in (".exe", ".cmd", ".bat"):
            if exe.endswith(ext):
                exe = exe[: -len(ext)]
        args = [a for a in argv[1:] if not a.startswith("-")]
        if exe in _READ_ONLY_EXES:
            continue
        if exe == "git" and args[:1] and args[0].lower() in _READ_ONLY_GIT:
            continue
        if exe in ("pip", "pip3") and args[:1] and args[0].lower() in _READ_ONLY_PIP:
            continue
        if exe in ("python", "python3", "py") and argv[1:] in (["--version"], ["-V"]):
            continue
        return False
    return True


@dataclass
class Snapshot:
    root: Path
    files: dict[str, tuple[int, int]] = field(default_factory=dict)  # rel -> (size, mtime_ns)
    git_ref: str = ""            # the commit holding the tracked files' bytes ("" = none)
    tracked: set[str] = field(default_factory=set)
    in_git: bool = False         # the file list came from git (tracked + untracked, not ignored)
    copy_dir: Path | None = None  # copies of the other files
    no_backup: str = ""          # why no backup was taken ("" = one was)
    seconds: float = 0.0


def _git(root: Path, *args: str, text: bool = True) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["git", *args], cwd=str(root), capture_output=True, text=text, timeout=GIT_TIMEOUT_S,
                              **({"encoding": "utf-8", "errors": "replace"} if text else {}))
    except (OSError, subprocess.SubprocessError):
        return None


def _skipped(rel: str) -> bool:
    return any(p in T.SKIP_DIRS or p.endswith(".egg-info") for p in rel.split("/")[:-1])


def _git_listing(root: Path) -> tuple[list[str], set[str]] | None:
    """(tracked + untracked-not-ignored files, tracked files), relative to `root`; None when not a git repo."""
    every = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if every is None or every.returncode != 0:
        return None
    tracked = _git(root, "ls-files", "-z", "--cached")
    names = [n for n in every.stdout.split("\0") if n]
    return names, {n for n in (tracked.stdout.split("\0") if tracked and tracked.returncode == 0 else []) if n}


def _walk(root: Path) -> list[str]:
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in T.SKIP_DIRS and not d.endswith(".egg-info")]
        base = Path(dirpath).relative_to(root).as_posix()
        out.extend(n if base == "." else f"{base}/{n}" for n in filenames)
        if len(out) > MAX_FILES:
            break
    return out


def _stat_map(root: Path, names: list[str]) -> dict[str, tuple[int, int]]:
    out = {}
    for rel in names:
        if _skipped(rel):
            continue
        try:
            st = os.stat(root / rel)
        except OSError:
            continue
        out[rel] = (st.st_size, st.st_mtime_ns)
    return out


def _listing(root: Path, in_git: bool) -> list[str]:
    if in_git:
        got = _git_listing(root)
        if got is not None:
            return got[0]
    return _walk(root)


def take(root: Path) -> Snapshot:
    """The snapshot before a command (see the module note). Never raises: a failure means no backup."""
    t0 = time.perf_counter()
    snap = Snapshot(root=Path(root).resolve())
    try:
        got = _git_listing(snap.root)
        snap.in_git = got is not None
        names = got[0] if got else _walk(snap.root)
        names = [n for n in names if not _skipped(n)]
        if len(names) <= MAX_FILES:  # a huge listing is not stat-ed at all
            snap.files = _stat_map(snap.root, names)
        if len(names) > MAX_FILES or len(snap.files) > MAX_FILES:
            snap.no_backup = f"project too large (over {MAX_FILES} files)"
            return snap
        if got:
            ref = _git(snap.root, "stash", "create")
            sha = ref.stdout.strip() if ref is not None and ref.returncode == 0 else ""
            if not sha:  # nothing uncommitted: HEAD holds the tracked files (no HEAD yet: copy everything)
                head = _git(snap.root, "rev-parse", "--verify", "-q", "HEAD")
                sha = head.stdout.strip() if head is not None and head.returncode == 0 else ""
            if sha:
                snap.git_ref, snap.tracked = sha, got[1]
        to_copy = [r for r, (size, _) in snap.files.items() if r not in snap.tracked and size <= MAX_FILE_BYTES]
        if sum(snap.files[r][0] for r in to_copy) > MAX_COPY_BYTES:
            snap.no_backup = f"project too large (over {MAX_COPY_BYTES // 1_000_000} MB to copy)"
            return snap
        if to_copy:
            snap.copy_dir = snap.root / ".codemitra" / "backup" / (time.strftime("%Y%m%d-%H%M%S-") + str(os.getpid()))
            for rel in to_copy:
                dest = snap.copy_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(snap.root / rel, dest)
                except OSError:
                    continue
    except OSError as exc:
        snap.no_backup = f"the backup failed ({exc})"
        drop(snap)
    finally:
        snap.seconds = time.perf_counter() - t0
    return snap


def drop(snap: Snapshot) -> None:
    """Remove the copies (the journal entries hold what is needed)."""
    if snap.copy_dir is not None:
        shutil.rmtree(snap.copy_dir, ignore_errors=True)
        for folder in (snap.copy_dir.parent, snap.copy_dir.parent.parent):  # backup/, .codemitra/: only when empty
            try:
                folder.rmdir()
            except OSError:
                break
        snap.copy_dir = None


def _old_bytes(snap: Snapshot, rel: str) -> bytes | None:
    if snap.copy_dir is not None and (snap.copy_dir / rel).is_file():
        try:
            return (snap.copy_dir / rel).read_bytes()
        except OSError:
            return None
    if snap.git_ref and rel in snap.tracked:
        size = snap.files[rel][0]
        # the working-tree form (eol / filters) first; the raw blob when only its size matches what was on disk
        shown = _git(snap.root, "cat-file", "--filters", f"{snap.git_ref}:./{rel}", text=False)
        if shown is not None and shown.returncode == 0 and len(shown.stdout) == size:
            return shown.stdout
        raw = _git(snap.root, "cat-file", "blob", f"{snap.git_ref}:./{rel}", text=False)
        if raw is not None and raw.returncode == 0 and len(raw.stdout) == size:
            return raw.stdout
        if shown is not None and shown.returncode == 0:
            return shown.stdout
    return None


def _text(data: bytes | None) -> str | None:
    if data is None:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def journal_changes(snap: Snapshot, command: str) -> tuple[list[dict], list[str]]:
    """After the command: undo entries for the files it changed, created or deleted, and the files it changed that
    cannot be taken back (too big, or no old bytes). Removes the copies."""
    try:
        after = _stat_map(snap.root, _listing(snap.root, snap.in_git))
        entries, lost = [], []
        for rel in sorted(set(snap.files) | set(after)):
            if snap.files.get(rel) == after.get(rel):
                continue
            full = snap.root / rel
            existed = rel in snap.files
            new = None
            if rel in after:
                if after[rel][0] > MAX_FILE_BYTES:
                    lost.append(rel)
                    continue
                try:
                    new = full.read_bytes()
                except OSError:
                    continue
            old = None
            if existed:
                if snap.files[rel][0] > MAX_FILE_BYTES:
                    lost.append(rel)
                    continue
                old = _old_bytes(snap, rel)
                if old is None:
                    lost.append(rel)
                    continue
                if old == new:
                    continue  # touched, not changed
            entry = {"kind": "create_file", "path": str(full), "existed": existed, "before": _text(old),
                     "after": _text(new), "via": "command", "command": command[:200]}
            if old is not None:
                entry["before_b64"] = base64.b64encode(old).decode("ascii")  # the exact bytes (eol, binary)
            entries.append(entry)
        return entries, lost
    finally:
        drop(snap)


def restore(entry: dict) -> bool:
    """Put back a command entry's old bytes exactly; False when the entry has none (a write tool's entry)."""
    from app.core import deletes
    if deletes.put_back(entry):  # D-121: a delete is a move into the trash: moved back whole
        return True
    raw = entry.get("before_b64")
    if not raw or not entry.get("existed"):
        return False
    p = Path(entry["path"])
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(base64.b64decode(raw))
    return True


def note(snap: Snapshot, entries: list[dict], lost: list[str]) -> str:
    """The line added to the command's result for the model and the user ("" when there is nothing to say)."""
    if snap.no_backup:
        return f"\n(no backup: {snap.no_backup}; /undo cannot take back what this command changed)"
    out = ""
    if entries:
        out += f"\n(backup: {counted(len(entries), 'file')} changed by this command; /undo takes them back)"
    if lost:
        out += f"\n(not backed up, /undo cannot restore: {', '.join(lost[:5])})"
    return out


def run_with_backup(ws, command: str, run) -> tuple[str, bool]:
    """Run `run(command)` with a snapshot around it when it may change files; the changes go into `ws.journal`."""
    if ws.journal is None or read_only(command):
        return run(command)
    snap = take(ws.root)
    try:
        out, ok = run(command)
    except BaseException:
        drop(snap)
        raise
    if snap.no_backup:
        return out + note(snap, [], []), ok
    entries, lost = journal_changes(snap, command)
    ws.journal.extend(entries)
    for e in entries:
        ws.changed.add(Path(e["path"]).relative_to(ws.root).as_posix())
    return out + note(snap, entries, lost), ok
