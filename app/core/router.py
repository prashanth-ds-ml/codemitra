"""Workflow 1: the router's shared rules (D-111 W5, WORKFLOWS.md "Workflow 1: Chat (home) and the router").

Tier 1 (slash commands, quick phrases) and tier 2 (clear rules: a traceback → Fix, "run it" → Run, a bigger build →
Change) stay in `intent.py` and `main.py`; tier 3 is the decide call. This module adds:

- the small-edit trial: Chat itself never edits, except as one arm of a measured trial. Small edits alternate
  between "direct" (the chat's change phase, each edit approved in ask mode) and "change" (the Change workflow, plan
  first). Each one is logged with its outcome in `.codemitra/edit_trial.jsonl`; after TRIAL_SIZE the better arm is
  kept, or "change" (the simpler rule) when they are close.
- two jobs in one message: a fix and a change are split and run in priority order (the fix first).
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from app.core import intent as I

TRIAL_FILE = "edit_trial.jsonl"
TRIAL_SIZE = 30
CLOSE = 0.10          # success rates closer than this: keep the simpler arm
ARMS = ("direct", "change")
NOT_BUILT = ("plan_cancelled", "plan_saved", "interrupted", "needs_env", "paused", "nothing_to_build")
GOOD = ("tests_passed", "answered", "untested")


def _path(root: Path) -> Path:
    return Path(root) / ".codemitra" / TRIAL_FILE


def _rows(root: Path) -> list[dict]:
    try:
        return [json.loads(x) for x in _path(root).read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def decided(rows: list[dict]) -> str:
    """The kept arm once TRIAL_SIZE edits have outcomes, else ""."""
    done = [r for r in rows if r.get("outcome")]
    if len(done) < TRIAL_SIZE:
        return ""

    def rate(arm: str) -> float:
        xs = [r for r in done if r.get("arm") == arm]
        return sum(1 for r in xs if r["outcome"] in GOOD and not r.get("undone")) / len(xs) if xs else 0.0

    d, c = rate("direct"), rate("change")
    return "change" if abs(d - c) < CLOSE else ("direct" if d > c else "change")


def edit_arm(root: Path, turn: int = 0, request: str = "") -> str:
    """The arm for this small edit, and it is logged (the outcome is added at the turn's end)."""
    rows = _rows(root)
    arm = decided(rows) or ARMS[len(rows) % 2]
    try:
        p = _path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": time.time(), "turn": turn, "arm": arm, "request": request[:200],
                                "outcome": "", "trial": not decided(rows)}) + "\n")
    except OSError:
        pass
    return arm


def log_outcome(root: Path, outcome: str, *, files: int = 0, undone: bool = False) -> None:
    """Fill in the outcome of the last logged edit (the turn's outcome, from code)."""
    if outcome in NOT_BUILT:  # you cancelled or saved the plan: that says nothing about how well the arm works
        return
    rows = _rows(root)
    if not rows or rows[-1].get("outcome"):
        return
    rows[-1].update(outcome=outcome, files=files, undone=undone)
    try:
        _path(root).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    except OSError:
        pass


def mark_undone(root: Path) -> None:
    """`/undo` right after a small edit: that edit counts as not good."""
    rows = _rows(root)
    if rows and rows[-1].get("outcome") and time.time() - rows[-1].get("t", 0) < 3600:  # only a recent edit
        rows[-1]["undone"] = True
        try:
            _path(root).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        except OSError:
            pass


_SPLIT = re.compile(r"\s*(?:,?\s+and\s+(?:also\s+)?|;\s*|\.\s+(?:also|then)\s+|,\s*then\s+)", re.I)


def jobs(text: str) -> list[tuple[str, str]]:
    """Two jobs in one message, in priority order: [("fix", part), ("change", part)]; [] when it is one job.
    Only a short instruction is split (a pasted traceback is one bug report)."""
    if not text or "\n" in text.strip() or len(text) > 400:
        return []
    parts = [p.strip() for p in _SPLIT.split(text) if p and p.strip()]
    if len(parts) != 2:
        return []
    kinds = []
    for p in parts:
        if I.BUG.search(p) or I.ERROR_NAME.search(p) or re.match(r"(?i)fix\b", p):
            kinds.append("fix")
        elif re.match(r"(?i)(please\s+|can you\s+|also\s+)?(" + "|".join(I.CHANGE_VERBS) + r")\b", p):
            kinds.append("change")
        else:
            return []
    if sorted(kinds) != ["change", "fix"]:
        return []
    pairs = list(zip(kinds, parts))
    return sorted(pairs, key=lambda x: 0 if x[0] == "fix" else 1)
