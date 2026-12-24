"""One-line tool steps and small status lines, in place of the old panels.

    ✓ Read snake/game.py
      ⎿  84 lines
"""
from __future__ import annotations

import re

from rich.console import Group
from rich.text import Text

from app.plural import counted
from app.ui.theme import P
from app.ui.words import plain, steps

MARK = "●"  # begins, or neither good nor bad; ✓ and ✗ say how it went, without needing the colour (D-118)
ELBOW = "⎿"

# tool name -> the verb shown to the user
_ACTIONS = {
    "read_file": "Read", "read_document": "Read", "get_file_tree": "List", "list_directory": "List",
    "search_text": "Search", "search_in_files": "Search", "grep_symbol": "Search", "find_definition": "Search",
    "create_file": "Write", "create_markdown_file": "Write", "edit_file": "Edit", "update_markdown_file": "Edit",
    "create_folder": "Create", "move_file": "Move", "delete_file": "Delete", "delete_folder": "Delete",
    "create_venv": "Setup", "install_packages": "Install", "run_command": "Run",
    "git_status": "Git", "git_diff": "Git", "git_commit": "Commit",
    "write_file": "Write", "run_tests": "Tests", "search": "Search",
    "list_files": "List",
}


_CODE_SPAN = re.compile(r"`([^`\n]+)`")


def note_line(text: str, style: str = "m.tool", indent: int = 2):
    """One line of CodeMitra's own text (audit 2026-12-10): `code` spans styled instead of raw backticks, and a long
    line (a URL) wraps under its indent instead of at column 0. A deeper leading indent in `text` is kept."""
    from rich.padding import Padding

    body = str(text)
    lead = len(body) - len(body.lstrip(" "))
    body = body.strip(" ")
    out = Text(style=style)
    pos = 0
    for m in _CODE_SPAN.finditer(body):
        out.append(body[pos:m.start()])
        out.append(m.group(1), style="m.info")
        pos = m.end()
    out.append(body[pos:])
    return Padding(out, (0, 0, 0, max(indent, lead)))


def action_for(tool: str) -> str:
    return _ACTIONS.get(tool, tool.replace("_", " ").title())


def format_tokens(n: int) -> str:
    if n >= 1000:
        return f"{n / 1000:.1f}K"
    return str(n)


def tool_line(action: str, target: str = "", *, ok: bool | None = None, detail: str = "",
              added: int | None = None, removed: int | None = None) -> Text:
    """`✓ Action target  +a −r` with an optional `⎿ detail` line under it."""
    failed = ok is False
    line = Text()
    line.append(("✗" if failed else "✓" if ok else MARK) + " ", style="m.err" if failed else "m.accent")
    detail = _CODE_SPAN.sub(r"\1", detail)
    line.append(action, style="m.tool")
    if target:
        line.append(" " + target, style="m.dim")
    if added is not None or removed is not None:
        line.append("  ")
        line.append(f"+{added or 0}", style="m.ok")
        line.append(" ")
        line.append(f"−{removed or 0}", style="m.err")
    if detail:
        line.append(f"\n  {ELBOW}  ", style="m.faint")
        line.append(detail, style="m.err" if failed else "m.dim")
    return line


def _short(text: str, n: int = 100) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _target(tool: str, args: dict) -> str:
    if tool == "move_file":
        return f"{args.get('src', '')} → {args.get('dest', '')}"
    if tool == "run_command":
        return _short(args.get("command", ""), 80)
    if tool in ("search_text", "search_in_files"):
        return f'"{_short(str(args.get("pattern") or args.get("query") or ""), 40)}"'
    if tool in ("grep_symbol", "find_definition"):
        return str(args.get("symbol") or args.get("name") or "")
    if tool == "git_commit":
        return _short(str(args.get("message", "")), 60)
    return str(args.get("path") or args.get("project_path") or "")


def _detail(tool: str, output: str, ok: bool) -> str:
    out = (output or "").strip()
    if not ok:
        first = out.lstrip("✗").strip().splitlines()
        return _short(first[0] if first else "failed", 120)
    lines = out.splitlines()
    if tool in ("read_file", "read_document"):
        return f"{len(lines)} line{'s' * (len(lines) != 1)}"
    if tool in ("list_directory", "get_file_tree"):
        return f"{len(lines)} entries"
    if tool in ("search_text", "search_in_files", "grep_symbol", "find_definition"):
        hits = [ln for ln in lines if ln.strip()]
        return "no matches" if not hits or "no match" in out.lower() else f"{len(hits)} matches"
    return ""


def step_line(tool: str, args: dict, output: str, ok: bool) -> Text:
    """One tool step from a tool name, its args and its output."""
    return tool_line(action_for(tool), _target(tool, args or {}), ok=ok, detail=_detail(tool, output, ok))


