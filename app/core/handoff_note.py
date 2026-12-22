"""The handoff note (D-111 W2, WORKFLOWS.md "Shared part 1"): how every workflow ends.

Code writes every fact (what changed, what was checked, what was not, the next step); the model may add one "why"
line, labelled as the model's. Saved in `<project>/.codemitra/handoffs.jsonl`, shown in Chat as 5 lines after every
workflow, `/last` shows the full note, and the chat keeps the last 3 in mind (a short block next to your message).
The next workflow gets the note as its starting facts (Run's crash becomes Fix's bug report).
"""
from __future__ import annotations

import dataclasses
import json
import time
from pathlib import Path

FILE = "handoffs.jsonl"
IN_MIND = 3            # notes the chat keeps in mind
FRESH_HOURS = 12       # older notes are looked up only on request (/last)
STATUSES = ("done", "stopped", "failed", "not_checked")


@dataclasses.dataclass
class Note:
    workflow: str                  # change / fix / run / command
    status: str                    # done / stopped / failed / not_checked
    title: str                     # one line: what it was about
    changed: list[str] = dataclasses.field(default_factory=list)       # files, commits
    checked: list[str] = dataclasses.field(default_factory=list)       # what code verified
    not_checked: list[str] = dataclasses.field(default_factory=list)   # said plainly
    next: str = ""                 # the one next step
    why: str = ""                  # optional, the model's (labelled)
    facts: dict = dataclasses.field(default_factory=dict)  # for the next workflow (traceback, command, report path)
    run_id: str = ""
    t: float = 0.0

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ValueError(f"unknown status {self.status!r}")


def _path(root: Path) -> Path:
    return Path(root) / ".codemitra" / FILE


def _join(items: list[str], empty: str) -> str:
    return ", ".join(str(x) for x in items if str(x).strip()) or empty


def short(note: Note) -> str:
    """The 5 lines shown in Chat after every workflow."""
    return "\n".join([
        f"[{note.workflow}] {note.status}: {note.title}",
        f"Changed: {_join(note.changed, 'nothing')}",
        f"Checked: {_join(note.checked, 'nothing')}",
        f"Not checked: {_join(note.not_checked, 'nothing left')}",
        f"Next: {note.next or 'nothing'}",
    ])


def full(note: Note) -> str:
    """`/last`: the 5 lines, the model's labelled why, the facts and when."""
    lines = [short(note)]
    if note.why:
        lines.append(f"Why (the model's view, not checked): {note.why}")
    for k, v in note.facts.items():
        lines.append(f"{k}: {v}")
    if note.t:
        lines.append("When: " + time.strftime("%Y-%m-%d %H:%M", time.localtime(note.t)))
    if note.run_id:
        lines.append(f"Run: {note.run_id} (codemitra trace)")
    return "\n".join(lines)


def save(root: Path, note: Note, rec=None) -> Note:
    """Append the note to the project's handoffs file (and a `handoff` row to the run log), secrets masked in both
    (E-313); the note returned is as given: Fix reads it. Never raises."""
    if not note.t:
        note.t = time.time()
    try:
        p = _path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        from app.core.runlog import ignore_private
        from app.core.scrub import scrub_obj
        ignore_private(root)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(scrub_obj(dataclasses.asdict(note)), ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass
    if rec is not None:
        try:
            rec.write("handoff", workflow=note.workflow, status=note.status, title=note.title[:200],
                      changed=note.changed, checked=note.checked, not_checked=note.not_checked, next=note.next)
        except Exception:
            pass
    return note


def load(root: Path, n: int | None = None) -> list[Note]:
    """The project's notes, oldest first (the last `n` when given). A damaged line is skipped (E-316)."""
    try:
        lines = _path(root).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    fields = {f.name for f in dataclasses.fields(Note)}
    for line in lines:
        try:
            d = json.loads(line)
            note = Note(**{k: v for k, v in d.items() if k in fields})
            note.t = float(note.t or 0)
            if not all(isinstance(x, list) for x in (note.changed, note.checked, note.not_checked)) or \
                    not isinstance(note.facts, dict):
                continue
            out.append(note)
        except (ValueError, TypeError, AttributeError):
            continue
    return out[-n:] if n else out


def last(root: Path) -> Note | None:
    notes = load(root, 1)
    return notes[-1] if notes else None


def in_mind(root: Path, *, now: float | None = None) -> str:
    """The short block the chat keeps in mind: the last 3 notes from the last 12 hours, newest last."""
    now = time.time() if now is None else now
    notes = [x for x in load(root, IN_MIND) if now - (x.t or 0) <= FRESH_HOURS * 3600]
    if not notes:
        return ""
    return "Recent work in this project (CodeMitra's handoff notes, facts from code):\n" + "\n\n".join(
        short(x) for x in notes)
