"""Workflow 2: Change, the parts the step runner (plan_lc) uses for each task (D-111 W4, WORKFLOWS.md).

- task kind: `- Kind: behaviour | cosmetic` in the plan. Behaviour: test first (its check must fail before the
  work). Cosmetic (text, colours, comments, renames): the existing tests are the check. A "cosmetic" task whose
  change touches logic is treated as behaviour (code decides, not the model's label).
- retries follow progress: a try that passes more of the task's check is kept; a worse one is undone; stop after 2
  tries with no progress, never more than 5.
- the done check: the whole suite passes and nothing changed outside the task's `- Files:`.
- a task that still fails stops with a report in `.codemitra/reports/` (facts from code, the model's guess
  labelled, the test with "Is this test right?", 4 choices). Never an automatic fix.
"""
from __future__ import annotations

import ast
import re
import time
from pathlib import Path

from app.core import tools as T

MAX_TRIES = 5
NO_PROGRESS_STOP = 2
KINDS = ("behaviour", "cosmetic")

_KIND = re.compile(r"^\s*-\s*Kind:\s*(\w+)", re.I | re.M)
_FILES = re.compile(r"^\s*-\s*Files:\s*(.*)$", re.I | re.M)
_TICKED = re.compile(r"`([^`]+)`")
_PASSED = re.compile(r"(\d+) passed")
_FAILED = re.compile(r"(\d+) (?:failed|error)")


def task_kind(body: str) -> str:
    m = _KIND.search(body or "")
    kind = (m.group(1).lower() if m else "behaviour").replace("behavior", "behaviour")
    return kind if kind in KINDS else "behaviour"


def task_files(body: str) -> list[str]:
    m = _FILES.search(body or "")
    if not m:
        return []
    return [p.strip().replace("\\", "/").removeprefix("./") for p in _TICKED.findall(m.group(1)) if p.strip()]


def is_document(body: str) -> bool:
    """E-339: every file of the step is a document, so a passing check says nothing about the text."""
    files = task_files(body)
    return bool(files) and all(f.lower().endswith((".md", ".txt", ".rst")) and not f.lower().endswith("requirements.txt")
                               for f in files)


class _Strip(ast.NodeTransformer):
    """Logic only: string constants and docstrings blanked (text changes are cosmetic)."""

    def visit_Constant(self, node):
        if isinstance(node.value, str):
            return ast.copy_location(ast.Constant(value=""), node)
        return node

    def visit_JoinedStr(self, node):
        return ast.copy_location(ast.Constant(value=""), node)


def _logic(text: str) -> str | None:
    try:
        return ast.dump(_Strip().visit(ast.parse(text)), include_attributes=False)
    except SyntaxError:
        return None


def logic_changed(path: str, before: str | None, after: str | None) -> bool:
    """True when a Python file's logic changed (not only its text or comments). Other files: never logic."""
    if not path.endswith(".py"):
        return False
    if before is None or after is None:
        return True  # a new or deleted Python file is a behaviour change
    a, b = _logic(before), _logic(after)
    return a is None or b is None or a != b


def score(run: T.TestRun | None) -> tuple[int, int]:
    """(passed, failed) from a test run's summary; a run that did not run counts as nothing passed."""
    if run is None:
        return 0, 1
    s = run.summary or ""
    p = sum(int(x) for x in _PASSED.findall(s))
    f = sum(int(x) for x in _FAILED.findall(s))
    if run.passed and not p:
        p = 1
    return p, f


def better(new: tuple[int, int], best: tuple[int, int] | None) -> bool:
    """More tests of the task's check pass (or as many with fewer failing)."""
    if best is None:
        return True
    return new[0] > best[0] or (new[0] == best[0] and new[1] < best[1])


def snapshot(ws: T.Workspace, paths: list[str]) -> dict[str, str | None]:
    out = {}
    for rel in paths:
        p = ws.path(rel)
        try:
            out[rel] = p.read_text(encoding="utf-8") if p.is_file() else None
        except OSError:
            out[rel] = None
    return out


def restore(ws: T.Workspace, snap: dict[str, str | None], also: list[str] = ()) -> None:
    """Put files back as `snap` has them; files in `also` that `snap` does not know are removed (made by a try)."""
    for rel in set(snap) | set(also):
        p = ws.path(rel)
        text = snap.get(rel)
        try:
            if text is None:
                if p.is_file():
                    p.unlink()
            else:
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8")
        except OSError:
            pass


def rel(ws: T.Workspace, entry: dict) -> str:
    """A journal entry's project-relative path ("" when it is outside the project)."""
    try:
        return Path(entry["path"]).resolve().relative_to(ws.root.resolve()).as_posix()
    except (KeyError, ValueError, OSError):
        return ""


def touched(ws: T.Workspace, start: int) -> list[str]:
    """Project-relative files changed since journal entry `start`."""
    out = []
    for e in (ws.journal or [])[start:]:
        r = rel(ws, e)
        if r and r not in out:
            out.append(r)
    return out


def outside(changed: list[str], allowed: list[str]) -> list[str]:
    """Files changed outside the task's `- Files:` (no Files line: nothing is outside). `.codemitra/` is ours."""
    if not allowed:
        return []
    ok = {a.rstrip("/") for a in allowed}
    return [c for c in changed if c not in ok and not c.startswith(".codemitra/")
            and not any(c.startswith(a + "/") for a in ok)]


def report(ws: T.Workspace, task, *, tries: list[dict], check: str, check_text: str, guess: str = "",
           best_diff: str = "") -> Path:
    """The failure report: facts (code), the model's guess (labelled), the test, the 4 choices."""
    d = ws.root / ".codemitra" / "reports"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"change-{task.id}-{time.strftime('%Y%m%d-%H%M%S')}.md"
    lines = [f"# {task.id}: {task.title}: not done", "", "## Facts (from code)",
             f"- Check: `{check}`"]
    for i, t in enumerate(tries, 1):
        lines.append(f"- Try {i}: {t.get('summary', '')} ({t.get('passed', 0)} passed, {t.get('failed', 0)} failed)"
                     + (" — kept as the best" if t.get("best") else " — undone"))
    if best_diff:
        lines += ["", "The best try's change (undone; shown so you can reuse it):", "```diff", best_diff[:4000], "```"]
    if guess:
        lines += ["", "## Guess (the model's view, not checked)", guess[:1500]]
    if check_text:
        lines += ["", "## The test. Is this test right?", "```python", check_text[:3000], "```"]
    lines += ["", "## Your choices",
              "1. Run a fix plan through Change (`/plan` with this report)",
              "2. Fix or replace the test",
              "3. Give a one-line hint and run the task again",
              "4. Drop the task"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def check_file(command: str) -> str:
    """The test file a Done-when command names (`python -m pytest -q tests/test_x.py`), or ""."""
    m = re.search(r"(\S+\.py)\b", command or "")
    return m.group(1) if m else ""