def agent_steps(steps) -> Group:
    """All steps of an AgentResponse (objects with .tool, .args, .output, .ok)."""
    return Group(*(step_line(s.tool, s.args, s.output, s.ok) for s in steps))


SHELL_SHOWN = 90  # a longer command is cut on its line (the approval then shows all of it)


def shell_start(command: str) -> Text:
    return tool_line("Run", _short(command, SHELL_SHOWN))


def shell_done(result) -> Text:
    """The `⎿` line after a command's live output."""
    t = Text("  " + ELBOW + "  ", style="m.faint")
    if getattr(result, "denied", False):
        t.append("skipped: you declined", style="m.dim")
    elif getattr(result, "still_running", False):  # E-041: a game / server still running is not a failure
        t.append(f"still running after {getattr(result, 'timeout_s', 0):.0f}s, no errors · stopped", style="m.info")
    elif getattr(result, "timed_out", False):
        t.append("timed out", style="m.err")
    elif result.exit_code == 0:
        n = len(result.output_lines)
        t.append("done" + (f" · {n} line{'s' * (n != 1)} of output" if n else ""), style="m.ok")
    else:
        t.append(f"failed · exit {result.exit_code}", style="m.err")
        last = next((ln.strip() for ln in reversed(getattr(result, "output_lines", []) or []) if ln.strip()), "")
        if last:  # say why, not only "failed" (2026-11-06: 30 failures with no visible reason)
            t.append(f" · {last[:120]}", style="m.err")
    hidden = getattr(result, "hidden_lines", 0) or 0
    if hidden:
        t.append(f"  … +{hidden} lines (ctrl+o)", style="m.faint")
    return t


def thinking_done(seconds: float, tokens: int, *, hint: bool = True) -> Text:
    t = Text(f"✻ Thought for {seconds:.0f}s", style="m.dim")
    if tokens:
        t.append(f" · {format_tokens(tokens)} tokens", style="m.dim")
    if hint:
        t.append("  (ctrl+o to show)", style="m.faint")
    return t


def turn_footer(seconds: float, tokens_in: int, tokens_out: int) -> Text:
    return Text(
        f"  {seconds:.0f}s · ↑ {format_tokens(tokens_in)} ↓ {format_tokens(tokens_out)} tokens",
        style="m.faint",
    )


def detail_block(text: str, *, indent: str = "    ", max_lines: int = 80) -> Text:
    """Indented detail under a tool line; unified-diff lines are coloured (+ green, - red, @@ mint)."""
    out = Text()
    lines = (text or "").rstrip().splitlines()
    for n, line in enumerate(lines[:max_lines]):
        if n:
            out.append("\n")
        if line.startswith("+") and not line.startswith("+++"):
            style = "m.add"
        elif line.startswith("-") and not line.startswith("---"):
            style = "m.del"
        elif line.startswith("@@"):
            style = "m.info"
        elif line.startswith(("+++", "---")):
            style = "m.faint"
        else:
            style = "m.text"
        out.append(indent + line, style=style)
    if len(lines) > max_lines:
        out.append(f"\n{indent}… {len(lines) - max_lines} more lines", style="m.faint")
    return out


def turn_summary(*, seconds: float, steps: int, files: int, tests_run: int, last_test_ok, stopped: bool = False,
                 uncovered: list | None = None, deleted: list[str] | None = None) -> Text:
    """The end of a turn at a glance (D-113): what changed, whether tests back it, how long. "Done" is said only for
    a change whose tests did not fail and that was not stopped."""
    took = _took(seconds)
    if not files:
        t = Text("  ")
        if tests_run and last_test_ok is not None:
            t.append("✓ tests passed · " if last_test_ok else "✗ tests failing · ",
                     style="m.ok" if last_test_ok else "m.err")
        t.append(("stopped · " if stopped else "") + f"{steps} step{'s' if steps != 1 else ''} · {took}",
                 style="m.faint")
        return t
    if deleted and len(deleted) == files and not tests_run and not stopped:  # D-121: only a delete, checked on the disk
        return Text.assemble(("  ✓ Deleted", "m.ok"), (f" {', '.join(deleted[:3])}" + (" …" if files > 3 else ""), "m.text"),
                             (f" · /undo brings {'it' if files == 1 else 'them'} back · {took}", "m.faint"))
    failing = bool(tests_run) and last_test_ok is False
    mark, word, style = ("✗", "Not done yet", "m.err") if failing else ("–", "Stopped", "m.info") if stopped else \
        ("✓", "Done", "m.ok") if tests_run and last_test_ok and not uncovered else ("–", "Changed", "m.info")
    t = Text.assemble((f"  {mark} {word}", style), (f" {counted(files, 'file')}" if word == "Changed" else f" · {counted(files, 'file')} changed", "m.text"))
    if failing:
        t.append(" · tests failing", style="m.err")
    elif not tests_run or last_test_ok is None:
        t.append(" · not tested", style="m.info")
    elif uncovered:
        t.append(f" · tests passed, but none covers {', '.join(str(u) for u in uncovered[:2])}", style="m.info")
    else:
        t.append(" · tests passed", style="m.ok")
    t.append(f" · {took}", style="m.faint")
    return t


