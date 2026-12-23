"""Small choices of the terminal interface, kept between starts (~/.codemitra/ui.json): the theme, the start count
that turns the tips. A file that cannot be read or written never stops the chat."""
from __future__ import annotations

import json
import pathlib


def _file() -> pathlib.Path:
    from app.config import _codemitra_home
    return _codemitra_home() / "ui.json"


def load() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(**kw) -> None:
    try:
        f = _file()
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({**load(), **kw}, indent=1), encoding="utf-8")
    except OSError:
        pass


def count_start() -> int:
    """How many times the chat was started before this one; counts this one."""
    try:
        n = int(load().get("starts") or 0)
    except (TypeError, ValueError):
        n = 0
    save(starts=n + 1)
    return n
