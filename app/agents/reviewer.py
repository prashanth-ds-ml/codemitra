"""Review Agent — reviews current changes and surfaces actionable issues.

D-109 C3 (Qwen Code Q17, `skills/bundled/review/SKILL.md` 624-660): not one "review this", but three short passes over
the same diff, one angle each, because a small model asked for everything at once reports the first thing it sees.
Every finding carries a failure scenario; the answer ends by saying which angles were walked, so a review that
skipped one says so instead of looking complete.
"""
from __future__ import annotations

from dataclasses import dataclass

from langchain_core.messages import HumanMessage, SystemMessage
from rich.markdown import Markdown

from app.prompts import REVIEWER_SYSTEM_PROMPT as _SYSTEM_PROMPT

NO_ISSUES = "No material issues found."
ANGLES: tuple[tuple[str, str], ...] = (
    ("Line by line", "Read every changed line. Look for wrong logic, off-by-one, wrong conditions, wrong variables, "
                     "unhandled None or empty input, and errors that are swallowed."),
    ("Removed behaviour", "Look only at what the diff removes or replaces (the - lines). What did the old code do that "
                          "the new code no longer does? A check, a case, a return value, a side effect, a caller's "
                          "expectation."),
    ("Python pitfalls", "Look for Python-specific traps: mutable default arguments, late-binding closures in loops, "
                        "`is` vs `==`, integer vs float division, shadowed names or builtins, files or processes "
                        "not closed, bare except, modifying a list while iterating, missing `await`."),
)


@dataclass
class ReviewResponse:
    request: str
    source: str
    summary: str
    tokens_in: int = 0
    tokens_out: int = 0
    ok: bool = True  # False: the reviewer gave no answer (audit B3 #2)


def _ask(llm, angle: str, focus: str, request: str, review_input: str, source: str):
    return llm.invoke([
        SystemMessage(content=_SYSTEM_PROMPT),
        HumanMessage(
            content=(
                f"Review source: {source}\n\n"
                f"User request: {request}\n\n"
                f"Review angle: {angle}. {focus} Report only findings from this angle.\n\n"
                f"Changes to review:\n{review_input}"
            )
        ),
    ])


def run(llm, request: str, review_input: str, *, source: str = "current changes") -> ReviewResponse:
    parts, walked, missing = [], [], []
    tokens_in = tokens_out = 0
    for angle, focus in ANGLES:
        response = _ask(llm, angle, focus, request, review_input, source)
        meta = getattr(response, "usage_metadata", None) or {}
        tokens_in += meta.get("input_tokens", 0)
        tokens_out += meta.get("output_tokens", 0)
        text = (response.content or "").strip()
        if not text:  # audit B3 #2: an empty reply is an error, never a pass
            missing.append(angle)
            parts.append(f"### {angle}\n✗ no answer for this angle.")
            continue
        walked.append(angle)
        if text.rstrip(".").strip().lower() != NO_ISSUES.rstrip(".").lower():  # a clean angle needs no section
            parts.append(f"### {angle}\n{text}")
    ok = not missing
    if not walked:
        summary = "✗ The reviewer gave no answer (an empty model reply). This is not a review: run /review again."
    else:
        summary = "\n\n".join(parts or [NO_ISSUES]) + f"\n\nAngles walked: {', '.join(walked)}." + (
            f" Not walked (no answer): {', '.join(missing)}; run /review again for those." if missing else "")
    return ReviewResponse(request=request, source=source, summary=summary, ok=ok,
                          tokens_in=tokens_in, tokens_out=tokens_out)


def render(response: ReviewResponse):
    return Markdown(response.summary or "")
