"""The harness settings CodeMitra can tune itself (Harness²-style self-improvement, step 1).

Everything the improve loop may change lives here, not in code:
    rules   extra lines added to the chat and solve prompts ("learned rules")
    tools   replacement descriptions for tools, by name
    limits  step limits and guard settings

Active file: ~/.codemitra/harness.toml (or $CODEMITRA_HARNESS). Every save also writes a copy to ~/.codemitra/harness/history/,
so each change can be traced and reverted. A missing or broken file means the built-in defaults: CodeMitra never breaks
because of this file.
"""
from __future__ import annotations

import copy
import os
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_LIMITS = {
    "chat_max_steps": 40,
    "solve_max_steps": 20,   # D-094 C5: Qwen-Agent caps a run at 20 model calls; was 40 (~35 used per exercise)
    "explain_max_steps": 6,   # D-068 step 2: a question about the code: read only, then answer
    "deep_max_steps": 14,     # D-078 1b: a "deep dive" look-up: several searches and pages before the answer
    "deep_min_searches": 3,   # searches a deep dive is nudged to make (1 = off)
    "deep_min_pages": 4,      # pages a deep dive is nudged to open (1 = off)
    "auto_test_rounds": 3,    # D-078 #2: tests run after each change; failing rounds before "stop and say" (1 = off)
    "max_repeats": 2,        # identical calls allowed before they are refused
    "max_failures": 4,       # failures of one tool in a row before the turn stops
    "fresh_round_after": 3,  # failing test runs in a row before solve starts a fresh round
}
MAX_RULES = 4               # keeps the prompt small (the 3K budget); 12 -> 4 (E-106: the phased loop measured over budget)
MAX_TOOL_TEXTS = 1          # learned tool descriptions kept (the newest); with MAX_RULES the phased worst case fits 3K
MAX_RULE_CHARS = 240
MAX_LESSONS = 2             # W8: approved CodeMitra lessons in the prompt (the newest); measured in the budget test
MAX_LESSON_CHARS = 200
MAX_TOOL_CHARS = 220          # with MAX_RULES full rules, the worst case stays in the budget (CI); 300 -> 250 when append_file and check_code were added, 250 -> 220 with package_info (must-have 11)


@dataclass
class Harness:
    version: int = 0
    rules: list[str] = field(default_factory=list)
    tools: dict[str, str] = field(default_factory=dict)
    limits: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_LIMITS))
    note: str = ""          # why this version exists
    source: str = "defaults"

    def limit(self, name: str) -> int:
        return int(self.limits.get(name, DEFAULT_LIMITS[name]))

    def copy(self) -> "Harness":
        return copy.deepcopy(self)


def home() -> Path:
    from app import migrate  # D-080: ~/.codemitra, or ~/.mitra until it has moved
    return migrate.resolve_home()


def active_path() -> Path:
    return Path(os.environ.get("CODEMITRA_HARNESS") or home() / "harness.toml")


def _cut(text: str, limit: int, what: str, cut: list) -> str:
    """Within the limit, at a word and marked with …; a cut is noted (review: no silent truncation)."""
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    cut.append(what)
    return text[:limit - 1].rsplit(" ", 1)[0] + "…"


def _clean(h: Harness) -> Harness:
    cut: list[str] = []
    rules = [_cut(r, MAX_RULE_CHARS, f"rule {i + 1}", cut) for i, r in enumerate(h.rules) if str(r).strip()]
    if len(rules) > MAX_RULES:  # the newest are kept (as improve.Change.apply does), and the drop is said
        cut.append(f"{len(rules) - MAX_RULES} oldest rule(s) left out")
    h.rules = rules[-MAX_RULES:]
    tools = {str(k): _cut(v, MAX_TOOL_CHARS, f"tool text {k}", cut) for k, v in h.tools.items() if str(v).strip()}
    if len(tools) > MAX_TOOL_TEXTS:
        cut.append(f"{len(tools) - MAX_TOOL_TEXTS} oldest tool text(s) left out")
    h.tools = dict(list(tools.items())[-MAX_TOOL_TEXTS:])
    if cut:
        import sys
        print(f"codemitra: harness v{h.version}: shortened to fit the prompt budget: {', '.join(cut)}", file=sys.stderr)
    limits = dict(DEFAULT_LIMITS)
    for k, v in (h.limits or {}).items():
        if k in DEFAULT_LIMITS:
            try:
                limits[k] = max(1, min(200, int(v)))
            except (TypeError, ValueError):
                pass
    h.limits = limits
    return h


def load(path: Path | None = None) -> Harness:
    p = Path(path) if path else active_path()
    try:
        data = tomllib.loads(p.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return Harness()
    return _clean(Harness(version=int(data.get("version", 0) or 0), rules=list(data.get("rules", [])),
                          tools=dict(data.get("tools", {})), limits=dict(data.get("limits", {})),
                          note=str(data.get("note", "")), source=str(p)))


def to_toml(h: Harness) -> str:
    import tomli_w

    return tomli_w.dumps({"version": h.version, "note": h.note, "rules": h.rules, "tools": h.tools,
                          "limits": h.limits})


def save(h: Harness, note: str, path: Path | None = None) -> Path:
    """Write a new version (version + 1) as the active harness and keep a copy in history. Returns the history file."""
    h = _clean(h.copy())
    h.version += 1
    h.note = note
    p = Path(path) if path else active_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    text = to_toml(h)
    p.write_text(text, encoding="utf-8")
    hist = p.parent / "harness" / "history"
    hist.mkdir(parents=True, exist_ok=True)
    copy_path = hist / f"{time.strftime('%Y%m%d-%H%M%S')}-v{h.version}.toml"
    copy_path.write_text(text, encoding="utf-8")
    return copy_path


_SAID: set[str] = set()


def approved_lessons() -> list[str]:
    """W8: the CodeMitra lessons you approved in `codemitra improve` (fix_memory), newest MAX_LESSONS, each cut to
    MAX_LESSON_CHARS (said, never silent). A broken file means none."""
    try:
        from app.core import fix_memory
        rows = fix_memory.approved_lessons()
    except Exception:  # noqa: BLE001 - the prompt never breaks because of this file
        return []
    cut: list[str] = []
    out = [_cut(r.get("lesson", ""), MAX_LESSON_CHARS, f"lesson {i + 1}", cut)
           for i, r in enumerate(rows) if str(r.get("lesson", "")).strip()]
    said = ", ".join(cut)
    if cut and said not in _SAID:  # once per process: the judge builds this prompt for every case
        _SAID.add(said)
        import sys
        print(f"codemitra: approved lessons shortened to fit the prompt budget: {said}", file=sys.stderr)
    return out[-MAX_LESSONS:]


def apply_prompt(base: str, h: Harness, lessons: list[str] | None = None) -> str:
    """The fixed prompt + the kept rules + the lessons you approved (W8; None = read them from ~/.codemitra)."""
    lessons = approved_lessons() if lessons is None else lessons[-MAX_LESSONS:]
    if h.rules:
        base += "\n\nRules learned from earlier runs:\n" + "\n".join(f"- {r}" for r in h.rules)
    if lessons:
        base += "\n\nLessons you approved:\n" + "\n".join(f"- {x[:MAX_LESSON_CHARS]}" for x in lessons)
    return base


def apply_tools(specs: list[dict], h: Harness) -> list[dict]:
    if not h.tools:
        return specs
    out = []
    for s in specs:
        if s["name"] in h.tools:
            s = {**s, "description": h.tools[s["name"]]}
        out.append(s)
    return out
