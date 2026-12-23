"""The next message CodeMitra suggests in grey in the empty input box (D-113); Tab takes it, Enter then sends it.

Rules over facts code already has, never a model call: on this machine a model call would cost seconds after every
answer. When nothing clearly comes next, nothing is suggested.
"""
from __future__ import annotations

NEW_PROJECT = "what does this project do?"
COME_BACK = "where did we stop?"


def at_start(*, has_past_work: bool, has_files: bool) -> str:
    """`where did we stop?` is answered from the records, without the model."""
    if has_past_work:
        return COME_BACK
    return NEW_PROJECT if has_files else ""


def after_turn(*, files_changed: int, tests_run: int, last_test_ok: bool | None, has_tests: bool = True) -> str:
    """After a normal answer."""
    if tests_run and last_test_ok is False:
        return "fix the failing test"
    if files_changed and not tests_run:
        return "/test" if has_tests else "/try"
    if files_changed:
        return "/diff"
    return ""


def after_workflow(workflow: str, status: str) -> str:
    """After a workflow's handoff note (Change / Fix)."""
    if status == "done":
        return "/try" if workflow == "change" else "/diff"
    if workflow in ("change", "fix") and status in ("failed", "stopped", "not_checked"):
        return "/last"
    return ""


def after_command(command: str) -> str:
    """After a slash command."""
    return {"/new": "/try", "/add": "/test", "/undo": "/diff"}.get((command.split() or [""])[0].lower(), "")