def _took(seconds: float) -> str:
    mins, secs = divmod(int(seconds), 60)
    return f"{mins}m {secs:02d}s" if mins else f"{secs}s"


_NOTE_HEAD = re.compile(r"\[(\w+)\] (\w+): ")
_ENDED = {"done": ("✓ Done", "m.ok"), "failed": ("✗ Not done yet", "m.err"), "stopped": ("– Stopped", "m.info"),
          "not_checked": ("– Not fully checked", "m.info")}


def note_card(text: str) -> Text:
    """How a workflow ended (D-115): its handoff note in plain words, without the lines that say nothing."""
    out, failed = Text(), False
    for line in str(text).splitlines():
        head = _NOTE_HEAD.match(line)
        if head:
            said, style = _ENDED.get(head.group(2), (head.group(2), "m.info"))
            title, failed = _short(line[head.end():], 80), head.group(2) == "failed"
            out.append(f"  {said}", style=f"bold {P['ok' if style == 'm.ok' else 'err' if style == 'm.err' else 'info']}")
            out.append(f" · {title}" if title else "", style="m.text")
            continue
        label, sep, rest = line.partition(": ")
        if sep and rest in ("nothing", "nothing left"):
            continue
        out.append("\n")
        if not sep:
            out.append(f"  {plain(line)}", style="m.text")
            continue
        label = "Still open" if failed and label == "Not checked" else label  # it was checked, and it does not hold
        out.append(f"    {label}: ", style="m.accent" if label == "Next" else "m.faint")
        out.append(steps(plain(rest)).replace("`", ""), style="m.text")
    return out


SPEC_FILES = 6


def spec_card(spec, tasks, files: list[str], problem: str = "") -> Text:
    """A spec at a glance, for your yes or no (D-115): the whole text is one choice away."""
    def part(name: str) -> str:
        m = re.search(rf"^##\s*{name}\s*\n(.*?)(?=^##\s|\Z)", spec.text, re.I | re.M | re.S)
        return m.group(1).strip() if m else ""

    out = Text.assemble(("  " + (spec.title or "The plan").replace("`", ""), "m.accent.b"))
    goal = " ".join(part("Goal").replace("`", "").split())
    if goal:
        out.append("\n  " + _short(goal, 260), style="m.text")

    def rows(label: str, items: list[str], marks: list[str] | None = None, style: str = "m.text") -> None:
        if items:
            out.append(f"\n\n  {label}", style="m.dim")
        for n, item in enumerate(items):
            out.append(f"\n    {marks[n] if marks else '•'} ", style="m.faint")
            out.append(item.replace("`", ""), style=style)

    rows(f"{len(tasks)} step{'s' if len(tasks) != 1 else ''}", [_short(t.title, 110) for t in tasks])
    shown = files[:SPEC_FILES]
    if shown:
        rows("Files", [", ".join(shown) + (f" and {len(files) - len(shown)} more" if len(files) > len(shown) else "")])
    rows("Done when", [_short(c.text, 150) + (" (you check)" if c.by_you else "") for c in spec.criteria],
         [f"{re.sub(r'[^0-9]', '', c.id)}." for c in spec.criteria])
    rows("Needs installing", [", ".join(spec.packages)] if spec.packages else [])
    if problem:
        out.append("\n\n  ⚠  A problem in this spec: ", style="m.err")
        out.append(steps(problem), style="m.info")
    return out


class Reads:
    """Files read one after another become one line (D-113): "Read 4 files", with their names under it. Held until
    something else is shown, so `flush` comes before every other print and at the end of the turn."""

    def __init__(self, console) -> None:
        self.console = console
        self.held: list[tuple[str, dict, str]] = []

    def add(self, tool: str, args: dict, output: str) -> None:
        self.held.append((tool, args, output))

    def flush(self) -> None:
        held, self.held = self.held, []
        if len(held) == 1:
            self.console.print(step_line(*held[0], True))
        elif held:
            names = list(dict.fromkeys(_target(tool, args or {}) for tool, args, _ in held))
            if len(names) == 1:
                self.console.print(tool_line("Read", names[0], ok=True, detail=f"{len(held)} parts"))
                return
            shown = ", ".join(names[:6]) + (f" and {len(names) - 6} more" if len(names) > 6 else "")
            self.console.print(tool_line("Read", f"{len(names)} files", ok=True, detail=shown))
