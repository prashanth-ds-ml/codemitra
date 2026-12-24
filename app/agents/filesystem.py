from __future__ import annotations

import base64
import pathlib
import shutil
import subprocess

from langchain_core.tools import tool

from app import memory
from app.policy import Policy, load_policy

# ─── Permissions ────────────────────────────────────────────────────────────__

# Safe tools enabled by default.
_DEFAULT_TOOLS: set[str] = {
    "git_status",
    "git_diff",
}

# Executables allowed when run_command is enabled.
_DEFAULT_COMMANDS: set[str] = {
    "python", "python3", "pip", "pip3",
    "git", "npm", "node", "uvicorn",
}


class PermissionGuard:
    """
    Controls what the filesystem agent is allowed to do.

    workspace       – if set, all path arguments must live inside this directory.
    allowed_tools   – set of tool names the agent may call.
    allowed_commands– executables permitted when run_command is enabled.
    policy          – Policy engine for deny-first rule evaluation.
    """

    def __init__(
        self,
        workspace: str | None = None,
        allowed_roots: list[str] | None = None,
        allowed_tools: set[str] | None = None,
        allowed_commands: set[str] | None = None,
        confirm_fn=None,
        require_diff_approval: bool = False,
        policy: Policy | None = None,
        policy_path: str | None = None,
    ) -> None:
        self.workspace = pathlib.Path(workspace).resolve() if workspace else None
        self.allowed_roots = [pathlib.Path(root).resolve() for root in (allowed_roots or [])]
        self.allowed_tools = allowed_tools if allowed_tools is not None else set(_DEFAULT_TOOLS)
        self.allowed_commands = allowed_commands if allowed_commands is not None else set(_DEFAULT_COMMANDS)
        # Callable(tool_name, args_dict) -> bool. None = auto-approve (no TTY).
        self.confirm_fn = confirm_fn
        self.require_diff_approval = require_diff_approval
        self.policy = policy or load_policy(policy_path)

    # ── Checks ────────────────────────────────────────────────────────────────

    def check_path(self, *paths: str) -> str | None:
        """Return an error string if any path escapes the workspace, else None."""
        if self.workspace is None and not self.allowed_roots:
            # E-003: fail closed. Without a workspace there is nothing to keep the model inside.
            return "✗ Permission denied: no workspace is set, so CodeMitra does not touch files"
        for p in paths:
            resolved = _resolve_path(p)
            roots = ([self.workspace] if self.workspace else []) + self.allowed_roots
            if not any(_is_relative_to(resolved, root) for root in roots):
                return f"✗ Permission denied: '{p}' is outside the allowed roots"
            if _is_sensitive_path(resolved):
                return f"✗ Permission denied: '{p}' looks like a secret or environment file"
        return None

# Module-level guard — replace with configure() to change settings.
_guard = PermissionGuard()
_active_change_set: list[dict] | None = None


def configure(
    workspace: str | None = None,
    allowed_roots: list[str] | None = None,
    allowed_tools: set[str] | None = None,
    allowed_commands: set[str] | None = None,
    confirm_fn=None,
    require_diff_approval: bool = False,
    policy: Policy | None = None,
    policy_path: str | None = None,
) -> None:
    """
    Update the permission guard for this session.

    Examples
    --------
    # Lock agent to a specific project folder
    filesystem.configure(workspace="C:/Users/dev/projects/myapi")

    # Also allow destructive tools
    filesystem.configure(
        workspace="C:/Users/dev/projects/myapi",
        allowed_tools=filesystem._DEFAULT_TOOLS | {"delete_file", "run_command"},
    )
    """
    global _guard
    _guard = PermissionGuard(
        workspace=workspace,
        allowed_roots=allowed_roots,
        allowed_tools=allowed_tools,
        allowed_commands=allowed_commands,
        confirm_fn=confirm_fn,
        require_diff_approval=require_diff_approval,
        policy=policy,
        policy_path=policy_path,
    )


# ─── System prompt ─── (defined in app/prompts.py as FILESYSTEM_SYSTEM_PROMPT)


# ─── Tools ────────────────────────────────────────────────────────────────────

def _resolve_path(path: str | None) -> pathlib.Path:
    target = pathlib.Path(path or ".")
    if not target.is_absolute() and _guard.workspace is not None:
        workspace = pathlib.Path(_guard.workspace)
        parts = target.parts
        # E-019: models often start a relative path with the workspace's own folder name
        # ("codemitra-playground/levels/..." inside codemitra-playground), which nested a copy of the project.
        # Drop that first part unless a real subfolder of that name exists.
        if len(parts) > 1 and parts[0].lower() == workspace.name.lower() and not (workspace / parts[0]).exists():
            target = pathlib.Path(*parts[1:])
        target = workspace / target
    return target.resolve()


