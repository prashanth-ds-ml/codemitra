"""Asking before a shell command or a file change: the approval chooser, trusted commands, diff and move previews, /fix's command parsing.

D-104 D2: moved from app/main.py without change. A name main still owns is used as `M.name`, so a patch
on `app.main` still reaches it."""
import difflib
import pathlib
import re
from app import memory
from app import ui
from app.agents import filesystem
from app.agents import shell as shell_agent

from app import main as M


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
        _print_approval_result(f"Trusted `{command_name}` in {cwd}", approved=True)
        return command

    choice = _choose_approval_option(
        "Run shell command",
        f"{command}\nin {cwd}\n\nRun this command?",
        [
            ("approve", "Yes"),
            ("trust", f"Yes, and don't ask again for `{command_name}` in this directory"),
            ("amend", "Tab to amend — edit the command before running"),
            ("deny", "No, and cancel this command"),
        ],
        fallback_default="approve",
    )
    if choice == "trust":
        memory.trust_shell_command(workspace, cwd, command_name)
        _print_approval_result(f"Approved and trusted `{command_name}` in {cwd}", approved=True)
        return command
    if choice == "amend":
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


def _confirm_tool(tool_name: str, args: dict) -> bool:
    """Ask the user before the filesystem agent executes a guarded file operation."""
    _LABELS = {
        "delete_file":   ("Delete file",   "red"),
        "delete_folder": ("Delete folder", "red"),
        "move_file":     ("Move / rename", "yellow"),
        "create_file":   ("Overwrite file", "yellow"),
        "edit_file":     ("Edit file", "yellow"),
        "update_markdown_file": ("Edit markdown file", "yellow"),
    }
    label, _colour = _LABELS.get(tool_name, (tool_name, "yellow"))

    if tool_name == "move_file":
        detail = f"{args.get('src', '?')}  →  {args.get('dest', '?')}"
    else:
        detail = args.get("path", "?")

    preview = ""
    if tool_name in {"create_file", "edit_file", "update_markdown_file"}:
        preview = _build_diff_preview(detail, args.get("content", ""))
        scope_note = _build_edit_scope_note(preview)
        if scope_note:
            preview = f"{preview}\n\n{scope_note}"
        title = "File diff preview"
    elif tool_name == "move_file":
        preview = _build_move_preview(args.get("src", ""), args.get("dest", ""))
        title = "Destructive operation"
    else:
        title = "Destructive operation"

    choice = _choose_approval_option(
        title,
        f"{label}: {detail}\n\n{preview or 'No preview available.'}\n\n{label} {detail}?",
        [
            ("approve", "Yes"),
            ("deny", "No, skip it"),
        ],
        fallback_default="approve" if tool_name in {"create_file", "edit_file", "update_markdown_file"} else "deny",
    )
    approved = choice == "approve"
    if not approved:
        _print_approval_result("Skipped", approved=False)
    return approved


def _build_diff_preview(path: str, new_content: str, max_lines: int = 60) -> str:
    """Return a small unified diff preview for an existing file overwrite."""
    target = pathlib.Path(path)
    try:
        old_content = target.read_text(encoding="utf-8")
    except Exception as exc:
        return f"(Could not read current file for diff preview: {exc})"

    if old_content == new_content:
        return "(No content changes)"

    diff_lines = list(
        difflib.unified_diff(
            old_content.splitlines(),
            new_content.splitlines(),
            fromfile=f"current\\{target.name}",
            tofile=f"new\\{target.name}",
            lineterm="",
        )
    )
    if len(diff_lines) > max_lines:
        hidden = len(diff_lines) - max_lines
        diff_lines = diff_lines[:max_lines] + [f"... ({hidden} more lines omitted)"]
    return "\n".join(diff_lines)


def _build_edit_scope_note(diff_preview: str) -> str:
    """Return a compact scope hint so operators can spot broad rewrites quickly."""
    lines = diff_preview.splitlines()
    added = sum(1 for line in lines if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in lines if line.startswith("-") and not line.startswith("---"))
    changed = added + removed
    if changed == 0:
        return ""
    note = f"Change scope: +{added} / -{removed} lines."
    if changed > 120:
        return (
            f"{note} This is a broad rewrite; if the task is narrow, consider a smaller targeted edit."
        )
    return note


def _build_move_preview(src: str, dest: str) -> str:
    try:
        source = filesystem._resolve_path(src)
        destination = filesystem._resolve_path(dest)
    except Exception:
        return "Move the selected file or folder. Imports and package names stay unchanged unless you ask for that too."

    if not source.exists():
        return (
            "Source path: not found inside the current workspace\n"
            "Destination: "
            + ("already exists" if destination.exists() else "will be created as the new path")
            + "\nNote: if you meant the current project root folder itself, rename it from the parent directory instead of inside this workspace."
        )

    source_type = "folder" if source.is_dir() else "file"
    destination_state = "already exists" if destination.exists() else "will be created as the new path"
    lines = [
        f"Source type: {source_type}",
        f"Destination: {destination_state}",
        "Note: this only renames/moves the selected path. Imports and package names stay unchanged unless you request that too. Internal code references also stay unchanged by default.",
    ]
    return "\n".join(lines)
