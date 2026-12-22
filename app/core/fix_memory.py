"""The fix memory (D-111 W3, WORKFLOWS.md "Shared part 3").

- Project fix memory, `<project>/.codemitra/fixes.jsonl`: saved automatically, verified fixes only (a test failed
  before and the whole suite passed after). A fix that did not work is remembered as "tried, did not work".
- CodeMitra lessons, `~/.codemitra/lessons.jsonl`: mistakes the model makes in any project. A lesson is only
  proposed here (status `pending`); you approve it in `codemitra improve` (D-098). A reminder shows at 5 waiting.

A new error is matched by code on its signature (error type, normalised message, function). At most 3 past fixes
are shown, newest first. A hint shown but not used 3 times in a row is marked stale and no longer shown.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import time
from pathlib import Path

from app.core import harness as H
from app.core.runlog import ignore_private
from app.core.scrub import scrub

FILE = "fixes.jsonl"
LESSONS = "lessons.jsonl"
SHOW = 3
STALE_AFTER = 3
REMIND_AT = 5

_ERROR = re.compile(r"\b([A-Z]\w*(?:Error|Exception|Warning)|AssertionError)\b:?\s*(.*)")
_IN = re.compile(r'File "([^"]+)", line \d+, in (\w+)')
_NUM = re.compile(r"\b\d+(\.\d+)?\b")
_QUOTED = re.compile(r"(['\"]).*?\1")


@dataclasses.dataclass
class Signature:
    error: str        # KeyError
    message: str      # normalised: numbers -> N, quoted values -> '…'
    function: str     # the last project frame's function, if any

    def key(self) -> str:
        return hashlib.sha1(f"{self.error}|{self.message}|{self.function}".encode()).hexdigest()[:12]

    def loose(self) -> str:
        return f"{self.error}|{self.function}"


def signature(text: str) -> Signature | None:
    """The error's signature from a traceback or a test failure; None when no error name is in it."""
    lines = [x for x in (text or "").splitlines() if x.strip()]
    err = msg = ""
    for line in reversed(lines):
        m = _ERROR.search(line)
        if m:
            err, msg = m.group(1), m.group(2).strip()
            break
    if not err:
        return None
    frames = [m.group(2) for m in _IN.finditer(text) if "site-packages" not in m.group(1)
              and "/lib/python" not in m.group(1).replace("\\", "/").lower()]
    func = frames[-1] if frames else ""
    norm = _NUM.sub("N", _QUOTED.sub("'…'", msg))[:120]
    return Signature(error=err, message=norm, function=func)


def _path(root: Path) -> Path:
    return Path(root) / ".codemitra" / FILE


def _read(path: Path) -> list[dict]:
    try:
        rows = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
                r["t"] = float(r.get("t") or 0)  # E-316: a damaged line is skipped
            except (ValueError, TypeError, AttributeError):
                continue
            rows.append(r)
        return rows
    except OSError:
        return []


def _write_all(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)


def remember(root: Path, sig: Signature, *, cause: str, fix: str, guard: str = "", worked: bool = True,
             files: list[str] | None = None) -> dict:
    """Save one fix (worked) or one failed attempt (worked=False), secrets masked (E-313). Never raises."""
    row = {"t": time.time(), "key": sig.key(), "loose": sig.loose(), "error": sig.error, "message": scrub(sig.message),
           "function": sig.function, "cause": scrub(cause)[:300], "fix": scrub(fix)[:300], "guard": guard, "worked": worked,
           "files": files or [], "shown": 0, "unused": 0, "stale": False}
    try:
        p = _path(root)
        p.parent.mkdir(parents=True, exist_ok=True)
        ignore_private(root)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return row


def match(root: Path, sig: Signature | None) -> list[dict]:
    """Up to 3 past entries for this signature (exact first, then same error in the same function), newest first.
    Stale hints are left out."""
    if sig is None:
        return []
    rows = [r for r in _read(_path(root)) if not r.get("stale")]
    exact = [r for r in rows if r.get("key") == sig.key()]
    loose = [r for r in rows if r.get("loose") == sig.loose() and r not in exact and sig.function]
    return sorted(exact, key=lambda r: -r.get("t", 0))[:SHOW] + \
        sorted(loose, key=lambda r: -r.get("t", 0))[:max(0, SHOW - len(exact))]


def hint(entries: list[dict]) -> str:
    """The text the model sees (a hint, not an instruction)."""
    if not entries:
        return ""
    out = ["Past fixes of a similar error in this project (hints; the evidence decides):"]
    for r in entries:
        tag = "fixed by" if r.get("worked") else "tried, did not work"
        out.append(f"- {r.get('error')} in {r.get('function') or '?'}: cause: {r.get('cause') or '?'}; "
                   f"{tag}: {r.get('fix') or '?'}" + (f" (guard: {r['guard']})" if r.get("guard") else ""))
    return "\n".join(out)


def mark_shown(root: Path, entries: list[dict], *, used: bool) -> None:
    """After a fix: the hints shown were used (the fix touched the same function) or not; 3 unused in a row → stale."""
    if not entries:
        return
    path = _path(root)
    rows = _read(path)
    shown = {(r.get("key"), r.get("t")) for r in entries}
    for r in rows:
        if (r.get("key"), r.get("t")) in shown:
            r["shown"] = r.get("shown", 0) + 1
            r["unused"] = 0 if used else r.get("unused", 0) + 1
            if r["unused"] >= STALE_AFTER:
                r["stale"] = True
    try:
        _write_all(path, rows)
    except OSError:
        pass


# ── CodeMitra lessons (user-reviewed, D-098) ────────────────────────────────────────────────────────────────

def _lessons() -> Path:
    return H.home() / LESSONS


def propose_lesson(text: str, *, evidence: str, project: str = "") -> None:
    """A mistake the model made that may happen in any project; waits for your review in `codemitra improve`."""
    row = {"t": time.time(), "lesson": scrub(text)[:300], "evidence": scrub(evidence)[:300], "project": project,
           "status": "pending"}
    try:
        p = _lessons()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def pending_lessons() -> list[dict]:
    return [r for r in _read(_lessons()) if r.get("status") == "pending"]


def approved_lessons() -> list[dict]:
    return [r for r in _read(_lessons()) if r.get("status") == "approved"]


def review_lesson(index: int, status: str) -> bool:
    """Mark the `index`-th pending lesson approved / rejected (`codemitra improve`)."""
    if status not in ("approved", "rejected"):
        raise ValueError(status)
    rows = _read(_lessons())
    pending = [r for r in rows if r.get("status") == "pending"]
    if not 0 <= index < len(pending):
        return False
    pending[index]["status"] = status
    pending[index]["reviewed"] = time.strftime("%Y-%m-%d %H:%M")
    _write_all(_lessons(), rows)
    return True


def reminder() -> str:
    n = len(pending_lessons())
    return f"{n} lessons wait for your review: `codemitra improve`." if n >= REMIND_AT else ""
