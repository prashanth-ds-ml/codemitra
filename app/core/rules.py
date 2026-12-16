"""Path-scoped rules (D-109 C1, Qwen Code Q15: docs/users/features/rules.md).

A rule is a Markdown file in the project's `.codemitra/rules/`. Its first line (or a `---` front-matter block) says
which files it is for:

    paths: app/**/*.py, tests/*.py
    Use pathlib, never os.path. Every new function gets a test in tests/.

When a tool reads or changes a matching file, the rule's text is added to that tool's result, once per turn: the model
sees the rule exactly when it works on those files, and the fixed prompt stays within its budget (SCOPE: ~3K). A rule
with no `paths:` line is for every file. Files are read fresh each time, so an edited rule counts at once.
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path

RULES_DIR = (".codemitra", "rules")
MAX_RULE_CHARS = 1200  # one rule never floods a small context
FILE_TOOLS = ("read_file", "write_file", "edit_file", "append_file")
_PATHS = re.compile(r"^\s*paths\s*:\s*(.*)$", re.I)


@dataclass
class Rule:
    name: str
    globs: tuple[str, ...]  # empty: every file
    text: str


def _parse(name: str, raw: str) -> Rule | None:
    lines = raw.replace("\r\n", "\n").split("\n")
    globs: tuple[str, ...] = ()
    if lines and lines[0].strip() == "---":  # front matter: --- / paths: ... / ---
        end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
        if end is not None:
            for line in lines[1:end]:
                m = _PATHS.match(line)
                if m:
                    globs = _globs(m.group(1))
            lines = lines[end + 1:]
    elif lines:
        m = _PATHS.match(lines[0])
        if m:
            globs, lines = _globs(m.group(1)), lines[1:]
    text = "\n".join(lines).strip()
    return Rule(name, globs, text[:MAX_RULE_CHARS]) if text else None


def _globs(value: str) -> tuple[str, ...]:
    return tuple(g.strip().strip("\"'[]").replace("\\", "/") for g in re.split(r"[,\s]+", value) if g.strip("\"'[] "))


def load(root: Path) -> list[Rule]:
    """The project's rules, sorted by file name; unreadable files are skipped."""
    folder = Path(root).joinpath(*RULES_DIR)
    if not folder.is_dir():
        return []
    out = []
    for f in sorted(folder.glob("*.md")):
        try:
            rule = _parse(f.stem, f.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            continue
        if rule:
            out.append(rule)
    return out


def _match(glob: str, rel: str) -> bool:
    if fnmatch.fnmatch(rel, glob):
        return True
    if "**/" in glob and fnmatch.fnmatch(rel, glob.replace("**/", "")):  # app/**/*.py also matches app/x.py
        return True
    return "/" not in glob and fnmatch.fnmatch(rel.rsplit("/", 1)[-1], glob)  # "*.py" matches in any folder


def matching(rules: list[Rule], rel: str) -> list[Rule]:
    rel = (rel or "").replace("\\", "/").lstrip("./")
    return [r for r in rules if not r.globs or any(_match(g, rel) for g in r.globs)]


def note_for(root: Path, rel: str, given: set[str]) -> str:
    """The rules for `rel` not yet given this turn, as a note to add to the tool's result; marks them given."""
    new = [r for r in matching(load(root), rel) if r.name not in given]
    if not new:
        return ""
    given.update(r.name for r in new)
    return "\n\n" + "\n\n".join(f"[CodeMitra: project rule '{r.name}' for {rel}:]\n{r.text}" for r in new)


def listing(root: Path) -> str:
    """`/rules`: what is there and which files each is for."""
    rules = load(root)
    if not rules:
        return ("No project rules. Add one as `.codemitra/rules/<name>.md`: a first line `paths: app/**/*.py` (the "
                "files it is for; leave it out for every file), then the rule. CodeMitra gives it to the model when "
                "it reads or edits a matching file.")
    return "\n".join(f"- **{r.name}** ({', '.join(r.globs) or 'every file'}): {r.text.splitlines()[0][:100]}"
                     for r in rules)
