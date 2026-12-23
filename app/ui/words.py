"""Plain words for what the user reads (D-115): pytest's result line and a plan's step ids. Only for the screen: the
records and the model keep the exact text."""
from __future__ import annotations

import re

_PART = r"\d+ (?:passed|failed|errors?|warnings?|skipped|deselected|xfailed|xpassed)"
_RESULT = re.compile(rf"\b{_PART}(?:, {_PART})*(?: in [\d.]+s(?: \([\d:]+\))?)?")
_NONE = re.compile(r"\bno tests ran(?: in [\d.]+s)?")
_POINT = re.compile(r"\bAC-(\d{1,3})\b")
_STEP = re.compile(r"\bT(\d{1,3})\b(?=[:\s,.]|$)")


def _s(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _result(m: re.Match) -> str:
    n = {k.rstrip("s"): int(v) for v, k in re.findall(r"(\d+) ([a-z]+)", m.group(0).split(" in ")[0])}
    passed, failed, errors = n.get("passed", 0), n.get("failed", 0), n.get("error", 0)
    if not passed and not failed and not errors:
        return m.group(0)
    said = []
    if failed:
        said.append(f"{failed} of {_s(passed + failed, 'test')} failed" if passed else f"{_s(failed, 'test')} failed")
    if errors and not passed and not failed:  # nothing ran: pytest stopped while it loaded the files
        said.append(f"{_s(errors, 'test file')} could not be loaded")
    elif errors:
        said.append(f"{_s(errors, 'test')} could not run")
    if passed and not failed:
        said.append(f"{_s(passed, 'test')} passed")
    if n.get("skipped"):
        said.append(f"{n['skipped']} skipped")
    return ", ".join(said)


def plain(text: str) -> str:
    """"1 warning, 2 errors in 45.29s" -> "2 test files could not be loaded"."""
    return _NONE.sub("there were no tests to run", _RESULT.sub(_result, str(text or "")))


def steps(text: str) -> str:
    """"T1 check before the work" -> "step 1 check before the work"; "no task makes AC-3 true" -> "no step makes point 3
    true" (the spec card numbers its points)."""
    text = _POINT.sub(r"point \1", re.sub(r"\bno task makes (?=AC-)", "no step makes ", str(text or "")))
    return _STEP.sub(lambda m: f"{'Step' if m.start() == 0 else 'step'} {m.group(1)}", text)
