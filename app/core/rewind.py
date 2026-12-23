"""`/rewind` (D-113): go back to an earlier message of this session: the files as they were before it, the conversation
as it was before it, or both. The files come back through the change journal `/undo` uses.
"""
from __future__ import annotations

import dataclasses
from pathlib import Path

MAX_SHOWN = 9   # one key each in the menu


@dataclasses.dataclass
class Point:
    """Where the session stood just before one of your messages."""
    text: str
    messages: int | None    # how many chat messages there were; None: the chat was summarised or cleared since
    changes: int            # how many change sets there were


def label(p: Point, session_changes: list[list[dict]], n: int = 70) -> str:
    text = " ".join(p.text.split())
    files = len({e.get("path") for e in entries(p, session_changes)})
    return (text if len(text) <= n else text[: n - 1] + "…") + \
        (f"  ({files} file{'s' if files != 1 else ''} changed since)" if files else "")


def entries(p: Point, session_changes: list[list[dict]]) -> list[dict]:
    """Every change made since the point, oldest first."""
    return [e for journal in session_changes[p.changes:] for e in journal]


def _text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def edited_since(changes: list[dict]) -> list[str]:
    """Files you changed yourself after CodeMitra's last write to them: going back would lose those edits."""
    last = {e["path"]: e for e in changes if e.get("path") and isinstance(e.get("after"), str)}
    out = []
    for path, e in last.items():
        now = _text(Path(path))
        if now is not None and now.replace("\r\n", "\n") != e["after"].replace("\r\n", "\n"):
            out.append(Path(path).name)
        elif now is None and not Path(path).exists():
            out.append(Path(path).name + " (deleted)")
    return sorted(out)


def forget_messages(points: list[Point]) -> None:
    """The conversation was summarised or cleared: only files can go back past this."""
    for p in points:
        p.messages = None
