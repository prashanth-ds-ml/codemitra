"""Asking before a shell command or a file change: the approval chooser, trusted commands, diff and move previews, /fix's command parsing.

D-104 D2: moved from app/main.py without change. A name main still owns is used as `M.name`, so a patch
on `app.main` still reaches it."""
import pathlib
import re
from app import memory
from app import ui
from app.agents import shell as shell_agent

from app import main as M


ANNOUNCED = {"command": ""}  # the command the chat has just put on screen (E-329: it was shown twice)


def _choose_approval_option(
    title: str,
    prompt: str,
    options: list[tuple[str, str]],
    *,
    fallback_default: str | None = None,
) -> str | None:
    """Show what needs approval as a tool line + detail, then an inline arrow-key menu (D-031)."""
    lines = (prompt or "").rstrip().splitlines()
    question = "What should CodeMitra do?"
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and (lines[-1].strip().endswith("?") or lines[-1].strip().startswith("Choose ")):
        last = lines.pop().strip()
        if last.endswith("?"):
            question = last
    if title:
        M.console.print()
        M.console.print(ui.tool_line(title))
    detail = "\n".join(lines).strip()
    if detail:
        M.console.print(ui.detail_block(detail))
    return ui.menu.choose(M.console, question, options, default=fallback_default)


def _print_approval_result(message: str, *, approved: bool) -> None:
    from rich.text import Text as _T
    M.console.print(_T(f"    {message}", style="m.faint" if approved else "m.err"))


def _shell_command_name(command: str) -> str:
    try:
        parts = shell_agent._split_command(command)
    except ValueError:
        parts = command.strip().split()
    if not parts:
        return command.strip().lower()
    exe = pathlib.Path(parts[0]).name
    return re.sub(r"\.exe$", "", exe, flags=re.IGNORECASE).lower()


def _amend_command(original: str) -> str | None:
    """Let the user edit the command inline before running it.

    Pre-fills the prompt with the original command so the user can adjust it.
    Returns the edited command, or None if the user cancels (Ctrl+C / empty submit).
    """
    from prompt_toolkit import prompt as pt_prompt
    from prompt_toolkit.history import InMemoryHistory

    M.console.print(
        "\n  [m.tool]Amend command[/m.tool] — edit below, then press Enter to run. Ctrl+C to cancel.\n"
    )
    history = InMemoryHistory()
    history.append_string(original)
    try:
        amended = pt_prompt("  $ ", default=original, history=history).strip()
    except (KeyboardInterrupt, EOFError):
        _print_approval_result("Cancelled", approved=False)
        return None
    if not amended:
        _print_approval_result("Cancelled (empty command)", approved=False)
        return None
    if amended != original:
        _print_approval_result(f"Amended to: {amended}", approved=True)
    else:
        _print_approval_result("Approved (unchanged)", approved=True)
    return amended


def _confirm_shell(command: str, cwd: str) -> str | None:
    """Ask the user before the shell agent runs any command.

    Returns the (possibly amended) command string to run, or None to deny.
    """
    workspace = shell_agent._config.root_workspace or cwd
    command_name = _shell_command_name(command)
    # Inline code (python -c, node -e, ...) is never covered by "trusted": the program name says nothing about
    # what the code does (2026-11-06: `python -c "os.makedirs(...)"` ran without asking).
    if memory.is_shell_command_trusted(workspace, cwd, command_name) and not shell_agent.runs_inline_code(command):
        return command  # E-329: you said so before; the command itself is on screen

    from app.ui.render import SHELL_SHOWN
    on_screen = command == ANNOUNCED["command"] and len(command) <= SHELL_SHOWN and command == " ".join(command.split())
    here = pathlib.Path(cwd).resolve() == pathlib.Path(workspace).resolve()
    detail = "" if on_screen and here else f"in {cwd}" if on_screen else f"{command}\nin {cwd}"
    choice = _choose_approval_option(
        "" if on_screen else "Run shell command",
        f"{detail}\n\nRun this command?",
        [
            ("approve", "Yes"),
            ("trust", f"Yes, and don't ask again for `{command_name}` in this directory"),
            ("amend", "Edit the command before running"),
            ("deny", "No, and cancel this command"),
        ],
        fallback_default="approve",
    )
    if choice == "trust":
        memory.trust_shell_command(workspace, cwd, command_name)
        _print_approval_result(f"Approved and trusted `{command_name}` in {cwd}", approved=True)
        return command
    if choice == "amend":
        with ui.work.hold():
            return _amend_command(command)
    approved = choice == "approve"
    if not approved:
        _print_approval_result("Skipped", approved=False)
    return command if approved else None


def _extract_fix_command(raw: str, *, last_command: str | None = None) -> str | None:
    target = raw.strip()[4:].strip()
    if not target:
        return last_command
    if target.lower().startswith("/run "):
        return target[5:].strip() or last_command
    return _extract_command(target).strip() or last_command


def _build_fix_usage(last_command: str | None = None) -> str:
    example = last_command or "pytest"
    return (
        "Usage: `/fix <failing command>`\n\n"
        f"Example: `/fix {example}`\n\n"
        "If you already ran a command in this session, `/fix` without arguments will reuse it."
    )


def _extract_command(request: str) -> str:
    """Pull a bare shell command out of a natural-language request.

    Looks for backtick-quoted text first, then takes the whole request as-is
    so the shell agent's LLM loop can handle it directly.
    """
    import re
    match = re.search(r"`([^`]+)`", request)
    return match.group(1) if match else request


