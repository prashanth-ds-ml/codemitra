"""Tests must fail first, in the tool loop (D-109 C4, Qwen Code Q10: `.qwen/agents/test-engineer.md`, verify-pr's A/B).

When one turn changes the code and also writes a test, the test should fail on the code as it was before the change;
a test that passes there checks something that already worked, not the change (E-201: 12 of 14 of the model's own
test sets were wrong). The check copies the project to a temporary folder, puts the changed source files back as
they were (a new file is removed), keeps the new tests, and runs only those test files there. The project itself is
never touched.

Granularity is the test file: a new test file that passes whole on the old code is named. A file where some test
fails on the old code does test the change.
"""
from __future__ import annotations

import shutil
import tempfile
from dataclasses import replace
from pathlib import Path

from app.core import tools as T


def is_test_file(rel: str) -> bool:
    from app.core.fix_flow import is_test_file as _is
    return _is(rel) and rel.endswith(".py")


def originals(journal: list[dict], root: Path) -> dict[str, str | None]:
    """{rel: the text before this turn's first write (None = the file did not exist)} for every file written."""
    root = Path(root).resolve()
    out: dict[str, str | None] = {}
    for e in journal or []:
        try:
            rel = Path(e["path"]).resolve().relative_to(root).as_posix()
        except (KeyError, ValueError, OSError):
            continue
        if rel not in out:  # the first write holds the original
            out[rel] = (e.get("before_raw") or e.get("before")) if e.get("existed", e.get("before") is not None) \
                else None
    return out


def _copy(root: Path, dest: Path) -> None:
    shutil.copytree(root, dest, ignore=shutil.ignore_patterns(*T.SKIP_DIRS), dirs_exist_ok=True)


def passing_on_original(ws: T.Workspace, journal: list[dict], folder: str = "") -> list[str]:
    """The new or changed test files that pass whole on the code before this turn's source changes. [] when the turn
    changed no source file, wrote no test, or the check could not run (it never blocks the turn)."""
    before = originals(journal, ws.root)
    tests = [r for r in before if is_test_file(r) and ws.path(r).is_file()]
    sources = [r for r in before if not is_test_file(r) and r.endswith(".py")]
    if not tests or not sources:
        return []
    base = (folder.strip("/\\") + "/") if folder else ""
    tests = [t for t in tests if t.startswith(base)]
    if not tests:
        return []
    passing = []
    with tempfile.TemporaryDirectory(prefix="codemitra-failfirst-") as tmp:
        copy = Path(tmp) / "p"
        try:
            _copy(ws.path(folder) if folder else ws.root, copy / base if base else copy)  # the project, not all
            for rel in [r for r in sources if r.startswith(base)]:
                target = copy / rel
                if before[rel] is None:
                    target.unlink(missing_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(before[rel], encoding="utf-8", newline="")
            old = replace(ws, root=copy, journal=None, before_write=None, changed=set(), seen={},
                          rules_given=set(), spill_dir=None)
            for rel in tests:
                run = T.run_tests(old, extra=[rel[len(base):]], folder=folder)
                if run.passed:
                    passing.append(rel)
        except (OSError, T.ToolError):
            return []
    return passing
