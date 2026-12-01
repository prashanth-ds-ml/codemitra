"""I-41 project memory: `.codemitra/memory.md`, read at every chat start, so "let's continue" works on the first turn.

Three sections, all plain Markdown you can edit:
- "Where we are": task, done, next, decided. Rewritten after every turn that changed files, by one short model call
  that gets the record's facts and is told to trust them over the answer.
- "Files": one line per changed file with its last test verdict, written by code from the record (never the model).
- "Remembered": lasting facts from "remember that ..." in your message (saved by code), or your own edits.

Facts about you ("remember I use uv") go to ~/.codemitra/me.md, which every project reads.
E-188 (live chat 2026-12-01): "lets continue our discussion on python practice problems" was answered "What specific
problem were we discussing last?": the only project memory was a list of the last 20 messages, and since D-071 not
even that reached the model.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

FILE = "memory.md"
MAX_CHARS = 2500        # what goes into the system prompt
MAX_FILES = 20          # newest file lines kept
MAX_FACTS = 30
HEADER = ("# Project memory\n\n> CodeMitra keeps \"Where we are\" and \"Files\" up to date; add or fix anything. "
          "It is read at the start of every chat.\n")
SECTIONS = ("Where we are", "Files", "Remembered")
VERDICTS = {"tests_passed": "tests pass", "untested": "no test covers it", "tests_failed": "tests fail",
            "fixed_then_failed": "tests fail", "changed": "changed, not tested"}
# "remember that I prefer uv", "please remember: the API key lives in .env", "note that we use pytest"
_REMEMBER = re.compile(r"^\s*(?:please\s+|pls\s+|also\s+)?(?:remember|note|keep in mind)\s*(?:that|this|:|,|-)?\s+"
                       r"(?P<fact>\S.{3,})$", re.IGNORECASE | re.DOTALL)
_ABOUT_ME = re.compile(r"^(i|i'm|i am|i've|my|me)\b", re.IGNORECASE)

WHERE_PROMPT = """Update the short "Where we are" note of a coding project, so the next chat can continue the work.

Old note:
{old}

The user's request this turn: {request}
CodeMitra's answer: {answer}
Facts from CodeMitra's records (trust these over the answer): {facts}

Write the new note as up to 4 lines, each starting with its label, and nothing else:
Task: <the overall task being worked on, in one line>
Done: <what is finished and checked so far, short>
Next: <the next step>
Decided: <a decision the user made, only if there is one>"""


def path(root: Path) -> Path:
    return Path(root) / ".codemitra" / FILE


def _sections(text: str) -> dict:
    out, cur = {s: [] for s in SECTIONS}, None
    for line in (text or "").splitlines():
        m = re.match(r"##\s+(.+?)\s*$", line)
        if m:
            cur = m.group(1) if m.group(1) in out else None
            continue
        if cur:
            out[cur].append(line)
    return {k: [x for x in v if x.strip()] for k, v in out.items()}


def _write(root: Path, sec: dict) -> Path:
    p = path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join(f"## {s}\n" + "\n".join(sec.get(s) or []) + "\n" for s in SECTIONS)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(HEADER + "\n" + body, encoding="utf-8")
    tmp.replace(p)
    return p


def read(root: Path) -> dict:
    try:
        return _sections(path(root).read_text(encoding="utf-8"))
    except OSError:
        return {s: [] for s in SECTIONS}


def prompt_text(root: Path, max_chars: int = MAX_CHARS) -> str:
    """The memory for the system prompt, or "" when there is none yet."""
    sec = read(root)
    if not any(sec.values()):
        return ""
    parts = [f"### {s}\n" + "\n".join(sec[s]) for s in SECTIONS if sec[s]]
    out = ("## Project memory (.codemitra/memory.md: where the work stands; use it for 'continue' and 'where were "
           "we', and check a file before you rely on it)\n" + "\n\n".join(parts))
    return out if len(out) <= max_chars else out[:max_chars - 1] + "…"


def _rel(root: Path, p: str) -> str:
    try:
        return Path(p).resolve().relative_to(Path(root).resolve()).as_posix()
    except (ValueError, OSError):
        return Path(p).as_posix()


def record_files(root: Path, changed: list[str], outcome: str, when: float | None = None) -> None:
    """The record's facts: each changed file gets one line with its verdict (newest first, one line per file)."""
    files = [_rel(root, f) for f in changed if f and "/.codemitra/" not in _rel(root, f) + "/"]
    if not files:
        return
    sec = read(root)
    stamp = time.strftime("%d %b %H:%M", time.localtime(when or time.time()))
    verdict = VERDICTS.get(outcome, "changed, not tested")
    keep = [x for x in sec["Files"] if not any(x.startswith(f"- `{f}`") for f in files)]
    sec["Files"] = ([f"- `{f}`: {verdict} ({stamp})" for f in files] + keep)[:MAX_FILES]
    _write(root, sec)


