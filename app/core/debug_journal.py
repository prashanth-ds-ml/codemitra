"""Debug journal (D-109 C2, Qwen Code Q16: `.qwen/skills/structured-debugging`, `bugfix`).

After the first repair that does not pass, every attempt is written down as hypothesis / change / result in the
project's `.codemitra/debug.md`, and the next attempt reads the whole journal, so a small model sees what it already
believed and what the tests said, instead of guessing again from the failure alone. After STEP_BACK failed attempts
the next one is told to step back: name what each attempt assumed and fix a different cause.

The file is rewritten for each new task (it is a working note, not history; the run records keep the history).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

STEP_BACK = 3
MAX_FIELD = 600
_CAUSE = re.compile(r"^\W*cause\W*:[\s*_`]*(.+?)[\s*_`]*$", re.I | re.M)

STEP_BACK_NOTE = ("{n} attempts did not fix it. Step back before the next one: for each attempt in the journal, say in "
                  "one line what it assumed; say which assumption the test results prove wrong; then fix a different "
                  "cause, not a variant of the same one.")


def hypothesis(reply: str) -> str:
    """The `Cause: ...` line of a reply, or '' when it gave none."""
    m = _CAUSE.search(reply or "")
    return m.group(1).strip()[:MAX_FIELD] if m else ""


@dataclass
class Journal:
    root: Path
    task: str
    entries: list[tuple[str, str, str]] = field(default_factory=list)  # (hypothesis, change, result)

    @property
    def path(self) -> Path:
        return Path(self.root) / ".codemitra" / "debug.md"

    def add(self, hypothesis_text: str, change: str, result: str) -> None:
        """One failed attempt; the file is rewritten whole (best effort: a full disk never stops a repair)."""
        self.entries.append(((hypothesis_text or "(not stated)").strip()[:MAX_FIELD],
                             (change or "(no change)").strip()[:MAX_FIELD * 2], (result or "").strip()[:MAX_FIELD]))
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(self.markdown(), encoding="utf-8")
        except OSError:
            pass

    def markdown(self) -> str:
        parts = [f"# Debug journal\n\nTask: {' '.join(self.task.split())[:400]}\n"]
        for i, (h, c, r) in enumerate(self.entries, 1):
            parts.append(f"## Attempt {i}\n- Hypothesis: {h}\n- Change:\n```\n{c}\n```\n- Result: {r}\n")
        return "\n".join(parts)

    def for_prompt(self) -> str:
        """What the next attempt reads: the journal, and the step-back rule once enough attempts failed."""
        if not self.entries:
            return ""
        text = "\nThe debug journal (.codemitra/debug.md), attempts that did not fix it:\n" + "\n".join(
            f"{i}. Hypothesis: {h}\n   Change: {c}\n   Result: {r}" for i, (h, c, r) in enumerate(self.entries, 1))
        if len(self.entries) >= STEP_BACK:
            text += "\n" + STEP_BACK_NOTE.format(n=len(self.entries))
        return text + "\n"
