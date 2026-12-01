"""I-41 project memory: `.codemitra/memory.md`, read at every chat start, so "let's continue" works on the first turn.

Sections, all plain Markdown you can edit:
- "Where we are": Task, Next, Decided (one short model call after every turn that changed files) and "Last turn"
  (written by code from the turn's tool results). The model never writes what is done (E-196): a false "done" in
  memory was read as fact by every later chat.
- "Remembered": lasting facts from "remember that ..." at the start of your message (saved by code), or your edits.
- Any section you add yourself (e.g. "## Notes") is kept as you wrote it and read with the rest (E-196).
- "Files": one line per changed file with its own last verdict, written by code from the record (never the model):
  "tests pass" only for a code file a test names (E-186), "changed (not code)" for docs and data.

Facts about you ("remember I prefer uv") go to ~/.codemitra/me.md, which every project reads.
E-188 (live chat 2026-12-01): "lets continue our discussion on python practice problems" was answered "What specific
problem were we discussing last?": the only project memory was a list of the last 20 messages, and since D-071 not
even that reached the model.
"""
from __future__ import annotations

import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

FILE = "memory.md"
MAX_CHARS = 2500        # what goes into the system prompt
MAX_FILES = 20          # newest file lines kept
MAX_FACTS = 30
WHERE_TIMEOUT_S = 120   # the "Where we are" call; on timeout the old note stays
HEADER = ("# Project memory\n\n> CodeMitra keeps \"Where we are\" and \"Files\" up to date; add or fix anything, and "
          "add your own `## ` sections (they are kept). It is read at the start of every chat.\n")
SECTIONS = ("Where we are", "Files", "Remembered")
EXTRA = "_extra"        # your own sections: [(heading, lines)] in file order
VERDICTS = {"tests_passed": "tests pass", "untested": "no test covers it", "tests_failed": "tests fail",
            "fixed_then_failed": "tests fail", "changed": "changed, not tested"}
CODE_SUFFIXES = {".py", ".js", ".mjs", ".ts", ".jsx", ".tsx", ".go", ".rs", ".java", ".c", ".cc", ".cpp", ".h",
                 ".rb", ".php", ".cs", ".kt", ".swift", ".sql", ".sh", ".ps1"}
# "remember that I prefer uv", "please remember: the API key lives in .env", "keep in mind we deploy on Fridays".
# Only at the very start of the message, and never "remember ..., then fix X" (a request, not a fact: E-196).
_REMEMBER = re.compile(r"^\s*(?:please\s+|pls\s+|also\s+)?(?:remember|keep in mind)\s*(?:that|this|:|,|-)?\s+"
                       r"(?P<fact>\S.{3,})$", re.IGNORECASE | re.DOTALL)
_TASK_CLAUSE = re.compile(r"[,;.!]\s*(?:and\s+|then\s+|now\s+|so\s+|please\s+)?(?:fix|change|add|make|write|update|"
                          r"run|create|implement|build|do|remove|delete|refactor|test)\b", re.IGNORECASE)
_ABOUT_ME = re.compile(r"^(i|i'm|i am|i've|i'd)\b", re.IGNORECASE)
_ABOUT_PROJECT = re.compile(r"\b(this|the|our) (project|repo|repository|folder|app|code)\b|\bhere\b", re.IGNORECASE)

WHERE_PROMPT = """Update the short "Where we are" note of a coding project, so the next chat can continue the work.

Old note:
{old}

The user's request this turn: {request}
CodeMitra's answer: {answer}
What this turn really did (from CodeMitra's records): {facts}

Write the new note as up to 3 lines, each starting with its label, and nothing else. Do not write what is done or
whether tests pass: the records keep that.
Task: <the overall task being worked on, in one line>
Next: <the next step>
Decided: <a decision the user made, only if there is one>"""


def path(root: Path) -> Path:
    return Path(root) / ".codemitra" / FILE


def _empty() -> dict:
    return {**{s: [] for s in SECTIONS}, EXTRA: []}


def _sections(text: str) -> dict:
    out, cur, extra = _empty(), None, None
    header = {line.strip() for line in HEADER.splitlines() if line.strip()}
    for line in (text or "").splitlines():
        m = re.match(r"##\s+(.+?)\s*$", line)
        if m:
            name = m.group(1)
            if name in SECTIONS:
                cur, extra = name, None
            else:
                cur, extra = None, (name, [])
                out[EXTRA].append(extra)
            continue
        if cur:
            out[cur].append(line)
        elif extra is not None:
            extra[1].append(line)
        elif line.strip() and line.strip() not in header:  # your own lines above the first section
            if not out[EXTRA] or out[EXTRA][0][0] != "":
                out[EXTRA].insert(0, ("", []))
            out[EXTRA][0][1].append(line)
    for s in SECTIONS:
        out[s] = [x for x in out[s] if x.strip()]
    out[EXTRA] = [(h, _trim(lines)) for h, lines in out[EXTRA]]
    return out