def set_where(root: Path, lines: list[str]) -> None:
    sec = read(root)
    sec["Where we are"] = lines + [f"Updated: {time.strftime('%Y-%m-%d %H:%M')}"]
    _write(root, sec)


def parse_where(text: str) -> list[str]:
    """The model's note -> its labelled lines, or [] when it has no Task line (then the old note stays)."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL)
    out = []
    for line in text.splitlines():
        m = re.match(r"\W*(Task|Done|Next|Decided)\W*:[\s*_]*(.+)", line.strip(), re.IGNORECASE)
        if m and m.group(2).strip() and not m.group(2).strip().startswith("<"):
            out.append(f"{m.group(1).capitalize()}: {m.group(2).strip()[:300]}")
    return out if any(x.startswith("Task:") for x in out) else []


def update_where(root: Path, llm, request: str, answer: str, facts: str) -> bool:
    """One short model call after a turn that changed files. False (and the old note kept) on any failure."""
    old = "\n".join(x for x in read(root)["Where we are"] if not x.startswith("Updated:")) or "(none yet)"
    msg = WHERE_PROMPT.format(old=old, request=(request or "")[:600], answer=(answer or "")[-900:],
                              facts=facts[:900])
    try:
        out = llm.invoke(msg)
    except Exception:  # noqa: BLE001 - memory never breaks a turn
        return False
    lines = parse_where(str(getattr(out, "content", out) or ""))
    if lines:
        set_where(root, lines)
    return bool(lines)


def asked_to_remember(text: str) -> str:
    """The fact in "remember that ...", or ""."""
    m = _REMEMBER.match((text or "").strip())
    return " ".join(m.group("fact").split()).rstrip(".")[:300] if m else ""


def remember(root: Path, fact: str, about: str = "project") -> str:
    """Save one fact: about="me" (or a fact that starts with I / my) goes to me.md, the rest to this project."""
    fact = " ".join((fact or "").split())[:300]
    if not fact:
        return "✗ Nothing to remember."
    if about == "me" or (about != "project" and _ABOUT_ME.match(fact)):
        from app.core import signals
        signals.ensure_me()
        me = signals.notes_files(Path(root))[0]
        text = me.read_text(encoding="utf-8") if me.exists() else ""
        if fact.lower() in text.lower():
            return f"Already in {me.name}: {fact}"
        if "## Remembered" not in text:
            text = text.rstrip() + "\n\n## Remembered\n"
        me.write_text(text.rstrip() + f"\n- {fact}\n", encoding="utf-8")
        return f"Saved to {me.name} (every project reads it): {fact}"
    sec = read(root)
    if any(fact.lower() == x.lstrip("- ").lower() for x in sec["Remembered"]):
        return f"Already in memory.md: {fact}"
    sec["Remembered"] = (sec["Remembered"] + [f"- {fact}"])[-MAX_FACTS:]
    _write(root, sec)
    return f"Saved to .codemitra/memory.md: {fact}"


def seed_from_records(root: Path) -> bool:
    """First start with this version: the Files section from the last chat records, so memory starts full."""
    if path(root).exists():
        return False
    from app.core import resume
    turns = [t for t in resume.recent_turns(Path(root)) if t["files"]]
    for t in turns:  # oldest first, so the newest verdict wins
        record_files(root, t["files"], t["outcome"], when=t["t"] or None)
    return bool(turns)