def _is_relative_to(path: pathlib.Path, root: pathlib.Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _is_sensitive_path(path: pathlib.Path) -> bool:
    name = path.name.lower()
    if name == ".env" or name.startswith(".env."):
        return True
    if name in {"secret", "secrets"}:
        return True
    if name.startswith("secret.") or name.startswith("secrets."):
        return True
    return False


# ─── Git tools ───────────────────────────────────────────────────────────────

@tool
def git_status(cwd: str = ".") -> str:
    """Show the git working tree status (short format) for a repository."""
    if err := _guard.check_path(cwd):
        return err
    try:
        resolved_cwd = _resolve_path(cwd)
        result = subprocess.run(
            ["git", "status", "--short", "--branch"],
            cwd=resolved_cwd, capture_output=True, text=True, timeout=60
        )
        output = result.stdout.strip() or "(nothing to report)"
        return f"✓ git status\n{output}" if result.returncode == 0 else f"✗ {result.stderr.strip()}"
    except Exception as exc:
        return f"✗ git_status failed: {exc}"


@tool
def git_diff(cwd: str = ".", staged: bool = False) -> str:
    """Show the diff of unstaged changes (staged=False) or staged changes (staged=True)."""
    if err := _guard.check_path(cwd):
        return err
    try:
        resolved_cwd = _resolve_path(cwd)
        args = ["git", "diff"]
        if staged:
            args.append("--staged")
        result = subprocess.run(args, cwd=resolved_cwd, capture_output=True, text=True, timeout=60)
        output = result.stdout.strip() or "(no diff)"
        return f"✓ git diff\n{output}" if result.returncode == 0 else f"✗ {result.stderr.strip()}"
    except Exception as exc:
        return f"✗ git_diff failed: {exc}"


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _restore_file(path: pathlib.Path, snapshot: dict | str | None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    from app.core.tools import write_exact
    if isinstance(snapshot, str) or snapshot is None:
        write_exact(path, snapshot or "")  # E-254: no CRLF added on Windows
        return
    if snapshot.get("kind") == "base64":
        path.write_bytes(base64.b64decode(snapshot.get("content", "")))
        return
    write_exact(path, snapshot.get("content", ""))


def undo_last_change_set(workspace: str) -> str:
    """Undo the last persisted create/move/delete file change set for this workspace."""
    from app.core import shell_backup
    from app.core.tools import write_exact
    change_set = memory.load_last_change_set(workspace)
    if not change_set:
        return "No undoable change set is available yet."

    entries = change_set.get("entries") or []
    unsupported = [
        entry for entry in entries
        if entry.get("undo_supported") is False
    ]
    if unsupported:
        reasons = "; ".join(entry.get("reason", "unsupported operation") for entry in unsupported[:2])
        return f"Cannot undo the last change set safely. {reasons}"

    try:
        for entry in reversed(entries):
            kind = entry.get("kind")
            if kind == "create_folder":
                target = pathlib.Path(entry["path"])
                if target.exists() and target.is_dir():
                    try:
                        target.rmdir()
                    except OSError:
                        pass
            elif kind == "create_file":
                target = pathlib.Path(entry["path"])
                if shell_backup.restore(entry):  # D-104 B4: a shell command's change: the exact old bytes
                    pass
                elif entry.get("existed"):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    write_exact(target, entry.get("before_raw") or entry.get("before") or "")
                elif target.exists():
                    target.unlink()
            elif kind == "delete_file":
                target = pathlib.Path(entry["path"])
                _restore_file(target, entry.get("before"))
            elif kind == "delete_folder":
                target = pathlib.Path(entry["path"])
                snapshot = entry.get("snapshot") or {}
                target.mkdir(parents=True, exist_ok=True)
                for relative_dir in snapshot.get("directories", []):
                    (target / relative_dir).mkdir(parents=True, exist_ok=True)
                for file_entry in snapshot.get("files", []):
                    _restore_file(target / file_entry["path"], file_entry.get("snapshot"))
            elif kind == "move_file":
                src = pathlib.Path(entry["src"])
                dest = pathlib.Path(entry["dest"])
                if not dest.exists():
                    return f"Cannot undo the last rename because `{dest}` no longer exists."
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dest), str(src))
        memory.clear_last_change_set(workspace)
        back = ", ".join(f"`{pathlib.Path(e['path']).name}`" for e in entries if e.get("trash"))
        if back and all(e.get("trash") for e in entries):
            return f"Brought back {back}, as it was."
        return f"Undid {len(entries)} change step{'s' if len(entries) != 1 else ''} from the last change set."
    except Exception as exc:
        return f"Undo failed: {exc}"


# ─── MCP tools (D-028): the model sees two small tools, not every server's tool list ──

# ─── All tools (unfiltered) ───────────────────────────────────────────────────

_ALL_TOOLS = [
    git_status,
    git_diff,
]


# ─── Public API ───────────────────────────────────────────────────────────────