def _trim(lines: list[str]) -> list[str]:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def _render(sec: dict) -> str:
    extra = sec.get(EXTRA) or []
    pre = next((lines for h, lines in extra if h == ""), [])
    body = "\n".join(f"## {s}\n" + "\n".join(sec.get(s) or []) + "\n" for s in SECTIONS)
    mine = "\n".join(f"## {h}\n" + "\n".join(lines) + "\n" for h, lines in extra if h)
    return HEADER + ("\n" + "\n".join(pre) + "\n" if pre else "") + "\n" + body + ("\n" + mine if mine else "")


@contextmanager
def _locked(target: Path, wait_s: float = 5.0, stale_s: float = 30.0):
    """One writer at a time (two chats, a chat and the night runner): a lock file next to `target`."""
    lock = target.with_name(target.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + wait_s
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except (FileExistsError, PermissionError):  # Windows: PermissionError while the old lock is being deleted
            try:
                if time.time() - lock.stat().st_mtime > stale_s:  # a writer that crashed
                    lock.unlink()
                    continue
            except OSError:
                pass
            if time.monotonic() > deadline:
                raise TimeoutError(f"{lock} is held by another writer")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        try:
            lock.unlink()
        except OSError:
            pass


def _atomic_write(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(p)


def _write(root: Path, sec: dict) -> Path:
    p = path(root)
    _atomic_write(p, _render(sec))
    return p


def read(root: Path) -> dict:
    try:
        return _sections(path(root).read_text(encoding="utf-8"))
    except OSError:
        return _empty()


def prompt_text(root: Path, max_chars: int = MAX_CHARS) -> str:
    """The memory for the system prompt, or "" when there is none yet. Order = what is kept when it is too long:
    where we are, your facts and sections first; the Files list (rebuilt from the records) is cut first."""
    sec = read(root)
    parts = []
    if sec["Where we are"]:
        parts.append("### Where we are\n" + "\n".join(sec["Where we are"]))
    if sec["Remembered"]:
        parts.append("### Remembered\n" + "\n".join(sec["Remembered"]))
    for h, lines in sec[EXTRA]:
        if lines:
            parts.append((f"### {h}\n" if h else "") + "\n".join(lines))
    if sec["Files"]:
        parts.append("### Files\n" + "\n".join(sec["Files"]))
    if not parts:
        return ""
    out = ("## Project memory (.codemitra/memory.md: where the work stands; use it for 'continue' and 'where were "
           "we', and check a file before you rely on it)\n" + "\n\n".join(parts))
    return out if len(out) <= max_chars else out[:max_chars - 1] + "…"


def _rel(root: Path, p: str) -> str:
    try:
        return Path(p).resolve().relative_to(Path(root).resolve()).as_posix()
    except (ValueError, OSError):
        return Path(p).as_posix()


def file_verdict(rel: str, outcome: str, uncovered: set[str]) -> str:
    """E-196: one verdict per file. A turn's passing tests say nothing about a README or a file no test names."""
    if Path(rel).suffix.lower() not in CODE_SUFFIXES:
        return "changed (not code)"
    if outcome == "tests_passed" and rel in uncovered:
        return "no test covers it"
    return VERDICTS.get(outcome, "changed, not tested")


def record_files(root: Path, changed: list[str], outcome: str, when: float | None = None,
                 uncovered: list[str] | None = None) -> None:
    """The record's facts: each changed file gets one line with its own verdict (newest first, one line per file).
    `uncovered`: the changed code files no test names (T.uncovered); worked out here when not given."""
    files = list(dict.fromkeys(f for f in (_rel(root, c) for c in changed if c) if "/.codemitra/" not in "/" + f + "/"))
    if not files:
        return
    if uncovered is None and outcome == "tests_passed":
        from app.core import tools as T
        uncovered = T.uncovered(Path(root), files)
    gap = {_rel(root, u) if Path(u).is_absolute() else Path(u).as_posix() for u in (uncovered or [])}
    stamp = time.strftime("%d %b %H:%M", time.localtime(when or time.time()))
    with _locked(path(root)):
        sec = read(root)
        keep = [x for x in sec["Files"] if not any(x.startswith(f"- `{f}`") for f in files)]
        sec["Files"] = ([f"- `{f}`: {file_verdict(f, outcome, gap)} ({stamp})" for f in files] + keep)[:MAX_FILES]
        _write(root, sec)


def set_where(root: Path, lines: list[str], last_turn: str = "") -> None:
    with _locked(path(root)):
        sec = read(root)
        sec["Where we are"] = (lines + ([f"Last turn: {last_turn}"] if last_turn else [])
                               + [f"Updated: {time.strftime('%Y-%m-%d %H:%M')}"])
        _write(root, sec)


def parse_where(text: str) -> list[str]:
    """The model's note -> its Task / Next / Decided lines, or [] when it has no Task line (then the old note stays).
    A "Done:" line is dropped (E-196): what is done comes from the records, never from the model."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL)
    out = []
    for line in text.splitlines():
        m = re.match(r"\W*(Task|Next|Decided)\W*:[\s*_]*(.+)", line.strip(), re.IGNORECASE)
        if m and m.group(2).strip() and not m.group(2).strip().startswith("<"):
            out.append(f"{m.group(1).capitalize()}: {m.group(2).strip()[:300]}")
    return out if any(x.startswith("Task:") for x in out) else []


def update_where(root: Path, llm, request: str, answer: str, facts: str, timeout_s: float = WHERE_TIMEOUT_S) -> bool:
    """One short model call after a turn that changed files; "Last turn" is `facts` itself. False (and the old note
    kept) on any failure or after `timeout_s`."""
    from app.core import cancel
    old = "\n".join(x for x in read(root)["Where we are"]
                    if not x.startswith(("Updated:", "Last turn:"))) or "(none yet)"
    msg = WHERE_PROMPT.format(old=old, request=(request or "")[:600], answer=(answer or "")[-900:],
                              facts=facts[:900])
    try:
        out = cancel.call(llm.invoke, msg, timeout=timeout_s, what="the memory update")
    except Exception:  # noqa: BLE001 - memory never breaks a turn
        return False
    lines = parse_where(str(getattr(out, "content", out) or ""))
    if lines:
        set_where(root, lines, last_turn=" ".join(facts.split())[:300])
    return bool(lines)


def asked_to_remember(text: str) -> str:
    """The fact in "remember that ...", or "" (also when the message goes on to ask for work)."""
    m = _REMEMBER.match((text or "").strip())
    if not m or _TASK_CLAUSE.search(m.group("fact")):
        return ""
    return " ".join(m.group("fact").split()).rstrip(".")[:300]


def _is_about_me(fact: str) -> bool:
    return bool(_ABOUT_ME.match(fact)) and not _ABOUT_PROJECT.search(fact)


def remember(root: Path, fact: str, about: str = "project") -> str:
    """Save one fact: about="me" (or, with "auto", a fact about you, "I prefer uv") goes to me.md, the rest to this
    project ("my tests use pytest" and "I use pytest here" are about the project)."""
    fact = " ".join((fact or "").split())[:300]
    if not fact:
        return "✗ Nothing to remember."
    if about == "me" or (about == "auto" and _is_about_me(fact)):
        from app.core import signals
        signals.ensure_me()
        me = signals.notes_files(Path(root))[0]
        with _locked(me):
            text = me.read_text(encoding="utf-8") if me.exists() else ""
            if fact.lower() in text.lower():
                return f"Already in {me.name}: {fact}"
            if "## Remembered" not in text:
                text = text.rstrip() + "\n\n## Remembered\n"
            _atomic_write(me, text.rstrip() + f"\n- {fact}\n")
        return f"Saved to {me.name} (every project reads it): {fact}"
    with _locked(path(root)):
        sec = read(root)
        if any(fact.lower() == x.lstrip("- ").lower() for x in sec["Remembered"]):
            return f"Already in memory.md: {fact}"
        sec["Remembered"] = (sec["Remembered"] + [f"- {fact}"])[-MAX_FACTS:]
        _write(root, sec)
    return f"Saved to .codemitra/memory.md: {fact}"


def adopt_context_notes(root: Path, notes: str | None) -> bool:
    """E-196 (one memory): what you wrote under "## Notes" in the old .codemitra/context.md moves into memory.md as
    your own "Notes" section, once; context.md is no longer put into the prompt. `notes`: memory.context_notes()."""
    body = re.sub(r"^## Notes\s*\n?", "", (notes or "").strip()).strip()
    if not body:
        return False
    with _locked(path(root)):
        sec = read(root)
        if any(h == "Notes" for h, _ in sec[EXTRA]):
            return False
        sec[EXTRA].append(("Notes", body.splitlines()))
        _write(root, sec)
    return True


def seed_from_records(root: Path) -> bool:
    """First start with this version: the Files section from the last chat records, so memory starts full."""
    if path(root).exists():
        return False
    from app.core import resume
    turns = [t for t in resume.recent_turns(Path(root)) if t["files"]]
    for t in turns:  # oldest first, so the newest verdict wins
        record_files(root, t["files"], t["outcome"], when=t["t"] or None)
    return bool(turns)
