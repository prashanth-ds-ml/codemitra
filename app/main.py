import difflib
import os
import json
import pathlib
import re
import subprocess
import sys
import time
import traceback
from datetime import datetime

import typer
from langchain_core.messages import HumanMessage, SystemMessage

from rich.console import Console
from app.ui.theme import md as Markdown  # D-076: theme styles + Phosphor code
from rich.table import Table
from rich.text import Text

from app.llm import get_local_llm, probe_ollama, thinking_setting
from app.agents import filesystem
from app.agents import reviewer as reviewer_agent
from app.agents import session as session_agent
from app.agents import shell as shell_agent
from app.agents import web as web_agent
from app import ui
from app import config, logs as app_logs, memory, skills as skills_registry, mcp as mcp_registry, policy as policy_module, events as event_bus, workflows

cli = typer.Typer(invoke_without_command=True, add_completion=False)


def _utf8_streams(streams=None) -> None:
    """E-062: output redirected to a file or pipe on Windows is cp1252, so `codemitra night ... > night.log` crashed on
    the first ✗ / ✓ before anything ran. Such streams are switched to UTF-8 (unknown characters replaced)."""
    for stream in streams if streams is not None else (sys.stdout, sys.stderr):
        enc = (getattr(stream, "encoding", "") or "").lower().replace("-", "").replace("_", "")
        if enc != "utf8" and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


_utf8_streams()
console = ui.apply(Console())




def _say(markdown_text: str) -> None:
    """CodeMitra's reply to a command: plain markdown in the Phosphor theme, no box (D-031)."""
    console.print()
    console.print(Markdown(markdown_text or ""))


def show_banner():
    """Nothing up front: the header box after startup is the welcome screen (D-031 mock).
    The title line is shown only when the model picker has to ask."""
    return None


_CODEMITRA_MD_TEMPLATE = """\
# Project Rules

<!-- CodeMitra will follow these rules in every response. -->

## General
- Always write clean, readable, well-structured code
- Use meaningful names for variables, functions, and files
- Keep functions small and focused on a single responsibility
- Add comments only where the intent is not obvious from the code
- Do not delete files without explicit permission

## Project Management
- Always check if a file or folder exists before creating it
- Ask for the project path if not provided
- Create a virtual environment before installing any packages
- Update requirements.txt / package.json when adding dependencies

## AI / ML Projects
- Use clear, modular pipeline design (data → model → eval → serve)
- Log experiments with enough detail to reproduce results
- Keep model configs separate from code (use config files or env vars)
- Document dataset sources and any preprocessing steps

## Web / API Projects
- Separate concerns: routes → services → data layer
- Validate all inputs at the boundary
- Never hardcode secrets — use .env files
- Write at least one test per endpoint

## Safety
- Show a diff or summary before applying bulk changes
- Run tests before marking any task as complete
- Confirm before running destructive commands
"""

_CODEMITRA_TOML_TEMPLATE = """\
model = ""                   # legacy fallback; prefer local_model
local_model = ""             # leave empty to pick at startup
codegen_model = "kimi-k2.5:cloud"  # used only when cloud codegen is enabled
temperature = 0.2
session_mode = "approve"     # read-only | plan | approve | auto
show_reasoning = false       # show the model's thinking text (ctrl+o shows it anyway)
thinking = "auto"            # auto | on | off: off answers faster but plans less (D-020)
memory_enabled = false
require_diff_approval = true
auto_compact_threshold = 0       # 0 = compact at 80% of num_ctx (E-046); a number caps it lower
num_ctx = 0                      # 0 = per model: 4B 128K, 9B 256K (measured, D-036, D-039); /context changes it
ollama_local_base_url = "http://localhost:11434"
ollama_cloud_base_url = "https://ollama.com"
allowed_roots = []           # extra folders CodeMitra may inspect/edit beyond the workspace
disabled_tools = []          # tool names CodeMitra may not use
disabled_commands = []       # shell executables to block (e.g. ["python", "git"])
instruction_files = ["AGENTS.md", "CLAUDE.md", ".codemitra/instructions.md", ".github/copilot-instructions.md"]
skill_dirs = ["skills", ".codemitra/skills"]
# MCP servers live in .codemitra/mcp.json (project) and ~/.codemitra/mcp.json (you); see /mcp
"""

_DEFAULT_CLOUD_CODEGEN_MODEL = "kimi-k2.5:cloud"


def _run_init() -> None:
    """Shared init logic — works from CLI and from inside the chat REPL."""
    cwd = pathlib.Path.cwd()
    created = []

    rules_path = cwd / "CODEMITRA.md"
    if rules_path.exists():
        console.print("[m.dim]CODEMITRA.md already exists — skipped.[/m.dim]")
    else:
        rules_path.write_text(_CODEMITRA_MD_TEMPLATE, encoding="utf-8")
        created.append("CODEMITRA.md")

    toml_path = cwd / "codemitra.toml"
    if toml_path.exists():
        console.print("[m.dim]codemitra.toml already exists — skipped.[/m.dim]")
    else:
        toml_path.write_text(_CODEMITRA_TOML_TEMPLATE, encoding="utf-8")
        created.append("codemitra.toml")

    if created:
        console.print(f"[m.ok]✓ Created:[/m.ok] {', '.join(created)}")
        console.print("[dim]Edit CODEMITRA.md to add your project rules.[/dim]")
    else:
        console.print("[dim]Nothing to create — already initialised.[/dim]")

    # Always scaffold the Obsidian memory vault (skips existing files)
    vault_files = memory.init_memory(str(cwd))
    if vault_files:
        console.print(f"\n[m.ok]✓ Memory vault:[/m.ok] .codemitra/")
        for f in vault_files:
            console.print(f"  [dim cyan]  {f}[/dim cyan]")
        console.print(
            "\n[dim]Tip: Open [bold].codemitra/[/bold] as an Obsidian vault for "
            "graph view, search, and history.[/dim]"
        )
    else:
        console.print("[dim]Memory vault already exists — skipped.[/dim]")


def _resolve_phase0_workspace(cwd: str | None = None) -> pathlib.Path:
    return config.detect_project_root(cwd)


def _print_phase0_status(cwd: str | None = None) -> None:
    workspace = _resolve_phase0_workspace(cwd)
    cfg = config.load(cwd=str(workspace))
    logger = app_logs.setup_logging(str(workspace))
    ollama_ok, ollama_message = probe_ollama(cfg.get("ollama_local_base_url"))
    active_model = cfg.get("local_model") or cfg.get("model") or "(not set)"
    paths = config.get_config_paths(str(workspace))

    logger.info("status command workspace=%s ollama_ok=%s", workspace, ollama_ok)

    table = Table(title="CodeMitra Status")
    table.add_column("Item", style="cyan", no_wrap=True)
    table.add_column("Value", style="white")
    table.add_row("Workspace", str(workspace))
    table.add_row("Project root", workspace.name)
    table.add_row("Config file", "present" if paths["project"].exists() else "missing")
    table.add_row("Rules file", "present" if paths["rules"].exists() else "missing")
    table.add_row("Active model", active_model)
    table.add_row("Ollama", ollama_message if ollama_ok else f"[m.err]{ollama_message}[/m.err]")
    table.add_row("Local endpoint", cfg.get("ollama_local_base_url", "http://localhost:11434"))
    console.print(table)


RATE_HINT_EVERY = 5           # D-079: the 'worked? + / -' hint at most once in this many turns
OFFLINE_KAGGLE = "no internet on this machine: Kaggle keeps running and is used again when you are back online"
SESSION_RATING_MIN_TURNS = 3  # D-079: the 1-5 question at exit only after a real session


def _phase5_workspace(cwd: str | None = None) -> tuple[dict, str]:
    cfg = config.load(cwd=cwd)
    workspace = cfg["workspace"]
    _apply_session_mode(cfg, _normalize_session_mode(cfg.get("session_mode")))
    return cfg, workspace














def _version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("codemitra")
    except PackageNotFoundError:
        return "dev"


@cli.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    show_version: bool = typer.Option(False, "--version", "-V", help="Show the version and exit."),
):
    """CodeMitra: a local coding assistant on Ollama. Run `codemitra` in a project folder to start the chat."""
    if not os.environ.get("CODEMITRA_NO_MIGRATE"):  # D-080: Mitra's folders move to CodeMitra's names, once
        from app import migrate
        for _note in migrate.run():
            console.print(Text(f"  ✻ CodeMitra (was Mitra): {_note}", style="m.faint"))
    if show_version:
        console.print(f"codemitra {_version()}")
        raise typer.Exit(0)
    if ctx.invoked_subcommand is not None:
        return
    try:
        _chat()
    except Exception as exc:  # E-066: no real terminal (piped input, an IDE output pane): one line, not a traceback
        if type(exc).__name__ != "NoConsoleScreenBufferError":
            raise
        console.print("✗ CodeMitra's chat needs a terminal window: Windows Terminal, PowerShell, cmd or Git Bash. "
                      "It cannot draw its input box when input is piped or in an output pane. "
                      "Commands like `codemitra kaggle status` work anywhere.")
        raise typer.Exit(1)






# ── Known friendly error patterns ────────────────────────────────────────────
_ERROR_HINTS: list[tuple[str, str]] = [
    ("connection refused",        "Ollama is not running. Start it with: ollama serve"),
    ("10054",                     "Lost the connection to Ollama (it restarted or stopped). Make sure it runs, then send your message again."),
    ("10061",                     "Ollama is not running. Start it, then send your message again."),
    ("forcibly closed",           "Lost the connection to Ollama (it restarted or stopped). Make sure it runs, then send your message again."),
    ("connection reset",          "Lost the connection to Ollama (it restarted or stopped). Make sure it runs, then send your message again."),
    ("ollama",                    "Cannot reach Ollama. Is it running? Try: ollama serve"),
    ("validation error",          "The model returned malformed tool arguments. Try rephrasing your request."),
    ("list_type",                 "Package list was not recognised. Try: install pygame numpy"),
    ("context length",            "The conversation is too long. Use /reset to start a fresh session."),
    ("requires more system memory", "The selected model is too large for the free RAM. Close other programs, or switch now with `/model use qwen3.5:4b` or `/context 128k`."),
    ("rate_limit",                "Request rate-limited. Wait a moment and try again."),
]


def _friendly_error(exc: Exception) -> str:
    """Return a human-readable error message for known exception patterns."""
    msg = str(exc).lower()
    for pattern, hint in _ERROR_HINTS:
        if pattern in msg:
            return hint
    return f"Unexpected error: {exc}"


def _log_error(workspace: str, exc: Exception) -> None:
    """Append full traceback to .codemitra/errors.log."""
    try:
        log_dir = pathlib.Path(workspace) / ".codemitra"
        log_dir.mkdir(exist_ok=True)
        log_path = log_dir / "errors.log"
        from datetime import datetime
        trace = traceback.format_exc()
        entry = f"\n{'='*60}\n{datetime.now().isoformat()}\n{trace}\n"
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(entry)
        memory.append_error(workspace, str(exc), trace)
    except Exception:
        pass  # never crash the crash handler


# ── Slash command completer ───────────────────────────────────────────────────
_SESSION_MODES = ("read-only", "plan", "approve", "auto")
_KEY_HELP = [
    ("shift+enter",  "New line (also alt+enter, ctrl+j)"),
    ("↑ ↓",          "Move between lines; earlier prompts at the first/last line"),
    ("ctrl+r",       "Search earlier prompts"),
    ("ctrl+← →",     "Jump a word (ctrl+backspace deletes one)"),
    ("/  @",         "Command menu · file search"),
    ("esc",          "Stop the model while it writes; esc esc clears the input"),
    ("shift+tab",    "Next mode: ask → auto-edit → plan"),
    ("ctrl+o",       "Show the last folded output or thinking"),
    ("ctrl+l",       "Clear the screen (the conversation is kept)"),
    ("ctrl+c",       "Clear the input; twice on an empty line to quit"),
]
# Shown by /help and in the `/` menu as you type (D-035).
_COMMAND_HELP = [
        ("/help",          "Show this help"),
        ("/init",          "Create CODEMITRA.md + codemitra.toml in this folder"),
        ("/status",        "Workspace, model, mode and session status"),
        ("/doctor",        "Machine and setup check: RAM, GPU, Ollama, permissions, MCP"),
        ("/free",          "Make RAM room for the model: tick programs, CodeMitra closes them"),
        ("/kaggle [start|stop|use|setup|check]", "Kaggle GPU: setup checklist and hours · start/stop · use now|when-needed|never"),
        ("/report",        "Rebuild the dashboard (sessions, tools, improvement, training data) and open it"),
        ("/role [name]",   "Show roles, or switch role: model, tools and thinking at once"),
        ("/model use <m>", "Switch the chat model now (no restart)"),
        ("/run [plan] [h]", "Build a plan unattended in the background (overnight), up to h hours (default 4)"),
        ("/night",         "The latest night run: running?, progress, report"),
        ("/plan <task>",   "Plan a change first (small checked steps; Go / Change / Save) · /do <task> skips planning"),
        ("/plan template", "Write a runnable plan template here · /plan check [file] checks a plan"),
        ("/good [note]",   "Mark the last turn good (your verdict teaches CodeMitra)"),
        ("/bad [why]",     "Mark the last turn bad, ideally with why"),
        ("/model",         "Show the active models (/model list: installed Ollama models)"),
        ("/context",       "Context use and when it compacts · /context 128k|256k|auto changes the size"),
        ("/think on|off",  "Show or hide the model's reasoning"),
        ("/mode [name]",   "Show or change the session mode"),
        ("! <command>",    "Run a shell command in the workspace (e.g. ! pytest -q)"),
        ("/test [cmd]",    "Run the tests (default: pytest)"),
        ("/fix <cmd>",     "Run a command, and edit + retry until it passes (bounded)"),
        ("/diff",          "Show the git diff or CodeMitra's last change set"),
        ("/undo [all]",    "Undo CodeMitra's last change (all: every change this session)"),
        ("/copy",          "Copy CodeMitra's last answer (e.g. a drafted mail) to the clipboard"),
        ("/commit [msg]",  "Commit staged changes (--generate drafts the message); never pushes"),
        ("/try",           "Start the app the way it starts, watch it for errors (\"run it\", \"open the app\")"),
        ("/push · /pull",  "Push your commits to GitHub / pull new ones (asks first; never forces; pull fast-forwards)"),
        ("/github [use <account>]", "Your GitHub account: who CodeMitra is signed in as (GitHub's MCP), switch it"),
        ("/review [staged]", "Review the current or staged diff for real problems"),
        ("/mcp",           "MCP servers: list, test, tools, add, remove, on/off, trust, import, call"),
        ("/skills",        "Skills: list, show <name>, add <folder or git URL>, remove, import claude"),
        ("/logs [name]",   "Inspect .codemitra logs"),
        ("/spec [F-nnn]",  "Feature specs in specs/: list them, or show one"),
        ("/resume",        "Saved session summary and recent activity"),
        ("/compact",       "Compress the conversation to free context"),
        ("/clear",         "Clear the conversation (saved files are kept)"),
        ("exit / quit",    "Exit CodeMitra"),
]
_LAST_SHELL_COMMAND: str | None = None





def _shorten_display(text: str, max_len: int = 28) -> str:
    value = re.sub(r"\s+", " ", (text or "").strip())
    if len(value) <= max_len:
        return value
    return value[: max_len - 1].rstrip() + "…"


def _build_context_reply(total_tokens: int, auto_compact_threshold: int, num_ctx: int) -> str:
    pct = min(100, int(total_tokens / max(auto_compact_threshold, 1) * 100))
    bar_filled = pct // 5
    bar = "█" * bar_filled + "░" * (20 - bar_filled)
    state = "Healthy" if pct < 80 else ("Getting heavy" if pct < 100 else "Ready to compact")
    return (
        "## Context window\n\n"
        f"- **Requested max context:** `{num_ctx:,}`\n"
        f"- **Auto-compact threshold:** `{auto_compact_threshold:,}`\n"
        f"- **Current session usage:** `{total_tokens:,}` tokens\n"
        f"- **Load:** `{pct}%`\n"
        f"- **State:** {state}\n"
        f"- **Usage bar:** `{bar}`\n\n"
        "Use `/compact` to compress the conversation while keeping the active session alive."
    )


def _build_permissions_reply(cfg: dict, session_mode: str) -> str:
    allowed_roots = cfg.get("allowed_roots") or []
    disabled_tools = cfg.get("disabled_tools") or []
    disabled_commands = cfg.get("disabled_commands") or []
    roots_text = ", ".join(f"`{path}`" for path in allowed_roots) if allowed_roots else "None"
    tools_text = ", ".join(f"`{name}`" for name in disabled_tools) if disabled_tools else "None"
    commands_text = ", ".join(f"`{name}`" for name in disabled_commands) if disabled_commands else "None"
    return (
        "## Permissions\n\n"
        f"- **Mode:** `{session_mode}`\n"
        f"- **Behavior:** {_mode_summary(session_mode)}\n"
        f"- **Workspace:** `{cfg['workspace']}`\n"
        f"- **Current shell cwd:** `{shell_agent.get_cwd()}`\n"
        f"- **Additional allowed roots:** {roots_text}\n"
        f"- **Disabled file tools:** {tools_text}\n"
        f"- **Disabled shell commands:** {commands_text}\n"
        "- **Shell trust:** approved commands can be trusted per directory and then auto-approved on repeat.\n\n"
        "Use `/mode` to change the session behavior. Edit `codemitra.toml` to change allowed roots or disabled tools and commands."
    )






def _build_project_instructions_prompt(instructions: list[dict[str, str]]) -> str:
    """Format loaded project instruction files for the system prompt."""
    sections: list[str] = []
    for item in instructions:
        path = item.get("path", "project instructions")
        content = (item.get("content") or "").strip()
        if not content:
            continue
        sections.append(f"### {path}\n{content}")
    if not sections:
        return ""
    return "## Project Instructions\n" + "\n\n".join(sections)


SKILLS_USAGE = ("Usage: `/skills` · `/skills show <name>` · `/skills add <folder or git URL> [name] [--project] "
                "[--replace]` · `/skills remove <name> [--project]` · `/skills import claude`")


def _skill_note(workspace: str, skills: list[skills_registry.Skill], request: str, phase: str) -> tuple[list[str], str]:
    """v0.9.0 F-2: the skills that fit this turn, by their triggers (no model call), and their text."""
    chosen = skills_registry.turn_skills(skills, request, phase)
    return [s.name for s in chosen], skills_registry.skill_note(workspace, chosen)


def _build_skills_prompt(skills: list[skills_registry.Skill]) -> str:
    return skills_registry.format_prompt(skills)


def _build_skills_reply(
    skills: list[skills_registry.Skill],
    raw: str = "/skills",
    *,
    workspace: str | None = None,
) -> str:
    target = raw.strip()[7:].strip() if raw.strip().lower().startswith("/skills") else raw.strip()
    if workspace is not None:
        managed = skills_registry.handle_command(workspace, target)  # add / remove / import (S3)
        if managed is not None:
            return managed
    if target.startswith("show "):
        query = target[5:].strip()
        if not query:
            return "Usage: `/skills show <name>`"
        skill = skills_registry.find(skills, query)
        if skill is None:
            return f"No matching skill found for `{query}`. Use `/skills` to list available skills."
        if workspace is None:
            return f"## {skill.name}\n\n- **Path:** `{skill.path}`\n- **Description:** {skill.description}"
        body = skills_registry.read_body(workspace, skill)
        if body is None:
            return f"Could not read `{skill.path}`."
        return f"## {skill.name}\n\n- **Path:** `{skill.path}`\n- **Description:** {skill.description}\n\n```md\n{body}\n```"

    if target:
        return SKILLS_USAGE

    if not skills:
        return (
            "No CodeMitra skills found yet.\n\n"
            "Add one with `/skills add <folder or git URL>` (yours, in every project; `--project` for this one), "
            "or `/skills import claude` to copy your Claude Code skills."
        )
    lines = ["## CodeMitra skills", ""]
    for skill in skills:
        where = " (yours)" if skill.source == "user" else ""
        lines.append(f"- **{skill.name}**{where} — `{skill.path}`")
        lines.append(f"  {skill.description}")
    lines.extend(["", "Use `/skills show <name>` to inspect a skill.", SKILLS_USAGE])
    return "\n".join(lines)


def _clear_terminal() -> None:
    """Clear the terminal before rendering startup UI."""
    try:
        console.clear()
    except Exception:
        try:
            os.system("cls" if os.name == "nt" else "clear")
        except Exception:
            pass


def _print_progress_message(message: str, detail: str | None = None, *, color: str = "cyan") -> None:

    console.print(ui.tool_line(message, detail=_shorten_display(detail, 110) if detail else ""))




_MODE_ALIASES = {"ask": "approve", "auto-edit": "auto", "autoedit": "auto", "auto_edit": "auto"}


def _normalize_session_mode(raw: str | None) -> str:
    mode = (raw or "approve").strip().lower()
    mode = _MODE_ALIASES.get(mode, mode)
    return mode if mode in _SESSION_MODES else "approve"


def _is_known_mode(raw: str) -> bool:
    mode = (raw or "").strip().lower()
    return mode in _SESSION_MODES or mode in _MODE_ALIASES








def _mode_summary(mode: str) -> str:
    summaries = {
        "read-only": "Read and inspect only. No shell execution except built-in navigation/listing helpers.",
        "plan": "Inspect and plan work. Code edits and shell execution stay blocked.",
        "approve": "Ask before shell commands and file changes. Best default for active coding.",
        "auto": "Allow in-workspace edits and shell commands without interactive approval.",
    }
    return summaries.get(mode, summaries["approve"])






























































def _ps_path(relative) -> str:
    """A workspace-relative path as CodeMitra prints it in PowerShell hints: `.\\src\\app.py` on every OS (E-005).

    CodeMitra's run hints are PowerShell commands; before this, Linux gave mixed `.\\src/app.py`."""
    rel = str(relative).replace("/", "\\").lstrip("\\")
    if rel.startswith(".\\"):
        return rel
    return ".\\" + rel






def _strip_sentence_dot(user_input: str) -> str:
    """E-051: a slash command typed like a sentence (`/run plan.md 4.`) loses its final period, so it is not read as
    part of the last argument. `..` and paths ending in `/` are left alone; chat messages are never changed."""
    text = user_input.rstrip()
    if text.startswith("/") and text.endswith(".") and not text.endswith(".."):
        return text[:-1].rstrip()
    return user_input


def _is_bang_command(user_input: str) -> bool:
    return user_input.strip().startswith("!")


def _extract_bang_command(user_input: str) -> str:
    return user_input.strip()[1:].strip()


def _read_readme_summary(workspace: str) -> str | None:
    for name in ("README.md", "readme.md"):
        path = pathlib.Path(workspace) / name
        if not path.exists():
            continue
        lines = [line.strip() for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
        heading_fallback: str | None = None
        for line in lines:
            if line.startswith("#"):
                if heading_fallback is None:
                    heading_fallback = line.lstrip("#").strip().rstrip(".")
                continue
            cleaned = line.lstrip("#> -*`").strip()
            if cleaned and not cleaned.lower().startswith(("usage", "install", "setup")):
                return cleaned.rstrip(".")
        if heading_fallback:
            return heading_fallback
    return None


def _detect_project_state(workspace: str, *, has_memory: bool = False, has_plan: bool = False) -> dict:
    root = pathlib.Path(workspace)
    targets = _find_run_targets(workspace)
    entrypoint = targets[0] if targets else None
    req = root / "requirements.txt"
    pyproject = root / "pyproject.toml"
    package_json = root / "package.json"
    state = {
        "workspace_name": root.name,
        "workspace_path": str(root),
        "entrypoint": entrypoint,
        "venv_exists": (root / ".venv").exists(),
        "requirements_exists": req.exists(),
        "pyproject_exists": pyproject.exists(),
        "package_json_exists": package_json.exists(),
        "is_git_repo": (root / ".git").exists(),
        "has_memory": has_memory,
        "has_plan": has_plan,
        "has_tests": any(
            (root / name).exists() for name in ("tests", "test", "pytest.ini")
        ) or bool(list(root.glob("test_*.py"))),
    }
    if state["requirements_exists"]:
        state["dependency_source"] = "requirements.txt"
    elif state["pyproject_exists"]:
        state["dependency_source"] = "pyproject.toml"
    elif state["package_json_exists"]:
        state["dependency_source"] = "package.json"
    else:
        state["dependency_source"] = None
    return state


def _find_run_targets(workspace: str) -> list[str]:
    root = pathlib.Path(workspace)
    candidates = [
        root / "main.py",
        root / "app.py",
        root / "snake.py",
    ]
    candidates.extend(
        path for path in sorted(root.glob("*/cli.py"))
        if path.parts[-2] not in {".venv", ".codemitra", "__pycache__"}
    )
    candidates.extend(
        path for path in sorted(root.glob("*/__main__.py"))
        if path.parts[-2] not in {".venv", ".codemitra", "__pycache__"}
    )
    candidates.extend(sorted(root.glob("src/*/cli.py")))
    candidates.extend(sorted(root.glob("src/*/__main__.py")))

    targets: list[str] = []
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            targets.append(_ps_path(candidate.relative_to(root)))
    return targets


def _workspace_snapshot(workspace: str) -> tuple[list[str], list[str]]:
    root = pathlib.Path(workspace)
    dirs: list[str] = []
    files: list[str] = []
    for entry in sorted(root.iterdir(), key=lambda e: (e.is_file(), e.name.lower())):
        if entry.name.startswith(".") and entry.name not in {".venv", ".codemitra"}:
            continue
        if entry.is_dir():
            dirs.append(entry.name)
        else:
            files.append(entry.name)
    return dirs[:6], files[:6]








def _build_startup_project_brief(workspace: str) -> str | None:
    state = _detect_project_state(workspace)
    dirs, files = _workspace_snapshot(workspace)
    purpose = _read_readme_summary(workspace)

    details: list[str] = []
    if purpose:
        details.append(f"- **Purpose:** {purpose}.")
    details.append(f"- **Workspace:** `{state['workspace_name']}`")
    if state["dependency_source"]:
        details.append(f"- **Dependencies:** `{state['dependency_source']}`")
    if state["entrypoint"]:
        details.append(f"- **Entrypoint:** `{state['entrypoint']}`")
    if state["has_tests"]:
        details.append("- **Tests:** present")
    if state["venv_exists"]:
        details.append("- **Environment:** `.venv` detected")
    elif state["dependency_source"]:
        details.append("- **Environment:** dependencies exist but `.venv` is not ready yet")
    if dirs:
        details.append("- **Top folders:** " + ", ".join(f"`{name}/`" for name in dirs[:4]))
    if files:
        details.append("- **Top files:** " + ", ".join(f"`{name}`" for name in files[:4]))
    if len(details) <= 2:
        return None
    return "## Auto-detected project brief\n\n" + "\n".join(details)


def _summarize_plan_progress(workspace: str) -> str:
    plan_text = memory.load_plan(workspace)
    if not plan_text:
        return "No active plan"
    done = plan_text.count("- [x]")
    pending = plan_text.count("- [ ]")
    total = done + pending
    if total == 0:
        return "Plan loaded"
    return f"{done}/{total} done"


def _format_session_usage(total_tokens: int, auto_compact_threshold: int) -> str:
    pct = min(100, int(total_tokens / max(auto_compact_threshold, 1) * 100))
    return f"{total_tokens:,} tokens ({pct}% of compact threshold)"


def _describe_last_change(workspace: str) -> str:
    change_set = memory.load_last_change_set(workspace)
    if not change_set:
        return "None"
    entries = change_set.get("entries") or []
    recorded_at = change_set.get("recorded_at", "recently")
    return f"{len(entries)} step{'s' if len(entries) != 1 else ''} recorded at {recorded_at}"


def _summarize_background_tasks() -> str:
    tasks = shell_agent.list_background_tasks()
    if not tasks:
        return "None"
    running = sum(1 for task in tasks if task.status == "running")
    finished = len(tasks) - running
    return f"{running} running · {finished} finished"


def _build_model_reply(model: str, codegen_model: str, *, cloud_codegen_enabled: bool) -> str:
    codegen_value = codegen_model if cloud_codegen_enabled else f"{model} (local fallback)"
    mode = "Cloud-assisted code generation" if cloud_codegen_enabled else "Local-only"
    return (
        "## Active models\n\n"
        f"- **Chat / routing:** `{model}`\n"
        f"- **Code generation:** `{codegen_value}`\n"
        f"- **Mode:** {mode}\n\n"
        "Use `/model list` to inspect installed local models or `/model remove <name>` to delete one."
    )


def _build_mode_reply(session_mode: str) -> str:
    return (
        "## Session mode\n\n"
        f"- **Current mode:** `{ui.mode_label(session_mode)}`\n"
        f"- **Behavior:** {_mode_summary(session_mode)}\n\n"
        "Modes: `ask` (approve each change), `auto-edit` (change files without asking), "
        "`plan` (read and plan only). Shift+tab cycles them."
    )


def _build_reasoning_reply(show_reasoning: bool) -> str:
    state = "shown" if show_reasoning else "hidden"
    return (
        "## Reasoning display\n\n"
        f"- **Current setting:** `{state}`\n"
        "- **Behavior:** raw `<think>` output stays hidden by default; short task and plan panels remain visible."
    )


def _build_status_reply(
    workspace: str,
    model: str,
    codegen_model: str,
    *,
    cloud_codegen_enabled: bool,
    session_mode: str,
    show_reasoning: bool,
    total_tokens: int,
    auto_compact_threshold: int,
    num_ctx: int,
) -> str:
    state = _detect_project_state(
        workspace,
        has_memory=bool(memory.load_context(workspace)),
        has_plan=bool(memory.load_plan(workspace)),
    )
    session_meta = session_agent.ensure_session(workspace)
    shell_cwd = shell_agent.get_cwd()
    approval_mode = _mode_summary(session_mode)
    cpu_pct = config.get_cpu_usage_pct()
    gpu_info = config.get_gpu_memory_info()
    ram_total = config.get_total_system_memory_gib()
    ram_free = config.get_available_system_memory_gib()
    resource_parts = []
    if cpu_pct is not None:
        resource_parts.append(f"CPU `{cpu_pct:.1f}%`")
    if ram_total is not None and ram_free is not None:
        resource_parts.append(f"RAM `{ram_free:.1f} / {ram_total:.1f} GB free`")
    if gpu_info is not None:
        resource_parts.append(f"GPU `{gpu_info.free_gib:.1f} / {gpu_info.total_gib:.1f} GB free`")
    mcp_summary = mcp_registry.summarize(mcp_registry.discover(workspace))
    return (
        "## Session status\n\n"
        f"- **Session:** `{session_meta.get('name', pathlib.Path(workspace).resolve().name)}`\n"
        f"- **Workspace:** `{state['workspace_path']}`\n"
        f"- **Shell cwd:** `{shell_cwd}`\n"
        f"- **Entrypoint:** `{state['entrypoint'] or 'Not detected yet'}`\n"
        f"- **Plan:** {_summarize_plan_progress(workspace)}\n"
        f"- **Memory:** {'Loaded' if state['has_memory'] else 'Not loaded yet'}\n"
        f"- **Mode:** `{ui.mode_label(session_mode)}`\n"
        f"- **Reasoning display:** {'shown' if show_reasoning else 'hidden'}\n"
        f"- **Model:** `{model}`\n"
        f"- **MCP:** {mcp_summary}\n"
        f"- **Context settings:** `{num_ctx:,}` max · compact at `{auto_compact_threshold:,}`\n"
        f"- **Session usage:** {_format_session_usage(total_tokens, auto_compact_threshold)}\n"
        f"- **Resources:** {' · '.join(resource_parts) if resource_parts else 'Unavailable'}\n"
        f"- **Behavior:** {approval_mode}\n"
        f"- **Background tasks:** {_summarize_background_tasks()}\n"
        f"- **Git:** {_build_git_summary(workspace)}\n"
        f"- **Commit readiness:** {_build_commit_readiness(workspace)}\n"
        f"- **Last undoable change:** {_describe_last_change(workspace)}"
    )


def _build_logs_reply(workspace: str, target: str = "summary") -> str:
    vault = pathlib.Path(workspace) / ".codemitra"
    if not vault.exists():
        return "No `.codemitra/` workspace logs exist yet. Run `agent init` or start a session first."

    target_name = (target or "summary").strip().lower()
    files = {
        "history": "activity.md",
        "session": "session_log.md",
        "trace": "execution_trace.jsonl",
        "decisions": "decisions.md",
        "errors": "errors.md",
        "tasks": "task_board.md",
        "plan": "plan.md",
    }
    if target_name in files:
        path = vault / files[target_name]
        if not path.exists():
            return f"No `{files[target_name]}` log exists yet."
        text = path.read_text(encoding="utf-8")
        preview = text[-2000:] if len(text) > 2000 else text
        return f"## {files[target_name]}\n\n```text\n{preview.strip()}\n```"

    lines = [
        "## Logs",
        "",
        f"- **Vault:** `{vault}`",
    ]
    for key, filename in files.items():
        path = vault / filename
        state = "present" if path.exists() else "missing"
        lines.append(f"- **{key}:** `{filename}` · {state}")
    lines.append("")
    lines.append("Use `codemitra logs <history|session|trace|decisions|errors|tasks|plan>` for one artifact.")
    return "\n".join(lines)


def _build_model_inventory_reply(
    active_model: str,
    codegen_model: str,
    *,
    cloud_codegen_enabled: bool,
    model_inventory: list | None = None,
) -> str:
    inventory = model_inventory if model_inventory is not None else config.get_local_model_inventory()
    gpu_info = config.get_gpu_memory_info()
    vram_gib = gpu_info.total_gib if gpu_info else None
    total_ram_gib = config.get_total_system_memory_gib()
    budget_gib = config.get_recommended_model_budget_gib()
    cpu_pct = config.get_cpu_usage_pct()
    ram_free_gib = config.get_available_system_memory_gib()
    lines = [
        "## Local models",
        "",
        f"- **Active chat model:** `{active_model}`",
        f"- **Active codegen model:** `{codegen_model if cloud_codegen_enabled else active_model}`",
    ]
    if vram_gib is not None:
        lines.append(f"- **GPU VRAM:** `{vram_gib:.1f} GB`")
    if gpu_info is not None:
        lines.append(
            f"- **Live GPU usage:** `{gpu_info.used_gib:.1f} GB used` · `{gpu_info.free_gib:.1f} GB free` ({gpu_info.usage_pct}% in use)"
        )
    if total_ram_gib is not None:
        lines.append(f"- **System RAM:** `{total_ram_gib:.1f} GB`")
    if ram_free_gib is not None:
        lines.append(f"- **RAM free now:** `{ram_free_gib:.1f} GB`")
    if cpu_pct is not None:
        lines.append(f"- **CPU usage now:** `{cpu_pct:.1f}%`")
    if budget_gib is not None:
        label = "GPU budget" if vram_gib is not None else "Recommended budget"
        lines.append(f"- **{label}:** `{budget_gib:.1f} GB`")
    lines.append("")

    _PLACEMENT_LABEL = {"gpu": "🟢 GPU", "split": "🟡 GPU+CPU", "cpu": "🔴 CPU"}

    normalized_inventory = []
    for item in inventory:
        if isinstance(item, str):
            normalized_inventory.append({"name": item, "size_text": "", "recommended": True, "placement": "gpu"})
            continue
        normalized_inventory.append(
            {
                "name": getattr(item, "name", ""),
                "size_text": getattr(item, "size_text", ""),
                "recommended": bool(getattr(item, "recommended", True)),
                "placement": getattr(item, "placement", "gpu"),
            }
        )

    recommended = [item for item in normalized_inventory if item["recommended"]]
    hidden = [item for item in normalized_inventory if not item["recommended"]]

    if not normalized_inventory:
        lines.append("No local Ollama models found.")
    else:
        if recommended:
            lines.append("### GPU-accelerated (recommended)")
            lines.append("")
            for item in recommended:
                suffix = " **(active)**" if item["name"] == active_model else ""
                size = f" — {item['size_text']}" if item["size_text"] else ""
                badge = f" {_PLACEMENT_LABEL.get(item['placement'], '')}"
                lines.append(f"- `{item['name']}`{suffix}{size}{badge}")
            lines.append("")
        if hidden:
            lines.append("### CPU-only (too large for GPU)")
            lines.append("")
            for item in hidden:
                suffix = " **(active)**" if item["name"] == active_model else ""
                size = f" — {item['size_text']}" if item["size_text"] else ""
                lines.append(f"- `{item['name']}`{suffix}{size} 🔴 CPU")
            lines.append("")

    lines.append("Use `/model remove <name>` to delete a local model and free space.")
    lines.append("Use `/resources` for live CPU/RAM/GPU usage, or `/make-space` to stop reclaimable local AI and GPU processes.")
    lines.append("Override GPU layer count with `gpu_layers` in `codemitra.toml` (`0` = CPU, `-1` = full GPU, `auto` = let Ollama decide).")
    return "\n".join(lines)


def _build_resources_reply() -> str:
    cpu_pct = config.get_cpu_usage_pct()
    ram_total = config.get_total_system_memory_gib()
    ram_free = config.get_available_system_memory_gib()
    gpu_info = config.get_gpu_memory_info()
    local_ai_processes = config.list_local_ai_processes()
    gpu_processes = config.list_user_gpu_processes()
    reclaimable = config.list_reclaimable_processes()

    lines = ["## System resources", ""]
    if cpu_pct is not None:
        lines.append(f"- **CPU usage:** `{cpu_pct:.1f}%`")
    if ram_total is not None:
        lines.append(f"- **System RAM:** `{ram_total:.1f} GB`")
    if ram_free is not None:
        lines.append(f"- **RAM free now:** `{ram_free:.1f} GB`")
    if gpu_info is not None:
        lines.append(
            f"- **GPU VRAM:** `{gpu_info.used_gib:.1f} / {gpu_info.total_gib:.1f} GB used` · `{gpu_info.free_gib:.1f} GB free` ({gpu_info.usage_pct}% in use)"
        )
    else:
        lines.append("- **GPU VRAM:** unavailable")
    lines.append("")
    if local_ai_processes:
        lines.append("### Detected Ollama / local AI processes")
        for proc in local_ai_processes:
            memory = f" · `{proc.memory_gib:.2f} GB RAM`" if proc.memory_gib is not None else ""
            lines.append(f"- `{proc.name}` pid `{proc.pid}`{memory}")
        lines.append("")
    else:
        lines.append("No Ollama/local AI processes detected beyond this CodeMitra session.")
        lines.append("")
    if gpu_processes:
        lines.append("### User-owned GPU processes from nvidia-smi")
        for proc in gpu_processes:
            memory = f" · `{proc.memory_gib:.2f} GB RAM`" if proc.memory_gib is not None else ""
            gpu = f" · `{proc.gpu_memory_gib:.2f} GB GPU`" if proc.gpu_memory_gib is not None else ""
            lines.append(f"- `{proc.name}` pid `{proc.pid}`{memory}{gpu}")
        lines.append("")
    else:
        lines.append("No user-owned GPU processes detected in `nvidia-smi` beyond this session.")
        lines.append("")
    if reclaimable:
        lines.append("Use `/make-space` to stop these reclaimable processes and free CPU/GPU memory.")
    else:
        lines.append("No reclaimable local AI or user-owned GPU processes detected right now.")
    return "\n".join(lines)


def _handle_model_command(
    raw_input: str,
    active_model: str,
    codegen_model: str,
    *,
    cloud_codegen_enabled: bool,
) -> str:
    parts = raw_input.strip().split(maxsplit=2)
    if len(parts) == 1:
        return _build_model_reply(active_model, codegen_model, cloud_codegen_enabled=cloud_codegen_enabled)

    action = parts[1].lower()
    if action in {"list", "ls"}:
        return _build_model_inventory_reply(
            active_model,
            codegen_model,
            cloud_codegen_enabled=cloud_codegen_enabled,
        )

    if action in {"remove", "rm", "delete"}:
        if len(parts) < 3 or not parts[2].strip():
            return "Usage: `/model remove <name>`."
        target = parts[2].strip()
        if target == active_model:
            return f"Cannot remove the active chat model `{active_model}` while this session is using it."
        success, detail = config.remove_local_model(target)
        if not success:
            return f"Could not remove `{target}`.\n\n{detail}"
        inventory = _build_model_inventory_reply(
            active_model,
            codegen_model,
            cloud_codegen_enabled=cloud_codegen_enabled,
        )
        return f"{detail}\n\n{inventory}"

    if action in {"use", "switch", "set"}:
        if len(parts) < 3 or not parts[2].strip():
            return "Usage: `/model use <name>`."
        target = parts[2].strip()
        names = {m.name for m in config.get_local_model_inventory()}
        if target not in names:
            return f"`{target}` is not one of CodeMitra's models. `/model list` shows them."
        config.save_last_model(target)
        return f"CodeMitra will start with `{target}` next time. Type `exit` and start CodeMitra again to switch now."

    return "Usage: `/model`, `/model list`, `/model use <name>`, or `/model remove <name>`."








def _is_git_repo(workspace: str) -> bool:
    try:
        result = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=workspace, capture_output=True,
                                text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):  # no git, or git hung: treat as not a repo
        return False
    return result.returncode == 0 and result.stdout.strip() == "true"


def _git_output(workspace: str, args: list[str]) -> str:
    try:
        result = subprocess.run(["git", *args], cwd=workspace, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if result.returncode != 0:
        return ""
    return (result.stdout or "").strip()


def _parse_git_status_counts(status_text: str) -> dict[str, int]:
    """Count staged, unstaged, and untracked entries from git status --short."""
    lines = [line for line in status_text.splitlines() if line.strip()]
    return {
        "staged": sum(1 for line in lines if not line.startswith("??") and line[0] != " "),
        "unstaged": sum(1 for line in lines if not line.startswith("??") and len(line) > 1 and line[1] != " "),
        "untracked": sum(1 for line in lines if line.startswith("??")),
        "total": len(lines),
    }


def _build_git_summary(workspace: str) -> str:
    """Return a compact branch-aware git summary for operator status surfaces."""
    if not _is_git_repo(workspace):
        return "Not a git repository"

    branch = _git_output(workspace, ["rev-parse", "--abbrev-ref", "HEAD"]) or "unknown"
    if branch == "HEAD":
        commit = _git_output(workspace, ["rev-parse", "--short", "HEAD"])
        branch = f"detached at {commit}" if commit else "detached HEAD"

    upstream = _git_output(workspace, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
    counts = _parse_git_status_counts(_git_output(workspace, ["status", "--short"]))
    if counts["total"] == 0:
        state = "clean"
    else:
        parts = []
        if counts["staged"]:
            parts.append(f"{counts['staged']} staged")
        if counts["unstaged"]:
            parts.append(f"{counts['unstaged']} unstaged")
        if counts["untracked"]:
            parts.append(f"{counts['untracked']} untracked")
        state = ", ".join(parts) if parts else f"{counts['total']} changed"

    upstream_text = f" · upstream `{upstream}`" if upstream else ""
    return f"`{branch}`{upstream_text} · {state}"


def _build_commit_readiness(workspace: str) -> str:
    """Return a deterministic commit-readiness summary from git status."""
    if not _is_git_repo(workspace):
        return "Not a git repository"

    counts = _parse_git_status_counts(_git_output(workspace, ["status", "--short"]))
    if counts["total"] == 0:
        return "Clean working tree; nothing to commit"
    if counts["staged"] == 0:
        pending = counts["unstaged"] + counts["untracked"]
        return f"Not ready: no staged changes ({pending} unstaged/untracked)"
    if counts["unstaged"] == 0 and counts["untracked"] == 0:
        return f"Ready: {counts['staged']} staged change{'s' if counts['staged'] != 1 else ''}"

    leftovers = []
    if counts["unstaged"]:
        leftovers.append(f"{counts['unstaged']} unstaged")
    if counts["untracked"]:
        leftovers.append(f"{counts['untracked']} untracked")
    return (
        f"Partially ready: {counts['staged']} staged, "
        f"{' and '.join(leftovers)} outside the commit"
    )


def _generate_commit_message(workspace: str, llm, *, staged: bool = True) -> str | None:
    """Generate a suggested commit message from the diff using the LLM."""
    if not _is_git_repo(workspace):
        return None
    # Plain git with a timeout (E-027): the git_diff tool's reply is "✓ git diff\n(no diff)"
    # when nothing changed, which the old check missed, so the model drafted from nothing.
    args = ["git", "diff", "--cached"] if staged else ["git", "diff"]
    try:
        result = subprocess.run(args, cwd=workspace, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=30)
    except subprocess.TimeoutExpired:
        return None
    diff_output = (result.stdout or "").strip() if result.returncode == 0 else ""
    if not diff_output:
        return None

    prompt = (
        "Generate a concise, conventional commit message for the following diff.\n"
        "Format: <type>(<scope>): <subject>\n\n"
        "Types: feat, fix, refactor, chore, docs, test, perf, build, ci\n"
        "Rules:\n"
        "  - Single line subject (max 72 chars)\n"
        "  - Imperative mood (add, fix, remove, not added, fixed, removed)\n"
        "  - No trailing period\n"
        "  - If multiple logical changes, suggest multiple commits\n"
        "Output ONLY the commit message, nothing else.\n\n"
        f"Diff:\n{diff_output}"
    )

    from langchain_core.messages import HumanMessage
    with console.status("[m.dim]Generating commit message...[/m.dim]", spinner_style="m.accent"):
        response = llm.invoke([HumanMessage(content=prompt)])
    msg = (response.content or "").strip()
    return msg if msg else None


def _cmd_github(workspace: str, line: str, ask) -> str:
    """D-099: `/github [use <account>]`, `/push`, `/pull`. Code only, no model call; push asks first."""
    from app.core import github as GH
    parts = line.split()
    head = parts[0].lower()
    if head == "/github":
        if len(parts) >= 3 and parts[1].lower() == "use":
            return GH.use(parts[2])
        name = GH.account()
        login, problem = GH.whoami(workspace)
        lines = [f"**GitHub:** signed in as **{login}** (checked with GitHub's MCP server)" if login else
                 f"**GitHub:** not connected: {problem}",
                 f"Account setting: `{name or 'gh active account'}` · logged in with gh: "
                 f"{', '.join(GH.accounts()) or 'none'}"]
        if login and name and login.lower() != name.lower():
            lines.append(f"⚠ the token signs in as {login}, not {name}")
        st = GH.state(workspace, fetch=False)
        if st.get("repo"):
            lines.append(f"This project: `{st['branch'] or 'detached'}` → {st['url'] or 'no remote'}")
        lines.append("Switch: `/github use <account>` · `/push` · `/pull` (or say \"push it to github\")")
        return "\n\n".join(lines)
    name = GH.account()
    tok = GH.token(name)
    if name and not tok:
        return f"No gh login for `{name}` on this machine: run `gh auth login` in a terminal, or `/github use <account>`."
    st = GH.state(workspace, tok)
    if head == "/pull":
        text, verdict = GH.pull_preview(st, name)
        if verdict != "go":
            return text
        _, out = GH.pull(workspace, st, tok)
        return f"{text}\n\n{out}"
    text, verdict = GH.push_preview(st, name)
    if verdict == "no_remote":
        repo = pathlib.Path(workspace).resolve().name
        if not ask(f"No remote yet. Create a private GitHub repository `{repo}`{GH._who(name)} and push to it?"):
            return "Not pushed. (A remote of your own: `! git remote add origin <url>`, then `/push`.)"
        url, problem = GH.create_repo(workspace, repo, True, approve=lambda *_: True)
        if problem:
            return f"Could not create the repository: {problem}"
        ok, out = GH.git(workspace, ["remote", "add", "origin", url], timeout=30)
        if not ok:
            return f"Created {url}, but adding it as `origin` failed: {out}"
        st = GH.state(workspace, tok)
        text, verdict = GH.push_preview(st, name)
    if verdict != "go":
        return text
    console.print(Markdown(text))
    if not ask("Push now?"):
        return "Not pushed."
    _, out = GH.push(workspace, st, tok)
    return out


def _cmd_commit(workspace: str, llm, message: str | None = None, *, staged: bool = True, generate: bool = False) -> str:
    """Handle `/commit`: commit the staged changes only, with an optional drafted message.

    Never stages and never pushes. E-027: it used the git_commit tool, which runs
    `git add -A` first, so unstaged and untracked files were committed too.
    """
    if not _is_git_repo(workspace):
        return "Not a git repository."

    # `--quiet` exits 1 when something is staged, 0 when nothing is.
    try:
        staged = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=workspace,
                                capture_output=True, timeout=30).returncode == 1
    except subprocess.TimeoutExpired:
        return "✗ git diff timed out after 30 s."
    if not staged:
        return ("Nothing is staged. `/commit` commits staged changes only: "
                "stage files with `! git add <files>` first.")

    if generate:
        suggested = _generate_commit_message(workspace, llm, staged=True)
        if not suggested:
            return "Could not draft a message. Use `/commit <message>`."
        console.print()
        console.print(ui.tool_line("Commit message"))
        console.print(ui.detail_block(suggested))
        choice = ui.menu.choose(console, "Use this message?",
                                [("yes", "Yes"), ("edit", "No, I'll type my own")], default="yes")
        if choice == "yes":
            message = suggested
        elif choice == "edit":
            message = console.input("[dim]Enter custom message: [/dim]").strip()
            if not message:
                return "Commit cancelled: empty message."
        else:
            return "Commit cancelled."

    if not message:
        return "Usage: `/commit <message>` or `/commit --generate` to auto-suggest."

    try:
        result = subprocess.run(["git", "commit", "-m", message], cwd=workspace, capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=120)
    except subprocess.TimeoutExpired:
        return "✗ git commit timed out after 120 s (a commit hook may be stuck)."
    output = (result.stdout or "").strip() or (result.stderr or "").strip()
    return f"✓ Committed: {message}\n{output}" if result.returncode == 0 else f"✗ {output}"


def _truncate_diff(text: str, max_lines: int = 160) -> str:
    lines = text.splitlines()
    if len(lines) <= max_lines:
        return text
    kept = "\n".join(lines[:max_lines])
    return f"{kept}\n... ({len(lines) - max_lines} more lines omitted)"


def _render_change_entry_diff(entry: dict, workspace: str) -> str:
    kind = entry.get("kind")
    if kind == "move_file":
        src = pathlib.Path(entry["src"])
        dest = pathlib.Path(entry["dest"])
        try:
            src_display = _ps_path(src.relative_to(workspace))
            dest_display = _ps_path(dest.relative_to(workspace))
        except ValueError:
            src_display = str(src)
            dest_display = str(dest)
        return f"- moved `{src_display}` -> `{dest_display}`"

    path = pathlib.Path(entry["path"])
    try:
        display = _ps_path(path.relative_to(workspace))
    except ValueError:
        display = str(path)

    before = (entry.get("before") or "").splitlines()
    after = (entry.get("after") or "").splitlines()
    if kind == "delete_file":
        after = []
    diff = "\n".join(
        difflib.unified_diff(
            before,
            after,
            fromfile=f"before\\{path.name}",
            tofile=f"after\\{path.name}",
            lineterm="",
        )
    )
    if not diff:
        return f"- changed `{display}`"
    return f"### `{display}`\n```diff\n{diff}\n```"


def _build_change_set_diff_reply(workspace: str) -> str | None:
    change_set = memory.load_last_change_set(workspace)
    if not change_set:
        return None

    entries = change_set.get("entries") or []
    if not entries:
        return None

    lines = ["## Last CodeMitra change set", ""]
    for entry in entries:
        lines.append(_render_change_entry_diff(entry, workspace))
        lines.append("")
    return "\n".join(lines).strip()


def _build_diff_reply(workspace: str) -> str:
    if _is_git_repo(workspace):
        diff_output = filesystem.git_diff.invoke({"cwd": workspace, "staged": False})
        if isinstance(diff_output, str) and diff_output.startswith("✓ git diff"):
            body = diff_output.split("\n", 1)[1] if "\n" in diff_output else "(no diff)"
            if body.strip() != "(no diff)":
                return f"## Working tree diff\n\n```diff\n{_truncate_diff(body)}\n```"

    change_set_reply = _build_change_set_diff_reply(workspace)
    if change_set_reply:
        return change_set_reply

    return "No diff is available yet."


def _build_change_set_review_input(workspace: str) -> str | None:
    change_set = memory.load_last_change_set(workspace)
    if not change_set:
        return None

    entries = change_set.get("entries") or []
    if not entries:
        return None

    lines = ["Last CodeMitra change set", ""]
    for entry in entries:
        kind = entry.get("kind")
        if kind == "move_file":
            src = pathlib.Path(entry["src"])
            dest = pathlib.Path(entry["dest"])
            try:
                src_display = _ps_path(src.relative_to(workspace))
                dest_display = _ps_path(dest.relative_to(workspace))
            except ValueError:
                src_display = str(src)
                dest_display = str(dest)
            lines.append(f"- moved {src_display} -> {dest_display}")
            continue

        path = pathlib.Path(entry["path"])
        try:
            display = _ps_path(path.relative_to(workspace))
        except ValueError:
            display = str(path)
        lines.append(f"File: {display}")
        lines.append(_render_change_entry_diff(entry, workspace))
        lines.append("")

    return "\n".join(lines).strip()


_REVIEW_INCOMPLETE_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bTODO\b", "Added TODO markers that may indicate unfinished work."),
    (r"\bFIXME\b", "Added FIXME markers that may indicate known unresolved issues."),
    (r"\bXXX\b", "Added XXX markers that often signal incomplete code."),
    (r"\bpass\b", "Added `pass` statements that may leave logic unimplemented."),
    (r"NotImplementedError", "Added `NotImplementedError`, which may leave runtime paths incomplete."),
)
_REVIEW_RISK_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bshell\s*=\s*True\b", "Introduced shell=True in subprocess usage, which increases command-injection risk."),
    (r"\beval\s*\(", "Introduced `eval(...)`, which is risky with untrusted input."),
    (r"\bexec\s*\(", "Introduced `exec(...)`, which is risky with untrusted input."),
    (r"\bverify\s*=\s*False\b", "Disabled TLS verification, which weakens transport security."),
    (r"\b(shutil\.rmtree|os\.remove|os\.unlink)\b", "Added destructive file-system operations."),
)


def _collect_review_risk_signals(review_input: str) -> list[str]:
    """Extract deterministic risk/incomplete signals from review material."""
    lines = review_input.splitlines()
    added_lines = [
        line[1:].strip()
        for line in lines
        if line.startswith("+") and not line.startswith("+++")
    ]
    corpus = "\n".join(added_lines if added_lines else lines)
    signals: list[str] = []
    for pattern, message in (*_REVIEW_INCOMPLETE_PATTERNS, *_REVIEW_RISK_PATTERNS):
        if re.search(pattern, corpus, flags=re.IGNORECASE | re.MULTILINE):
            signals.append(message)
    # Preserve insertion order while deduplicating.
    return list(dict.fromkeys(signals))


def _append_review_risk_summary(summary: str, signals: list[str]) -> str:
    if not signals:
        return summary
    section = "### Auto-detected risk signals\n" + "\n".join(f"- {signal}" for signal in signals)
    if "no material issues found" in summary.lower():
        return (
            f"{summary}\n\n{section}\n\n"
            "Please confirm these are intentional; otherwise tighten the patch before merging."
        )
    return f"{summary}\n\n{section}"


def _parse_review_target(raw: str) -> str:
    remainder = raw.strip()[7:].strip().lower()
    if remainder == "staged":
        return "staged"
    return "working"


def _build_git_review_input(workspace: str, *, staged: bool) -> tuple[str, str] | None:
    status_output = filesystem.git_status.invoke({"cwd": workspace})
    diff_output = filesystem.git_diff.invoke({"cwd": workspace, "staged": staged})
    if not (isinstance(diff_output, str) and diff_output.startswith("✓ git diff")):
        return None

    body = diff_output.split("\n", 1)[1] if "\n" in diff_output else ""
    if not body.strip() or body.strip() == "(no diff)":
        return None

    status_body = ""
    if isinstance(status_output, str) and status_output.startswith("✓ git status"):
        status_body = status_output.split("\n", 1)[1] if "\n" in status_output else ""

    label = "staged git diff" if staged else "current git diff"
    review_input = (
        f"Git status:\n{status_body or '(nothing to report)'}\n\n"
        f"Diff:\n{_truncate_diff(body, max_lines=220)}"
    )
    return (label, review_input)


def _get_review_material(workspace: str, target: str = "working") -> tuple[str, str] | None:
    if _is_git_repo(workspace):
        git_material = _build_git_review_input(workspace, staged=(target == "staged"))
        if git_material is not None:
            return git_material

    change_set_input = _build_change_set_review_input(workspace)
    if change_set_input:
        return ("last CodeMitra change set", change_set_input)

    return None


def _cmd_review(workspace: str, llm, target: str = "working") -> str:
    material = _get_review_material(workspace, target=target)
    if material is None:
        return "Nothing to review yet. Make a change first or use `/diff` to inspect the current state."

    source, review_input = material
    workflow = workflows.WorkflowRun(
        workspace,
        "ReviewWorkflow",
        f"Review {source}",
    )
    step_label = f"Review {source}"
    workflow.start_step(step_label)
    risk_signals = _collect_review_risk_signals(review_input)
    review_request = "Review the current changes and surface any material issues."
    if risk_signals:
        review_request = (
            f"{review_request}\n\n"
            "Pay extra attention to these potential risk signals:\n"
            + "\n".join(f"- {signal}" for signal in risk_signals)
        )
    response = reviewer_agent.run(
        llm,
        review_request,
        review_input,
        source=source,
    )
    response.summary = _append_review_risk_summary(response.summary, risk_signals)
    workflow.finish_step(step_label, detail=response.summary[:300])
    workflow.complete(response.summary[:300])
    console.print(reviewer_agent.render(response))
    return response.summary


def _cmd_logs(raw: str, workspace: str) -> str:
    target = raw.strip()[5:].strip() if raw.strip().startswith("/logs") else raw.strip()
    return _build_logs_reply(workspace, target or "summary")


def _build_mcp_reply(workspace: str, cfg: dict | None = None, args: str = "") -> str:
    return mcp_registry.handle_command(workspace, args)


def _cmd_test(command: str, workspace: str) -> str:
    target = command.strip() or "pytest"
    result = shell_agent.execute(command=target, cwd=workspace, console=console)
    console.print(shell_agent.render(result))
    return result.output


def _cmd_resume(workspace: str) -> str:
    reply = session_agent.build_resume_reply(workspace)
    console.print(session_agent.render_resume(reply))
    return reply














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
    console.print()
    console.print(ui.tool_line(title))
    detail = "\n".join(lines).strip()
    if detail:
        console.print(ui.detail_block(detail))
    return ui.menu.choose(console, question, options, default=fallback_default)


def _print_approval_result(message: str, *, approved: bool) -> None:
    from rich.text import Text as _T
    console.print(_T(f"    {message}", style="m.faint" if approved else "m.err"))


def _shell_command_name(command: str) -> str:
    try:
        parts = shell_agent._split_command(command)
    except ValueError:
        parts = command.strip().split()
    if not parts:
        return command.strip().lower()
    exe = pathlib.Path(parts[0]).name
    return re.sub(r"\.exe$", "", exe, flags=re.IGNORECASE).lower()
















def _rebuild_dashboard(quiet: bool = False):
    """Rebuild ~/.codemitra/dashboard.html from the central store. Never raises (an exit must not fail on it)."""
    from app.core import dashboard as D
    try:
        out, _ = D.build()
    except Exception as exc:
        if not quiet:
            console.print(Text(f"  ✗ dashboard not rebuilt: {exc}", style="m.err"))
        return None
    console.print(Text(f"  dashboard: {out}", style="m.faint"))
    return out


def _header_extras(cfg: dict, harness) -> tuple[str, str, str]:
    """Header rows: role models at a glance, what CodeMitra has learned and records, the dashboard link."""
    roles_line = learning = dash = ""
    try:
        from app.core import roles as R
        have = R.installed()
        picks = [(r, R.resolve(r, cfg, have)[0]) for r in ("planner", "builder")]
        roles_line = " · ".join(f"{r} {m}" for r, m in picks) + " · /role to switch"
    except Exception:
        pass
    try:
        from app.core import runinfo
        traces = "traces on" if cfg.get("save_traces", True) else "traces off"
        learning = (f"harness v{harness.version} · {len(harness.rules)} learned rule{'s' if len(harness.rules) != 1 else ''}"
                    f" · {traces} · CodeMitra {runinfo.code_version()}")
    except Exception:
        pass
    try:
        from app.core import server as dash_server
        dash = dash_server.URL if dash_server.running() else "codemitra dashboard (not running)"
    except Exception:
        pass
    return roles_line, learning, dash


def _learning_notices(harness) -> None:
    """D-075, at start: what CodeMitra learned since you last saw it (with the undo) and the coach reminder. Quiet
    when there is nothing to say. (D-098: no round runs in the background any more.)"""
    from app.core import coach as coach_mod
    from app.core import harness as H
    from app.core import store as st
    seen_file = H.home() / "harness" / "seen.json"
    try:
        seen = int(json.loads(seen_file.read_text(encoding="utf-8")).get("version", 0))
    except (OSError, ValueError):
        seen = None
    try:
        if seen is not None and harness.version > seen:
            console.print(Text(f"  ✻ learned since last time: {harness.note or 'harness v' + str(harness.version)}"
                               f" · `codemitra harness` shows it · `codemitra harness revert {seen}` undoes it",
                               style="m.tool"))
        seen_file.parent.mkdir(parents=True, exist_ok=True)
        seen_file.write_text(json.dumps({"version": harness.version}), encoding="utf-8")
        line = coach_mod.reminder(st.stored_files())
        if line:
            console.print(Text("  ✻ " + line, style="m.faint"))
    except Exception:  # noqa: BLE001 - notices must never block the start
        pass


def _follow_night() -> None:
    """Live view of the latest night run in the chat; ctrl+c stops watching only."""
    from app.core import night as night_mod
    try:
        st = night_mod.follow(lambda line: console.print(Text("  " + line, style="m.dim")))
    except KeyboardInterrupt:
        console.print(Text("\n  stopped watching; the night keeps going · `/night` to watch again", style="m.faint"))
        return
    if st and not st["running"]:
        console.print(Text("  ⏾ the night run finished", style="m.tool"))
        if st["report"]:
            console.print(Markdown(st["report"]))
        else:
            console.print(Text(f"  no report was written: see {st['console_log']}", style="m.err"))


def _cmd_free(model: str, num_ctx: int, base_url: str, *, fit_mod=None, tick=None, choose=None) -> None:
    """/free (I-21): what the model needs vs what is free, a tick list of programs (the ones covering the shortfall
    ticked), close the ticked ones politely, force only on a second yes, unload other Ollama models, check again."""
    from app import fit as _fit
    from app.ui import menu
    fit_mod = fit_mod or _fit
    tick = tick or menu.tick
    choose = choose or menu.choose
    before = fit_mod.check(model, num_ctx, base_url=base_url)
    style = {"ok": "m.ok", "tight": "m.info", "no": "m.err"}.get(before.verdict, "m.faint")
    console.print(Text(f"  {model} · {num_ctx // 1024}K · " + fit_mod.summary(before), style=style))
    if before.verdict == "remote":
        console.print(Text("    nothing to free here: `codemitra remote off` goes back to this machine", style="m.faint"))
        return
    programs, pre = fit_mod.free_choices(before, fit_mod.live_programs())
    unload = [m.split(" (")[0] for m in before.unload]
    options = [fit_mod.label(p) for p in programs] + [f"unload {m} from Ollama" for m in unload]
    pre = pre | {len(programs) + i for i in range(len(unload))}
    if not options:
        console.print(Text("    nothing big enough to close (CodeMitra's terminal, Ollama and Windows are never listed)",
                           style="m.faint"))
        return
    picked = tick(console, "Close which programs to make room? (CodeMitra's terminal, Ollama and Windows are never "
                           "listed)", options, pre)
    if not picked:
        if picked is not None:
            console.print(Text("    nothing ticked: nothing closed", style="m.faint"))
        return
    chosen = [programs[i] for i in picked if i < len(programs)]
    models = [unload[i - len(programs)] for i in picked if i >= len(programs)]
    if models:
        done = fit_mod.unload_models(models, base_url)
        console.print(Text(f"    unloaded from Ollama: {', '.join(done) or 'none (Ollama did not answer)'}",
                           style="m.tool"))
    if chosen:
        console.print(Text(f"    closing {', '.join(p.name for p in chosen)} (like clicking ✕, up to 10 s) …",
                           style="m.dim"))
        result = fit_mod.close_programs(chosen)
        still = [p for p in chosen if not result.get(p.name)]
        if still:
            names = ", ".join(p.name for p in still)
            answer = choose(console, f"{names} did not close (a save prompt or a hidden window?). Force it?",
                            [("no", "No, leave it open (finish its prompts yourself, then /free again)"),
                             ("yes", "Yes, force it now: unsaved work in it is lost")], default="no")
            if answer == "yes":
                result.update(fit_mod.close_programs(still, force=True, wait_s=5.0))
        closed = [n for n, ok in result.items() if ok]
        left = [n for n, ok in result.items() if not ok]
        console.print(Text("    " + (f"✓ closed {', '.join(closed)}" if closed else "nothing closed")
                           + (f" · still open: {', '.join(left)}" if left else ""),
                           style="m.ok" if closed else "m.info"))
    after = fit_mod.check(model, num_ctx, base_url=base_url)
    gained = (after.free_ram_gb or 0.0) - (before.free_ram_gb or 0.0)
    style = {"ok": "m.ok", "tight": "m.info", "no": "m.err"}.get(after.verdict, "m.faint")
    console.print(Text(f"  freed {max(gained, 0.0):.1f} GB · " + fit_mod.summary(after), style=style))


def _fit_context(cfg: dict, model: str, num_ctx: int, *, best=None) -> str:
    """I-41 / E-221: with no context chosen (codemitra.toml, /context) and the model on this machine, use the largest
    context that fits free memory comfortably, for this session. Returns the line to show ("" = unchanged)."""
    from app import config as _config
    from app import fit as fit_mod
    if cfg.get("remote") or cfg.get("num_ctx") or _config.load_context_choice(model):
        return ""
    try:
        got = (best or fit_mod.best_context)(model, num_ctx,
                                             base_url=cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434")
    except Exception:  # noqa: BLE001 - a failed check never stops the start; the model's maximum stays
        return ""
    if not got or got[0] >= num_ctx:
        return ""
    cfg.setdefault("_fit_ctx", {})[model] = got[0]
    how = "fits the free memory now" if got[1].verdict == "ok" else "still fits the free memory (tight)"
    return (f"context {got[0] // 1024}K (not {num_ctx // 1024}K): the largest that {how} "
            f"({got[1].free_ram_gb} GB free) · `/context <size>` picks your own")


def _print_memory_fit(model: str, num_ctx: int, base_url: str) -> None:
    """Startup line: can this machine run the model at this context, and what to close if not (D-040).
    Only warns; never blocks the start."""
    from app import fit as fit_mod
    try:
        fit = fit_mod.check(model, num_ctx, base_url=base_url)
    except Exception as exc:  # a failed check must not stop CodeMitra
        console.print(Text(f"  ? could not check memory: {exc}", style="m.faint"))
        return None
    style = {"ok": "m.ok", "tight": "m.info", "no": "m.err"}.get(fit.verdict, "m.faint")
    console.print(Text("  " + fit_mod.summary(fit), style=style))
    for line in fit_mod.advice(fit):
        console.print(Text("    " + line, style="m.dim"))
    return fit


def _startup_model(cfg: dict) -> str:
    """Model for this session without asking: codemitra.toml, else the last one used, else qwen3.5:4b (D-034).
    Falls back to the picker only when none of those is installed."""
    configured = cfg.get("local_model") or cfg.get("model")
    if configured:
        return configured
    names = [m.name for m in config.get_local_model_inventory()]
    last = config.load_last_model()
    if last and last in names:
        return last
    for preferred in config.DEFAULT_MODELS:
        if preferred in names:
            return preferred
    console.print()
    console.print(ui.header.title_line())
    console.print()
    return _pick_model(cfg)


def _pick_model(cfg: dict) -> str:
    """Return the model to use: from config if set, otherwise prompt the user."""
    configured = cfg.get("local_model") or cfg.get("model")
    if configured:
        console.print(f"[m.faint]  · model from config: {configured}[/m.faint]")
        return configured

    while True:
        inventory = config.get_local_model_inventory()
        if not inventory:
            console.print(
                "[m.err]No compatible local Ollama models found. CodeMitra needs a chat model with tool calling, "
                "e.g. 'ollama pull qwen3.5:4b'.[/m.err]"
            )
            raise SystemExit(1)
        incompatible = len(config.get_local_model_inventory(include_incompatible=True)) - len(inventory)
        if incompatible > 0:
            console.print(Text(
                f"  {incompatible} other installed models hidden: CodeMitra runs on qwen3.5 4B and 9B, 128K context. "
                "`codemitra models --all` lists them",
                style="m.faint",
            ))

        recommended_models = [model for model in inventory if model.recommended]
        hidden_models = [model for model in inventory if not model.recommended]
        visible_models = recommended_models or inventory
        gpu_info = config.get_gpu_memory_info()
        vram_gib = gpu_info.total_gib if gpu_info else None
        total_ram_gib = config.get_total_system_memory_gib()
        free_ram_gib = config.get_available_system_memory_gib()
        budget_gib = config.get_recommended_model_budget_gib()

        console.print(Text("  Pick a model", style="m.tool"))
        console.print(ui.header.hardware_line(
            vram_gib=vram_gib,
            vram_free_gib=gpu_info.free_gib if gpu_info else None,
            ram_free_gib=free_ram_gib,
            ram_total_gib=total_ram_gib,
        ))
        if gpu_info is not None and budget_gib is not None and gpu_info.free_gib + 0.5 < budget_gib:
            console.print(Text("  GPU memory is partly in use by another program; larger models may spill to CPU.",
                               style="m.err"))
        if not recommended_models:
            console.print(Text("  No model fits the GPU right now, so all installed models are listed.", style="m.err"))
        console.print()
        console.print(ui.header.model_table(visible_models))
        if hidden_models:
            console.print(Text("\n  Too large for the GPU (slow): " + ", ".join(m.name for m in hidden_models),
                               style="m.faint"))
        console.print(Text("\n  number or name · rm <n> deletes a model · refresh reloads", style="m.faint"))

        choice = console.input("\n[m.accent]›[/m.accent] ").strip()
        if not choice:
            console.print("[m.dim]Pick a model name or number.[/m.dim]")
            continue

        normalized = choice.lower()
        if normalized in {"refresh", "reload"}:
            continue

        if normalized.startswith(("rm ", "remove ", "delete ")):
            _, raw_target = choice.split(None, 1)
            target = raw_target.strip()
            if target.isdigit():
                idx = int(target) - 1
                if 0 <= idx < len(visible_models):
                    target = visible_models[idx].name
                else:
                    console.print("[m.dim]Invalid model number to remove.[/m.dim]")
                    continue
            elif target not in {model.name for model in inventory}:
                console.print("[m.dim]Unknown model name to remove.[/m.dim]")
                continue

            success, detail = config.remove_local_model(target)
            style = "green" if success else "red"
            console.print(f"[{style}]{detail}[/{style}]")
            continue

        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(visible_models):
                return visible_models[idx].name
        elif choice in {model.name for model in visible_models}:
            return choice
        elif choice in {model.name for model in hidden_models}:
            console.print("[m.err]  That model runs on CPU only (too large for GPU); expect slow replies.[/m.err]")
            return choice
        else:
            # Typing the exact name of a hidden model still works, with a warning.
            others = {m.name: m for m in config.get_local_model_inventory(include_incompatible=True)}
            if choice in others:
                problem = config.compatibility_problem(config.get_model_facts(choice), choice) or "untested with CodeMitra"
                console.print(f"[m.err]  {choice} is not a CodeMitra model ({problem}); it may fail at tool calls.[/m.err]")
                return choice
        console.print("[m.dim]Invalid choice, try again.[/m.dim]")


def _resolve_codegen_model(cfg: dict) -> str:
    """Return the cloud model to use for code generation when enabled."""
    return (cfg.get("codegen_model") or _DEFAULT_CLOUD_CODEGEN_MODEL).strip()




def _apply_session_mode(cfg: dict, session_mode: str) -> None:
    normalized = _normalize_session_mode(session_mode)
    read_only_tools = {"read_file", "list_directory", "git_status", "git_diff"}
    disabled_tools = {str(name) for name in (cfg.get("disabled_tools") or [])}
    disabled_commands = {str(name).lower() for name in (cfg.get("disabled_commands") or [])}
    allowed_roots = list(cfg.get("allowed_roots") or [])

    # Load policy if configured
    policy_path = cfg.get("policy_path")
    policy = policy_module.load_policy(policy_path) if policy_path else policy_module.load_policy()

    if normalized in {"read-only", "plan"}:
        allowed_tools = read_only_tools - disabled_tools
        confirm_tool = None
        require_diff = False
        shell_confirm = None
    elif normalized == "auto":
        allowed_tools = set(filesystem._DEFAULT_TOOLS) - disabled_tools
        confirm_tool = None
        require_diff = False
        shell_confirm = None
    else:
        allowed_tools = set(filesystem._DEFAULT_TOOLS) - disabled_tools
        confirm_tool = _confirm_tool
        require_diff = cfg.get("require_diff_approval", True)
        shell_confirm = _confirm_shell
    allowed_commands = {
        command for command in shell_agent._DEFAULT_COMMANDS
        if command.lower() not in disabled_commands
    }

    filesystem.configure(
        workspace=cfg["workspace"],
        allowed_roots=allowed_roots,
        allowed_tools=allowed_tools,
        allowed_commands=allowed_commands,
        confirm_fn=confirm_tool,
        require_diff_approval=require_diff,
        policy=policy,
    )
    shell_agent.configure(
        workspace=cfg["workspace"],
        allowed_roots=allowed_roots,
        session_mode=normalized,
        allowed_commands=allowed_commands,
        stream_to_console=True,
        confirm_fn=shell_confirm,
        policy=policy,
    )


def _chat():
    global _LAST_SHELL_COMMAND
    _clear_terminal()
    show_banner()

    cfg = config.load()
    from app import remote as _remote
    _alive_lines: list[str] = []
    _remote.check_alive(cfg, echo=_alive_lines.append)  # E-067
    _kaggle_died_turns = None
    _died = cfg.pop("_remote_died", "")
    if _died != "kaggle":  # E-107: a Kaggle that ended gets one line after the header instead (startup_line)
        for _line in _alive_lines:
            console.print(Text("  " + _line, style="m.info"))
    if _died == "kaggle":  # D-062 B3 at start-up: report on the last session's records
        from app.core import handoff as _handoff
        _rec = _handoff.latest_record(pathlib.Path(cfg["workspace"]))
        _kaggle_died_turns = _handoff.turns_from_record(_rec) if _rec else []
    model = _startup_model(cfg)
    config.save_last_model(model)
    from app.core import store as _store
    _store.note_project(cfg["workspace"])  # the dashboard reads every folder CodeMitra ran in (D-041)
    codegen_model = _resolve_codegen_model(cfg)
    temperature = cfg.get("temperature", 0.2)
    session_mode = _normalize_session_mode(cfg.get("session_mode"))
    show_reasoning = bool(cfg.get("show_reasoning", False))
    from app.core import roles as _roles
    num_ctx = _roles.context_for(model, cfg)  # max context for the first days (D-052); codemitra.toml / /context still win
    _fit_note = _fit_context(cfg, model, num_ctx)
    if _fit_note:
        num_ctx = _roles.context_for(model, cfg)
    gpu_layers_cfg = cfg.get("gpu_layers", "auto")

    # Determine GPU placement for the chosen model
    _vram = config.get_gpu_vram_gib()
    _model_info = next(
        (m for m in config.get_local_model_inventory() if m.name == model), None
    )
    _placement = _model_info.placement if _model_info else config.get_model_placement(None, _vram)
    if cfg.get("remote"):
        _placement = "remote"
    num_gpu = config.get_num_gpu_for_placement(_placement, gpu_layers_cfg)

    loaded: list[str] = []  # shown on one line in the header

    _apply_session_mode(cfg, session_mode)

    # Build system prompt, appending project rules + memory context
    from app.core import harness as harness_mod
    from app.core.chat import CHAT_PROMPT, ONE_PROMPT, PHASED_PROMPT

    # D-071: "one" = one conversational loop (the model decides to talk, look or change); "router" = D-068 paths
    architecture = str(cfg.get("architecture") or "").strip().lower()
    architecture = architecture if architecture in ("one", "phased", "router") else "phased"  # D-071 A/B winner
    one_codemitra = architecture in ("one", "phased")  # one loop: the model decides (phased: decide, then act)
    harness = harness_mod.load()
    system_prompt = harness_mod.apply_prompt(
        {"one": ONE_PROMPT, "phased": PHASED_PROMPT}.get(architecture, CHAT_PROMPT), harness)  # + learned rules
    if cfg.get("rules"):
        system_prompt += f"\n\n## Project Rules (from CODEMITRA.md)\n{cfg['rules']}"
        loaded.append("CODEMITRA.md")

    project_instructions = cfg.get("project_instructions") or []
    instructions_prompt = _build_project_instructions_prompt(project_instructions)
    if instructions_prompt:
        system_prompt += f"\n\n{instructions_prompt}"
        count = len(project_instructions)
        loaded.append(f"{count} instruction file{'s' if count != 1 else ''}")

    available_skills = skills_registry.discover(cfg["workspace"], cfg.get("skill_dirs"))
    # v0.9.0 F-2: built-in skills are loaded into a turn by their triggers, so the system prompt (Ollama's cached
    # prefix) lists only the project's and yours, and stays the same all session
    listed = [s for s in available_skills if s.source != "builtin"]
    skills_prompt = _build_skills_prompt(listed)
    if skills_prompt:
        system_prompt += f"\n\n{skills_prompt}"
        count = len(listed)
        loaded.append(f"{count} skill{'s' if count != 1 else ''}")

    # (workspace plugins were removed with the old engine, M1 stage 2)

    from app.core import project_memory as _pm  # I-41: where the work stands, the files, remembered facts
    try:
        _pm.seed_from_records(pathlib.Path(cfg["workspace"]))
        # E-196 one memory: your "## Notes" from the old context.md move into memory.md once; context.md (the list
        # of recent messages) is no longer put into the prompt
        _pm.adopt_context_notes(pathlib.Path(cfg["workspace"]),
                                memory.context_notes(memory.load_context(cfg["workspace"])))
    except Exception:  # noqa: BLE001 - an old record never stops the chat
        pass
    _memory_text = _pm.prompt_text(pathlib.Path(cfg["workspace"]))
    if _memory_text:
        system_prompt += "\n\n" + _memory_text
        loaded.append("memory.md")

    startup_project_brief = _build_startup_project_brief(cfg["workspace"])
    if startup_project_brief:
        system_prompt += f"\n\n{startup_project_brief}"
        loaded.append("project brief")

    from app.core import resume as resume_mod  # D-065 P1: where we stopped, from the records (before this session)
    resume_brief = resume_mod.brief(pathlib.Path(cfg["workspace"]))
    if resume_brief and not one_codemitra:  # one CodeMitra: "where did we stop" is answered from the records on request
        system_prompt += f"\n\n{resume_brief}\nFor 'where did we stop' questions answer from this; do not search."
        loaded.append("where we stopped")

    plan_text = memory.load_plan(cfg["workspace"])
    if plan_text and not one_codemitra:  # one CodeMitra reads the plan when the work needs it
        system_prompt += f"\n\n## Active Plan (from .codemitra/plan.md)\n{plan_text}"
        loaded.append("plan")

    from app.core import signals as signals_mod  # D-068 step 1: your notes, read every turn
    _me_created = signals_mod.ensure_me()
    notes_now = signals_mod.notes_text(pathlib.Path(cfg["workspace"]))
    if notes_now:
        system_prompt += f"\n\n{notes_now}"
        loaded.append("your notes")
    try:  # must-have 11: which Python, which programs, what to do when one is refused
        from app.agents import shell as _shell_limits
        system_prompt += "\n\n" + _shell_limits.limits_text(pathlib.Path(cfg["workspace"]))
    except Exception:
        pass

    from app.core import threads as threads_mod  # D-071: what was said, decided and left open, per discussion
    if one_codemitra:
        from app.core.chat import project_outline
        _outline = project_outline(pathlib.Path(cfg["workspace"]))  # so "the snake" means the code, not biology
        if _outline:
            system_prompt += "\n\n" + _outline
        _thread_index = threads_mod.index_text()
        if _thread_index:
            system_prompt += "\n\n" + _thread_index
            loaded.append("threads")

    def _fresh_notes() -> str:
        """Your notes again for this turn only when me.md or the project notes changed since the start (they are
        in the system prompt already; review 2026-11-11: ~2K characters were sent twice every turn)."""
        now = signals_mod.notes_text(pathlib.Path(cfg["workspace"]))
        return now if now != notes_now else ""


    cloud_api_key = ""  # CodeMitra is local-only (D-025)
    from app.core.roles import thinking_for as _thinking_for
    _chat_think = _thinking_for("chat", cfg)  # your codemitra.toml `thinking` wins over the role table
    local_llm = get_local_llm(model, temperature, base_url=cfg.get("ollama_local_base_url"),
                              num_ctx=num_ctx, num_gpu=num_gpu, reasoning=_chat_think)
    review_llm = codegen_llm = local_llm  # one model for everything (M1)

    # Compact before the model's context is full: at most 80% of num_ctx (D-033).
    auto_compact_threshold = config.compact_threshold(cfg, num_ctx)  # 80% of the context (E-046)
    from app.core.chat import ChatSession, Hooks, repair_history
    from app.core.cli import EventPrinter

    _turn_clock = {"start": time.monotonic()}

    def _working_footer(live_speed, writing):
        """Under the live answer while CodeMitra works: this machine and the speed (the status line is hidden then)."""
        from app.ui import sysmon as _sysmon
        return _sysmon.working_footer(time.monotonic() - _turn_clock["start"], _sysmon.current(),
                                      speed=live_speed or chat.last_speed, writing=writing)

    def _chat_stream(chunks, step=1):
        with ui.KeyWatcher() as keys:
            streamed = ui.stream_reply(console, chunks, show_reasoning=show_reasoning, stop=keys.stop,
                                       folded=ui_state.folded, label=f"Thinking · step {step}",
                                       thinking_line=False, footer=_working_footer)
        typed_buffer.append(keys.take_typed())
        return streamed

    def _chat_show(name, args, out, ok):
        if name in ("run_command", "run_plan"):
            return  # shown by their own hooks
        if name == "run_tests":
            first = out.splitlines()[0] if out else ""
            console.print(ui.tool_line("Tests", ok=ok, detail=first))
            ui_state.folded.remember("Test output", out)
            return
        if name in ("write_file", "edit_file"):
            first, _, warning = out.partition("\n")
            if chat.mode == "approve" and ok:  # the card was just shown: one result line, no repeat
                console.print(Text("  ⎿  " + first, style="m.dim"))
            else:
                console.print(ui.tool_line("Write" if name == "write_file" else "Edit",
                                           str(args.get("path", "")), ok=ok, detail="" if ok else first))
            if warning.strip():
                console.print(Text("  " + warning.strip(), style="m.err"))
            return
        if name == "make_dir":
            console.print(ui.tool_line("Folder", str(args.get("path", "")), ok=ok, detail="" if ok else out))
            return
        console.print(ui.step_line({"list_files": "list_directory", "search": "search_text",
                                    "web_search": "search_web"}.get(name, name), args, out, ok))

    def _chat_confirm_write(rel, old, new):
        """New files as a card, edits as numbered hunks; the full text is behind ctrl+o (user feedback)."""
        view, hidden = ui.files.change_view(rel, old, new)
        console.print()
        console.print(view)
        if hidden:
            ui_state.folded.remember(f"{rel} (proposed)", new if old is None else "\n".join(
                difflib.unified_diff((old or "").splitlines(), new.splitlines(), lineterm="")))
        verb = "Create this file" if old is None else "Apply this edit"
        choice = ui.menu.choose(console, f"{verb}?", [("yes", "Yes"), ("all", "Yes to all for this request"),
                                                     ("no", "No, and tell CodeMitra why")], default="yes")
        if choice in ("yes", "all"):
            return choice
        try:
            reason = console.input("[m.accent]  why? [/m.accent]").strip()
        except (EOFError, KeyboardInterrupt):
            reason = ""
        return f"no: {reason}"

    def _chat_working(label):
        return console.status(f"[m.dim]{label}…[/m.dim]", spinner="dots", spinner_style="m.accent")

    def _chat_confirm(title, detail, question):
        choice = _choose_approval_option(title, f"{detail}\n\n{question}",
                                         [("approve", "Yes"), ("deny", "No")], fallback_default="approve")
        return choice == "approve"

    def _chat_shell(command, approved: bool = False):
        from app.core.score import is_install
        if is_install(command) and not approved and session_mode == "auto":
            # E-154: auto mode runs commands without asking; installing packages changes your environment, so it
            # is always asked (ask mode already asks for every command)
            said = ui.menu.choose(console, f"CodeMitra wants to install packages: `{command[:160]}`. Allow it?",
                                  [("yes", "Yes, install"), ("no", "No")], default="no")
            if said != "yes":
                return "✗ Not run: the user declined the install. Tell them which library is needed.", False
        elif session_mode == "auto" and not approved and (why := shell_agent.auto_mode_risk(
                command, cfg["workspace"], [e.get("path", "") for e in (chat.ws.journal or [])])):
            # E-190: auto mode still asks before a command that reaches the network, rewrites git history, or runs
            # code the model has just written
            said = ui.menu.choose(console, f"CodeMitra wants to run `{command[:160]}` ({why}). Allow it?",
                                  [("yes", "Yes, run it"), ("no", "No")], default="no")
            if said != "yes":
                return (f"✗ Not run: the user declined `{command[:120]}`. Tell them what it would do, or do the work "
                        "another way."), False
        console.print(ui.shell_start(command))
        result = shell_agent.execute(command=command, cwd=None, console=console)
        console.print(ui.shell_done(result))
        ui_state.folded.remember(f"Output of {command}", result.output)
        return (result.to_llm_summary(spill_dir=chat.ws.spill_dir),  # D-102 P13: long output to a file
                result.ok or result.still_running)  # E-041: running != failed

    typed_buffer: list[str] = []
    if _me_created:
        console.print(Text(f"  ✎ created {_me_created}: add your name, mail signature, tone and stack; CodeMitra reads it "
                           "every turn", style="m.faint"))
    chat = ChatSession(
        workspace=cfg["workspace"],
        llm=local_llm,
        mode=session_mode,
        num_ctx=num_ctx,
        harness=harness,
        traces=bool(cfg.get("save_traces", True)),  # full model calls, the fine-tune data (D-041)
        hooks=Hooks(
            stream=_chat_stream,
            show=_chat_show,
            confirm=_chat_confirm,
            run_shell=_chat_shell,
            web_search=lambda q: web_agent.search_web.invoke({"query": q}),
            fetch_url=lambda u: web_agent.fetch_url.invoke({"url": u}),
            use_skill=lambda name: skills_registry.use_skill(cfg["workspace"], available_skills, name),
            skill_note=lambda request, phase: _skill_note(cfg["workspace"], available_skills, request, phase),
            on_plan_event=EventPrinter(console),
            confirm_write=_chat_confirm_write,
            working=_chat_working,
            planner=True,  # Stage 2.1: a propose_plan decide goes to the real planner and the step runner
        ),
    )

    hook_ctx = event_bus.HookContext(
        workspace=cfg["workspace"],
        session_mode=session_mode,
        metadata={"model": model},
    )
    event_bus.emit(event_bus.SessionStartEvent(
        workspace=cfg["workspace"],
        session_mode=session_mode,
        model=model,
        context=hook_ctx,
    ))

    # ── Header + prompt setup ─────────────────────────────────────────────────
    try:
        _mcp_names = [spec.name for spec in mcp_registry.discover(cfg["workspace"]) if spec.usable]
    except Exception:
        _mcp_names = []
    console.print()
    _roles_line, _learning_line, _dash_line = _header_extras(cfg, harness)
    console.print(ui.header.header(
        model=model,
        folder=_shorten_display(str(cfg["workspace"]), 60),
        context=num_ctx,
        placement=_placement,
        mcp_servers=_mcp_names,
        loaded=loaded,
        roles=_roles_line,
        learning=_learning_line,
        dashboard=_dash_line,
    ))
    if _fit_note:
        console.print(Text("  " + _fit_note, style="m.info"))
    _fit = _print_memory_fit(model, num_ctx, cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434")
    if cfg.get("remote") == "kaggle":  # Kaggle's own count of your GPU hours (D-061)
        try:
            from app import kaggle as _kaggle
            console.print(Text("    " + _kaggle.quota_line(_kaggle.quota(_kaggle.client()))
                               + " · /kaggle stop when done", style="m.dim"))
        except Exception:
            pass
    try:  # machine state for the dashboard (item 0)
        _gpu = config.get_gpu_memory_info()
        chat.note_session(model=model, num_ctx=num_ctx, mode=session_mode,
                          fit=getattr(_fit, "verdict", None), need_ram_gb=getattr(_fit, "need_ram_gb", None),
                          ram_free_gb=getattr(_fit, "free_ram_gb", None),
                          vram_free_gb=_gpu.free_gib if _gpu else None,
                          remote=cfg.get("remote") or "")  # e.g. "kaggle": not this machine's energy (D-060)
    except Exception:
        pass
    try:  # D-084: a newer release is one dim line, at most one GitHub call a day (2 s, silent offline)
        from app import update as _update
        _new = _update.notice()
        if _new:
            console.print(Text("    " + _new, style="m.info"))
    except Exception:
        pass
    console.print(ui.header.tips())
    current_task = "Ready"

    def _set_current_task(label: str) -> None:
        nonlocal current_task
        current_task = label or "Ready"

    ui_state = ui.UiState(mode=session_mode)
    _rate_hint = {"last": -RATE_HINT_EVERY}  # D-079: the turn the 'worked?' hint was last shown

    def _print_folded() -> None:
        console.print()
        console.print(ui.tool_line(ui_state.folded.title or "Folded output"))
        console.print(ui.detail_block(ui_state.folded.text, max_lines=400))

    from app.ui import sysmon

    def _machine_block() -> dict:
        """Right side of the status line: last answer's speed, CPU, RAM free, GPU (only what you can act on).
        RAM is orange below 2 GB, or below what the model still needs before its first load."""
        need = (getattr(_fit, "need_ram_gb", 0) or 0) if (_fit is not None and not chat.turn_no) else 0
        sample = sysmon.current()
        args = dict(speed=chat.last_speed, slow=chat.speed_is_slow, ram_warn_gb=max(2.0, need))
        return {"right": sysmon.segments(sample, **args), "right_compact": sysmon.segments(sample, compact=True, **args)}

    input_box = ui.InputBox(
        workspace=cfg["workspace"],
        commands=list(_COMMAND_HELP),
        state=ui_state,
        message=ui.prompt_message,
        toolbar=lambda: ui.framed_status(
            model=model if chat.role == "chat" else f"{chat.role} · {model}",
            mode=ui.mode_label(ui_state.mode),
            total_tokens=ctx_used,          # E-025: what is in the context now, not the sum of all calls
            context_limit=num_ctx,
            cwd=shell_agent.get_cwd(),
            background_tasks=shell_agent.count_background_tasks(only_running=True),
            notice=ui_state.current_notice(),
            **dict(zip(("backend", "backend_level"),
                       backend_mod.status_text(bsession.kind, model, num_ctx, health.s))),
            **_machine_block(),
        ),
        print_folded=_print_folded,
    )
    typed_ahead = ""
    session_changes: list[list[dict]] = []  # one journal per turn, for /undo all
    try_choice: dict[str, str] = {}  # E-218: how /try starts each project, once picked
    try_running = None  # E-219: the app /try left running; its later errors are read on your next message
    messages = [SystemMessage(content=system_prompt)]
    sess_in = sess_out = 0  # cumulative session token counts (work done)
    ctx_used = 0            # prompt tokens of the latest model call = how full the context is (E-025)

    from app.core import roles as roles_mod

    def _apply_role(role_name: str, *, model_override: str | None = None, ctx_override: int | None = None,
                    quiet: bool = False) -> None:
        """Swap model, context, tools and thinking for a role, live (D-049..D-052). The overrides are
        the laptop fallback model (D-062 B2); quiet = the caller prints its own one line."""
        nonlocal model, num_ctx, local_llm, review_llm, codegen_llm, auto_compact_threshold
        r = roles_mod.route(role_name, cfg)
        if model_override:
            r = {**r, "model": model_override, "num_ctx": ctx_override or r["num_ctx"]}
        think = roles_mod.thinking_for(role_name, cfg)
        swapped = r["model"] != model or r["num_ctx"] != num_ctx
        model, num_ctx = r["model"], r["num_ctx"]
        local_llm = get_local_llm(model, temperature, base_url=cfg.get("ollama_local_base_url"), num_ctx=num_ctx,
                                  num_gpu=num_gpu, reasoning=think)
        review_llm = codegen_llm = local_llm
        auto_compact_threshold = config.compact_threshold(cfg, num_ctx)
        chat.apply_route(r, llm=local_llm, num_ctx=num_ctx, thinking=think)
        if quiet:
            return
        console.print(Text("  ⇄ " + roles_mod.describe(r), style="m.tool"))
        if swapped:
            console.print(Text("    Ollama loads the model on the next message (one model at a time)", style="m.faint"))
            _print_memory_fit(model, num_ctx, cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434")

    # ── Where the model runs: laptop or Kaggle (D-062, docs/BACKENDS.md) ─────────────────────────────────────────
    from app import backend as backend_mod
    from app import kaggle as kaggle_mod
    from app import remote as remote_mod
    from app import fit as fit_mod

    def _kaggle_quota():
        return kaggle_mod.quota(kaggle_mod.client())

    health = backend_mod.Health(quota=_kaggle_quota)
    bsession = backend_mod.Session(kind=backend_mod.REMOTE if cfg.get("remote") else backend_mod.LAPTOP)
    chat.backend_kind = bsession.kind
    health.start()
    last_test_summary = ""

    def _guard_context(new_ctx: int) -> None:
        """B4: a long chat moving to a smaller context is compacted first, so the next call fits."""
        nonlocal messages, ctx_used
        if ctx_used and ctx_used > 0.8 * new_ctx:
            console.print(ui.tool_line("Compacting", detail=f"the chat ({ctx_used:,} tokens) is too long for "
                                                            f"{new_ctx // 1024}K: summarising older turns first"))
            messages = _compact(local_llm, messages, system_prompt, workspace=cfg["workspace"], reason="backend",
                                total_tokens=ctx_used, rec=chat.rec)
            ctx_used = 0

    def _to_laptop(reason: str, *, report: bool = False) -> None:
        """B2 + B3: this machine's model that fits the free memory (quietly smaller), optionally the report."""
        remote_mod.unapply(cfg)
        r = roles_mod.route(chat.role, cfg)
        pick, ctx, note = backend_mod.laptop_choice(
            r["model"], roles_mod.context_for(r["model"], cfg), roles_mod.installed(),
            lambda m, c: fit_mod.check(m, c, base_url=cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434",
                                       local=True).verdict,
            cfg.get("laptop_models"))
        _apply_role(chat.role, model_override=pick, ctx_override=ctx, quiet=True)
        bsession.kind, chat.backend_kind = backend_mod.LAPTOP, "laptop"
        console.print(Text(f"  💻 {reason} → laptop · {pick} {ctx // 1024}K" + (f" · {note}" if note else ""),
                           style="m.info"))
        _guard_context(ctx)
        if report:
            _kaggle_report(reason, note)

    def _to_remote(reason: str) -> None:
        remote_mod.apply(cfg)
        _apply_role(chat.role, quiet=True)
        bsession.kind, chat.backend_kind = backend_mod.REMOTE, "remote"
        console.print(Text(f"  ☁ {reason} → {cfg.get('remote') or 'remote'} · {model} {num_ctx // 1024}K",
                           style="m.tool"))

    _talk_cache: dict = {}

    def _laptop_talk():
        """D-074: the laptop model for the talk call while the work runs remote -> (llm, num_ctx), or None when this
        machine cannot hold it (it is kept loaded 30 min, so talking stays quick)."""
        local = cfg.get("_local") or {}
        base = local.get("ollama_local_base_url") or "http://127.0.0.1:11434"
        r = roles_mod.route(chat.role, cfg)
        key = (r["model"], base)
        if key not in _talk_cache:
            local_cfg = {**cfg, "num_ctx": local.get("num_ctx")}
            pick, ctx, note = backend_mod.laptop_choice(
                r["model"], roles_mod.context_for(r["model"], local_cfg), roles_mod.installed(),
                lambda m, c: fit_mod.check(m, c, base_url=base, local=True).verdict, cfg.get("laptop_models"))
            short = note.startswith("RAM is short even")  # nothing fits: talking stays on the remote too
            _talk_cache[key] = None if (not pick or short) else (
                get_local_llm(pick, temperature, base_url=base, num_ctx=ctx, num_gpu=num_gpu, reasoning=False,
                              keep_alive="30m"), ctx)
        return _talk_cache[key]

    def _kaggle_report(reason: str, note: str = "", turns=None, summarize: bool = True,
                       startup: bool = False) -> None:
        """B3: facts from CodeMitra's records + a short summary by the laptop model; written, shown, then CodeMitra waits."""
        from app.core import handoff
        st = kaggle_mod.load_state()
        session_min = int((time.time() - st["started"]) / 60) if st.get("started") else None
        night = None
        try:
            from app.core import night as _night
            night = handoff.night_for_report(_night.status(n=5), st.get("started"))
        except Exception:
            pass
        summary = None  # not tried (CodeMitra was closed, or nothing said): the report has no summary part (E-105)
        if summarize and len(messages) > 1:
            console.print(Text("  writing the report with the laptop model (the first load takes a moment; "
                               "ctrl+c skips the summary) …", style="m.faint"))
            try:
                summary = handoff.summarize(local_llm, messages)
            except KeyboardInterrupt:
                summary = ""
        ws_path = pathlib.Path(cfg["workspace"])
        all_turns = chat.turn_log if turns is None else turns
        if startup and st.get("started"):  # the session ended while CodeMitra was closed: its record's last write
            rec = handoff.latest_record(ws_path)
            end = handoff.last_turn_t(rec)  # the last turn's own time, not the file's (live 2026-11-14)
            if end is None:
                try:
                    end = rec.stat().st_mtime if rec else None
                except OSError:
                    end = None
            session_min = int((end - st["started"]) / 60) if end and end > st["started"] else None
        facts = dict(reason=reason, workspace=ws_path, turns=all_turns,
                     laptop=f"{model} at {num_ctx // 1024}K" + (f" ({note})" if note else ""),
                     summary=summary, last_tests=last_test_summary, night=night,
                     kaggle={"session_min": session_min, "left_h": health.s.hours_left})
        path = handoff.write(ws_path, handoff.build(**facts))  # the file keeps every turn
        if startup:  # E-107: one line; the last session is in the file and in "where did we stop"
            console.print(Text("  " + handoff.startup_line(all_turns, ws_path, session_min, path), style="m.info"))
            return
        console.print(Markdown(handoff.build(**facts, max_turns=handoff.SHOWN_TURNS)))
        console.print(Text(f"  report saved: {path}", style="m.faint"))

    def _kaggle_ended(reason: str) -> None:
        """Kaggle is gone: its address is useless now (a new one every session): laptop, report, stop (B3)."""
        if (remote_mod.active() or {}).get("name") == "kaggle":
            remote_mod.clear()
        st = kaggle_mod.load_state()
        if st:
            kaggle_mod.save_state({**st, "ended": time.time()})
        _to_laptop(reason, report=True)

    def _start_kaggle_background() -> None:
        """B5 a: start Kaggle while you keep working here; the next turn after it is ready moves write work there."""
        import threading as _threading
        health.starting("uploading the notebook")

        def run():
            try:
                kaggle_mod.start(model, 262_144,
                                 echo=lambda s: health.starting(str(s).strip(" ·✓⏳☁").strip()[:60]))
                health.check()
            except Exception as exc:  # noqa: BLE001 - reported before the next turn
                health.s.state, health.s.stage = "none", ""
                hint = " · `/kaggle check` walks you through it" if isinstance(exc, kaggle_mod.NoInternet) else ""
                bsession.notes.append(f"Kaggle did not start: {exc}{hint}")

        _threading.Thread(target=run, daemon=True, name="codemitra-kaggle-start").start()
        console.print(Text("  ☁ starting Kaggle in the background (4-8 min): keep working; the status line shows "
                           "its progress and write work moves there when it is ready", style="m.tool"))

    def _has_kaggle_key() -> bool:
        return kaggle_mod.has_key()

    def _say_line(text: str, style: str = "m.tool") -> None:
        console.print(Text("  " + text, style=style))

    def _ask_use(user: str = "", left_h=None) -> str | None:
        """Case 2 (D-064): Kaggle works here; does the user want it, and when? Saved; None = later."""
        who = f" for {user}" if user else ""
        hours = f" · {left_h:.1f} h left this week" if left_h is not None else ""
        answer = ui.menu.choose(console, f"Kaggle is set up{who}{hours}. Use its GPU with CodeMitra (3-4x faster, 256K)?",
                                [("when-needed", "Yes, when I need it (starts on your first write work; no hours "
                                                 "used before)"),
                                 ("now", "Yes, start it now, and at every CodeMitra start"),
                                 ("later", "Ask me later"),
                                 ("never", "No, this machine only")], default="when-needed")
        if answer in backend_mod.USE_VALUES:
            backend_mod.save_prefs(kaggle_use=answer, onboarded=True)
            if answer != "never":
                _say_line(f"☁ Kaggle {backend_mod.USE_TEXT[answer]} · `/kaggle use now|when-needed|never` "
                          "changes it", "m.faint")
            return answer
        backend_mod.save_prefs(later_day=time.strftime("%Y-%m-%d"), onboarded=True)
        return None

    def _guide_setup() -> bool:
        """Case 1: no key yet: open Kaggle's settings page, take the pasted token, check it."""
        import webbrowser
        try:
            webbrowser.open("https://www.kaggle.com/settings")
        except Exception:
            pass
        console.print(Text("  On kaggle.com → Settings (opened in your browser; sign up free if needed):\n"
                           "    1. Phone verification: verify (Kaggle needs it for GPUs)\n"
                           "    2. API → Generate New Token, then copy it", style="m.text"))
        try:
            token = console.input("[m.accent]  paste the token here (enter = later) ›[/m.accent] ", password=True).strip()
        except (EOFError, KeyboardInterrupt):
            token = ""
        if token and kaggle_mod.setup(token, echo=lambda s: _say_line(str(s)), next_hint=False):
            return True
        _say_line("later: `/kaggle setup <token>`", "m.faint")
        return False

    def _kaggle_at_start() -> None:
        """D-064: at every start, one check (key, still works, phone verified, hours left) and one of five cases."""
        use = backend_mod.kaggle_use()
        if bsession.kind == backend_mod.REMOTE or use == "never":   # case 5 (running) or the user said no
            return
        interactive = sys.stdin.isatty()
        if not _has_kaggle_key():                                    # case 1: no key
            if use is None and interactive and not backend_mod.asked_later_today():
                answer = ui.menu.choose(console, "Use a free Kaggle GPU with CodeMitra? About 30 h a week, 3-4x faster, "
                                                 "256K context (2 minutes to connect)",
                                        [("yes", "Yes, guide me"), ("later", "Later"),
                                         ("never", "No, this machine only")], default="yes")
                if answer == "never":
                    backend_mod.save_prefs(kaggle_use="never", onboarded=True)
                elif answer == "yes" and _guide_setup():
                    _kaggle_at_start()  # now case 2: ask when to use it
                else:
                    backend_mod.save_prefs(later_day=time.strftime("%Y-%m-%d"), onboarded=True)
            elif use in ("now", "when-needed"):
                _say_line("☁ Kaggle: no key on this machine any more · `/kaggle setup <token>`", "m.info")
            return
        console.print(Text("  checking Kaggle …", style="m.faint"))
        r = kaggle_mod.readiness()
        if r["problem"]:                                             # case 4: something to fix, with the fix
            if use is not None or not backend_mod.asked_later_today():
                _say_line("☁ " + r["problem"], "m.info")
            return
        if use is None:                                              # case 2: works, never asked
            if not interactive or backend_mod.asked_later_today():
                return
            use = _ask_use(r["user"], r["left_h"])
            if use is None or use == "never":
                return
        if use == "now":                                             # case 3: said yes
            _start_kaggle_background()
        else:
            _say_line(f"☁ Kaggle ready · {r['left_h']:.1f} h left · starts when you ask for work "
                      "(`/kaggle start` now)", "m.faint")

    def _maybe_offer_kaggle() -> None:
        """Write work and Kaggle is not running: 'when-needed' starts it in the background without asking; not
        decided yet: ask once per session; 'never': nothing."""
        if bsession.asked_start or bsession.no_kaggle_this_session or health.s.state == "starting":
            return
        use = backend_mod.kaggle_use()
        if use == "never" or not _has_kaggle_key():
            return
        bsession.asked_start = True
        if use in ("now", "when-needed"):
            _start_kaggle_background()
            return
        answer = ui.menu.choose(console, "Write work runs 3-4x faster on your Kaggle GPU. Start it?",
                                [("bg", "Yes, in the background (4-8 min; keep working here, I switch when ready)"),
                                 ("no", "No, this machine for this session")], default="bg")
        if answer == "bg":
            _start_kaggle_background()
        else:
            bsession.no_kaggle_this_session = True

    from app.core import intent as intent_mod
    from app.core import planner as planner_mod

    chat.thinking = _chat_think if isinstance(_chat_think, bool) else None
    last_kind = ""      # the last request's kind: "make it shorter" after a mail is writing (D-068)
    last_answer = ""    # for /copy
    _think_cache: dict = {}

    def _reply_llm():
        """The current model with thinking off, for the one-call reply path (D-068 step 1). Same model and context,
        so Ollama does not reload it."""
        from app.llm import model_supports_thinking
        if model not in _think_cache:
            try:
                _think_cache[model] = model_supports_thinking(model)
            except Exception:  # noqa: BLE001 - unknown: send no think flag
                _think_cache[model] = None
        return get_local_llm(model, temperature, base_url=cfg.get("ollama_local_base_url"), num_ctx=num_ctx,
                             num_gpu=num_gpu, reasoning=False if _think_cache[model] else None)

    chat.keep_memory, chat.memory_llm = True, _reply_llm  # I-41: .codemitra/memory.md after every work turn

    if one_codemitra:  # sessions closed without `exit` were not remembered yet: catch up in the background (D-071)
        _runs_dir = pathlib.Path(cfg["workspace"]) / ".codemitra" / "runs"
        _behind = [f for f in sorted(_runs_dir.glob("chat-*.jsonl"))[-3:] if threads_mod.pending_turns(f)]
        if _behind:
            import threading as _threading

            def _catch_up(files=_behind, llm=_reply_llm(), project=pathlib.Path(cfg["workspace"]).name):
                for f in files:
                    try:
                        threads_mod.summarize(llm, f, project)
                    except Exception:  # noqa: BLE001 - memory never breaks the chat; tried again next start
                        pass

            _threading.Thread(target=_catch_up, name="codemitra-threads", daemon=True).start()

    project_words = intent_mod.project_words(pathlib.Path(cfg["workspace"]))

    def _plan_first(task: str) -> dict:
        """P4 + Stage 2.2: a feature spec (criteria with checks, needs, tasks) from a small context pack; you approve
        it: Go / Change / Save / Cancel (auto mode: Go). Missing libraries are offered for install first. Returns
        what happened for the records (D-068): outcome, your choice, rounds, steps passed, the feature id."""
        from app.core import specs as specs_mod
        console.print(Text("  ✎ a bigger change: a spec first (what done means, each part checked), then small "
                           "steps · `/do <task>` skips it", style="m.tool"))
        pack = planner_mod.context_pack(pathlib.Path(cfg["workspace"]), task)
        text, feedback, choice = "", "", None
        rounds = 0
        for _round in range(6):
            rounds = _round + 1
            console.print(Text("  writing the spec …", style="m.faint"))
            try:
                text, problem = planner_mod.make_spec(local_llm, task, pack, feedback=feedback,
                                                      previous=text if feedback else "",
                                                      root=pathlib.Path(cfg["workspace"]))
            except KeyboardInterrupt:
                console.print(Text("  planning stopped", style="m.info"))
                return {"outcome": "interrupted", "choice": "stopped", "rounds": rounds}
            except Exception as exc:  # noqa: BLE001 - shown, the chat goes on
                console.print(Text(f"  ✗ the planner failed: {exc}", style="m.err"))
                return {"outcome": "error", "choice": "", "rounds": rounds, "reason": str(exc)[:300]}
            console.print(Markdown(text))
            if problem:
                console.print(Text(f"  ⚠ the spec still has a problem: {problem}", style="m.info"))
            if session_mode == "auto" and not problem:
                choice = "go"
                console.print(Text("  auto mode: building it now", style="m.faint"))
                break
            choice = ui.menu.choose(console, "Approve this spec?",
                                    [("go", "Go: approve and build it step by step"), ("change", "Change it (say how)"),
                                     ("save", "Approve and save it for /run (unattended)"), ("cancel", "Cancel")],
                                    default="change" if problem else "go")
            if choice != "change":
                break
            try:
                feedback = console.input("[m.accent]  what should change ›[/m.accent] ").strip()
            except (EOFError, KeyboardInterrupt):
                feedback = ""
            if not feedback:
                choice = None
                break
        if choice not in ("go", "save"):
            console.print(Text("  spec not used", style="m.faint"))
            return {"outcome": "plan_cancelled", "choice": choice or "cancel", "rounds": rounds}
        path, fid = specs_mod.save(pathlib.Path(cfg["workspace"]), text)
        text = path.read_text(encoding="utf-8")
        spec = specs_mod.parse(text, fid)
        console.print(Text(f"  ✓ approved: {path.relative_to(pathlib.Path(cfg['workspace'])).as_posix()}",
                           style="m.tool"))
        still = _offer_installs(spec=spec)  # E-152: a library the spec needs is installed (your OK) before any step
        if still and choice == "go":
            # E-155 (live 2026-11-20): built without fpdf2, the 9B wrote AC-1's test as "raises ImportError when fpdf
            # is not installed", which fails first and then passes: a criterion met by the missing library itself
            rel = path.relative_to(pathlib.Path(cfg["workspace"])).as_posix()
            console.print(Text(f"  not building yet: install {', '.join(still)} first, then `/run {rel}` (the spec is "
                               "saved)", style="m.info"))
            specs_mod.set_status(path, f"waiting: install {', '.join(still)}")
            return {"outcome": "needs_env", "choice": "go", "rounds": rounds, "feature": fid, "needs": still}
        if choice == "save":
            rel = path.relative_to(pathlib.Path(cfg["workspace"])).as_posix()
            console.print(Text(f"  saved · `/run {rel} 4` builds it unattended", style="m.tool"))
            return {"outcome": "plan_saved", "choice": "save", "rounds": rounds, "feature": fid}
        done = _run_planned(task, text, path, spec=spec)
        return {"outcome": "paused" if done.get("paused") else "tests_passed" if done["ok"] else "tests_failed",
                "choice": "go", "rounds": rounds,
                "steps_passed": done["passed"], "steps_total": done["total"], "feature": fid}

    def _offer_installs(spec=None, names=None, why: str = "The spec needs") -> list[str]:
        """Stage 2.2 / 2.4 (E-152): libraries the project's Python lacks (the spec's `## Needs`, or `names` from a
        task that stopped on one); each is installed only on your OK (pip into the project's own Python).
        Returns what is still missing."""
        from app.core import specs as specs_mod
        from app.core import tools as tools_mod
        missing = list(names) if names is not None else \
            specs_mod.missing_packages(spec, lambda name: tools_mod.package_info(chat.ws, name))
        still = []
        for name in missing:
            py = tools_mod.project_python(chat.ws.root)
            answer = ui.menu.choose(console, f"{why} `{name}`, which is not installed. Install it?",
                                    [("yes", f"Yes: {pathlib.Path(py).name} -m pip install {name}"),
                                     ("no", "No: I will install it (the steps that need it will fail)")],
                                    default="yes")
            if answer != "yes":
                still.append(name)
                continue
            out, ok = _chat_shell(f'"{py}" -m pip install {name}', approved=True)  # you just said yes
            if not ok:
                still.append(name)
        if still:
            console.print(Text(f"  ⚠ still missing: {', '.join(still)}", style="m.info"))
        return still

    def _run_planned(task: str, text: str, path, spec=None) -> dict:
        """P5: one step at a time with a fresh small context and its check; failed steps re-planned once; the
        resume note written; the chat remembers what was done. Stage 2.2: each task's check must fail before the
        task (fail-first), the records carry the feature, and "you check" criteria are asked at the end."""
        from app.core import loop as loop_mod
        from app.core import specs as specs_mod
        _, tasks = loop_mod.parse_plan(text)
        titles = {t.id: t.title for t in tasks}
        # E-208: in a folder of projects the spec lives in one project folder: the chat works on it from now on,
        # and the full tests after the steps are that project's, never every project's together
        folder = planner_mod.spec_folder(text) if chat._projects() else ""
        full_tests = f"python -m pytest -q {folder}" if folder else "python -m pytest -q"
        if folder and folder != chat.focus:
            chat.focus = folder
            chat.rec.write("focus", turn=chat.turn_no, folder=folder, by="spec")
        console.print(Text(f"  ▶ building {len(tasks)} steps, one at a time (each with a fresh, small context) · "
                           "ctrl+c stops", style="m.tool"))
        record_dir = pathlib.Path(cfg["workspace"]) / ".codemitra" / "runs" / f"plan-{time.strftime('%Y%m%d-%H%M%S')}"
        saved_hook, chat.ws.before_write = chat.ws.before_write, None
        # Stage 2.1: each step's record carries the chat session, the plan and its task ID (filled in run_plan)
        _plan_ctx = {"session_id": chat.session_id, "plan": pathlib.Path(path).name}
        if spec is not None:  # Stage 2.2: the feature and its spec file on every row of every step
            _plan_ctx.update(spec=pathlib.Path(path).name, feature=spec.feature)
            chat.work.update(spec=pathlib.Path(path).name, feature=spec.feature)
        chat.ws.journal = []
        results: dict = {}
        final = "not run"
        paused = ""

        def _plan(plan_text: str, **kw) -> dict:
            """E-214: a plan the RAM guard paused is yours to decide (go on anyway, make room, stop), never a failure
            to re-plan. The guard counts the chat model's own memory, so in the chat it asks instead of stopping."""
            nonlocal paused
            kw = {"full_test_command": full_tests, "on_event": EventPrinter(console), "record_dir": record_dir,
                  "num_ctx": num_ctx, "git": False, "harness": harness, **kw}
            got = loop_mod.run_plan(plan_text, chat.ws, local_llm, **kw)
            while got.get("paused"):
                said = "stop" if session_mode == "auto" else ui.menu.choose(
                    console, f"Paused before the next step: {got['paused']}. Most of that memory is the model itself; "
                             "going on works but is slower.",
                    [("anyway", "Go on anyway (slower)"), ("free", "Make room first (/free), then go on"),
                     ("stop", "Stop here (nothing is half-done)")], default="anyway")
                chat.rec.write("plan_paused", reason=got["paused"], choice=said or "stop", by="user")
                if said == "free":
                    _cmd_free(model, num_ctx, cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434")
                    got = loop_mod.run_plan(plan_text, chat.ws, local_llm, **{**kw, "resume": True})
                elif said == "anyway":
                    got = loop_mod.run_plan(plan_text, chat.ws, local_llm, **{**kw, "resume": True, "min_ram_gb": 0.0})
                else:
                    paused = got["paused"]
                    break
            return got

        try:
            out = _plan(text, record_ctx=_plan_ctx, fail_first=spec is not None)
            results, final = dict(out["tasks"]), out["final_tests"]
            env = dict(out.get("needs_env") or {}) if not paused else {}
            if env:  # Stage 2.4 (E-152): a task stopped on a missing library: install it (your OK), run those again
                still = _offer_installs(names=sorted(set(env.values())), why="A step needs")
                ready = {tid for tid, mod in env.items() if mod not in still}
                if ready:
                    again = [t for t in tasks if t.id in ready or (t.id not in results and t.id not in env)]
                    ids = {t.id for t in again}  # a need that already passed is met: keep only needs rerun now

                    def _needs_now(body):
                        return re.sub(r"(?m)^(\s*-\s*Needs:).*$", lambda m: m.group(1) + " " + (", ".join(
                            n for n in re.findall(r"T\d+", m.group(0)) if n in ids) or "-"), body)
                    sub = "## Tasks\n\n" + "\n\n".join(f"### {t.id}: {t.title}\n{_needs_now(t.body)}" for t in again)
                    console.print(Text(f"  ▶ running {', '.join(t.id for t in again)} again with the library "
                                       "installed", style="m.tool"))
                    # their checks already failed before their work: no fail-first on the rerun
                    out3 = _plan(sub, record_ctx={**_plan_ctx, "after_install": True})
                    results.update(out3["tasks"])
                    final = out3["final_tests"]
                    env = dict(out3.get("needs_env") or {})
            failed = {tid: f"{r.get('tests', '')} · {str(r.get('summary', ''))[:300]}"
                      for tid, r in results.items() if r.get("status") not in ("passed", "needs_env")}
            if not paused:  # E-214: a paused plan's later steps were not skipped for a failure; they wait
                failed.update({t.id: "skipped: it needed a step that failed" for t in tasks
                               if t.id not in results and not env})
            else:
                console.print(Text(f"  ⏸ stopped before the next step ({paused}); nothing is half-done. Ask again "
                                   "when there is room (`/free` helps).", style="m.info"))
            if env:
                console.print(Text(f"  ⚠ still needs installing: {', '.join(sorted(set(env.values())))} "
                                   "(the steps that need it keep their work; `/run` the spec again after)", style="m.info"))
            if failed and not paused:  # E-214: no re-plan of a pause
                console.print(Text(f"  ↻ {len(failed)} step(s) did not pass: re-planning them once, smaller …",
                                   style="m.info"))
                retry = planner_mod.replan_failed(local_llm, text, failed)
                if retry:
                    _, rtasks = loop_mod.parse_plan(retry)
                    titles.update({t.id: t.title for t in rtasks})
                    console.print(Markdown(retry[retry.find("### "):]))
                    out2 = _plan(retry, record_ctx={**_plan_ctx, "replan": True}, fail_first=spec is not None)
                    results.update(out2["tasks"])
                    final = out2["final_tests"]
                else:
                    console.print(Text("  the planner could not split them further: your call", style="m.info"))
        except KeyboardInterrupt:
            console.print(Text("  stopped: the steps done so far stay; `/undo` takes back the last change set",
                               style="m.info"))
        finally:
            chat.ws.before_write = saved_hook
            chat.work.update(spec="", feature="", task_id="")
        for tid, r in results.items():
            r["title"] = titles.get(tid, "")
        note = planner_mod.resume_note(task, path, results, final)
        if paused:  # E-214: say why nothing (more) was built, not "tests failed"
            note += f"\nPaused before the next step: {paused}. Nothing is half-done.\n"
        if spec is not None:
            # Stage 2.3: every criterion's own check once more after the build (a later task may have broken an
            # earlier one), and the "you check" ones asked: your answer is recorded, never assumed
            checked = specs_mod.verify(spec, chat.ws) if results else []
            answers = {}
            for r in checked:
                if r["status"] != "you":
                    continue
                if session_mode == "auto":
                    continue  # nobody to ask now: it stays open
                said = ui.menu.choose(console, f"{r['id']} (yours to check): {r['text'][:160]}",
                                      [("yes", "Yes, it holds"), ("no", "No, it does not"), ("later", "Later")],
                                      default="later")
                if said in ("yes", "no"):
                    answers[r["id"]] = said
            line = specs_mod.verdict_line(checked, answers)
            if checked:
                note += f"\nCriteria after the build: {line}\n"
                chat.rec.write("criteria", spec=pathlib.Path(path).name, feature=spec.feature, results=checked,
                               answers=answers, author="mitra")
                if answers:
                    chat.rec.write("criteria_answers", spec=pathlib.Path(path).name, feature=spec.feature,
                                   answers=answers, author="user")
                from app.core import spec_status as ss_mod  # Stage 2.7: the history `codemitra status` reads
                ss_mod.record_criteria(pathlib.Path(cfg["workspace"]), pathlib.Path(path).name, spec.feature,
                                       checked, answers, source="chat build")
            mine_open = [r for r in checked if r["status"] == "you" and r["id"] not in answers]
            if mine_open:  # never counted as verified
                note += "You check (not verified by CodeMitra):\n" + "\n".join(
                    f"- {r['id']}: {r['text']}" for r in mine_open) + "\n"
            ok_all = bool(checked) and all(r["status"] in ("passed", "you") for r in checked) and \
                "no" not in answers.values()
            specs_mod.set_status(path, (f"built: {line}" if ok_all else f"in progress: {line}") if checked
                                 else "in progress: not built")
        from app.core import evidence as ev_mod
        from app.core import turnfacts as tf_mod
        built = ev_mod.changed_line(tf_mod.change_rows(list(chat.ws.journal or []), chat.ws.root))
        if built:  # Stage 2.6: what the build changed, from the change journal (not the model)
            note += f"\nChanged: {built}\n"
        resume_file = pathlib.Path(cfg["workspace"]) / ".codemitra" / "resume.md"
        resume_file.parent.mkdir(parents=True, exist_ok=True)
        resume_file.write_text(note, encoding="utf-8")
        console.print(Markdown(note))
        journal = list(chat.ws.journal or [])
        if journal:
            memory.record_last_change_set(cfg["workspace"], {"entries": journal})
            session_changes.append(journal)
        from langchain_core.messages import AIMessage as _AIMessage
        messages.append(HumanMessage(content=task))
        messages.append(_AIMessage(content="I planned this and built it step by step:\n" + note))
        ok = bool(results) and all(r.get("status") == "passed" for r in results.values())
        chat.turn_log.append({"no": len(chat.turn_log) + 1, "user": task[:300],
                              "outcome": "paused" if paused else "tests_passed" if ok else "tests_failed",
                              "files": [e["path"] for e in journal]})
        return {"ok": ok, "passed": sum(1 for r in results.values() if r.get("status") == "passed"),
                "total": len(results), "paused": paused}

    def _debug_first(task: str) -> bool:
        """D-100: a reported bug goes through the debug flow (reproduce as a test, fix flow, a fresh full run decides).
        True when the flow handled the turn; False when it does not fit (a normal turn runs, as before)."""
        from app.core import debug_flow as dbg_mod
        from app.core import tools as tools_mod
        root = pathlib.Path(cfg["workspace"])
        focus = chat.focus if chat.focus and chat._projects() else ""
        ws = tools_mod.Workspace(root=root / focus, test_command=chat.ws.test_command, python=chat.ws.python,
                                 pythonpath=str(root) if focus else "", journal=[])
        if not dbg_mod.is_python_project(ws):
            return False
        t0 = time.monotonic()
        console.print(Text("  → debug flow: reproduce it as a test, fix, run the tests (done only when they pass)",
                           style="m.faint"))
        record = root / ".codemitra" / "runs" / f"debug-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
        record.parent.mkdir(parents=True, exist_ok=True)
        try:
            result, test, why = dbg_mod.debug(task, ws, local_llm, num_ctx=num_ctx, on_event=EventPrinter(console),
                                              record_path=record)
        except KeyboardInterrupt:
            result, test, why = None, "", ""
            console.print(Text("  stopped: `/undo` takes back what changed", style="m.info"))
            if not ws.journal:
                return True
        if ws.journal:
            memory.record_last_change_set(cfg["workspace"], {"entries": list(ws.journal)})
            session_changes.append(list(ws.journal))
        if result is None and why:
            console.print(Text(f"  debug flow: {why}; working on it the usual way", style="m.info"))
            chat.rec.write("debug_flow", outcome="did_not_fit", why=why, by="code")
            return False
        if result is None:
            return True
        where = f"{focus}/" if focus else ""
        changed = ", ".join(f"`{where}{c}`" for c in result.changed) or "nothing"
        if result.status == "passed":
            note = (f"✓ **Fixed and checked:** {result.summary}\n\nChanged: {changed}"
                    + (f"\n\nThe bug is reproduced by `{where}{test}`, which now passes and stays as a regression test."
                       if test else ""))
        else:
            note = (f"**Not fixed yet ({result.status}):** {result.summary}\n\nChanged: {changed}"
                    + (f"\n\n`{where}{test}` reproduces the bug and still fails." if test else "")
                    + " `/undo` takes back these changes.")
        console.print(Markdown(note))
        from langchain_core.messages import AIMessage as _AIMessage
        messages.append(HumanMessage(content=task))
        messages.append(_AIMessage(content=note))
        chat.note_request(task, "small", "debug_flow", "tests_passed" if result.status == "passed" else "tests_failed",
                          seconds=time.monotonic() - t0, flow_status=result.status, repro=test,
                          changed=list(result.changed))
        return True

    if _kaggle_died_turns is not None:
        _kaggle_report("the Kaggle GPU ended while CodeMitra was closed", turns=_kaggle_died_turns, summarize=False,
                       startup=True)
    try:
        _kaggle_at_start()
    except Exception as _exc:  # noqa: BLE001 - E-211: CodeMitra is local-first; an optional check never stops the start
        _say_line(f"☁ Kaggle check failed ({type(_exc).__name__}); working on this machine", "m.faint")
    _learning_notices(harness)

    while True:
        _set_current_task("Ready")
        ui_state.mode = session_mode
        ui.notify.ready(console)
        try:
            user_input = input_box.prompt(default=typed_ahead)
        except (EOFError, KeyboardInterrupt):
            user_input = "exit"
        typed_ahead = ""
        ui_state.can_rate = False
        if user_input in (ui.input.RATE_GOOD, ui.input.RATE_BAD):  # D-079: + / - on the empty prompt
            _verdict = "good" if user_input == ui.input.RATE_GOOD else "bad"
            console.print(Text("  " + chat.feedback(_verdict, via="key")
                               + ("  ·  `/bad <why>` adds a reason" if _verdict == "bad" else ""), style="m.faint"))
            continue
        if ui_state.mode != session_mode:   # shift+tab while typing
            session_mode = ui_state.mode
            _apply_session_mode(cfg, session_mode)

        if user_input.strip() in ["/exit", "exit", "quit"]:
            event_bus.emit(event_bus.SessionEndEvent(
                workspace=cfg["workspace"],
                session_mode=session_mode,
                total_tokens=sess_in + sess_out,
                message_count=len(messages),
                context=hook_ctx,
            ))
            _rebuild_dashboard(quiet=True)  # the page always shows every session so far (D-041)
            if signals_mod.unlabelled_pairs(chat.rec.path):  # must-have 9: what the rules left open, one call
                console.print(Text("  noting how the answers went (ctrl+c skips) …", style="m.faint"))
                try:
                    _n = chat.label_turns(_reply_llm())
                    if _n:
                        console.print(Text(f"  noted how {_n} answer(s) went, from your next messages",
                                           style="m.faint"))
                except KeyboardInterrupt:
                    pass
                except Exception:  # noqa: BLE001 - a label must never block leaving
                    pass
            if one_codemitra and threads_mod.pending_turns(chat.rec.path):
                console.print(Text("  remembering this conversation (ctrl+c skips) …", style="m.faint"))
                try:
                    _titles = threads_mod.summarize(_reply_llm(), chat.rec.path,
                                                    pathlib.Path(cfg["workspace"]).name)
                    if _titles:
                        console.print(Text("  ✎ threads: " + " · ".join(_titles[:4]), style="m.faint"))
                except KeyboardInterrupt:
                    pass
                except Exception as _exc:  # noqa: BLE001 - memory must never block leaving
                    console.print(Text(f"  could not save the threads: {str(_exc)[:120]}", style="m.faint"))
            try:  # D-098: CodeMitra never starts learning by itself; it says what waits for your review
                from app.core import signal_review as _SR
                from app.core import store as _st
                _n = len(_SR.unreviewed(sorted(set(_st.stored_files()) | {chat.rec.path})))
                if _n:
                    console.print(Text(f"  ✻ {_n} signal(s) wait for your review before CodeMitra learns from them: "
                                       "`codemitra improve --chat --review`", style="m.faint"))
            except Exception:  # noqa: BLE001 - a notice must never block leaving
                pass
            if chat.turn_no >= SESSION_RATING_MIN_TURNS:  # D-079: one key for the whole session, never required
                console.print(Text("  rate this session 1–5 (any other key skips)", style="m.faint"))
                _stars = ui.keys.one_key("12345")
                if _stars:
                    chat.rate_session(int(_stars))
                    console.print(Text(f"  thanks: {_stars}/5 noted", style="m.faint"))
            try:  # D-081: share this session, only if you chose ask / always in `codemitra share --setup`
                from app.core import share as _SH
                from app.core import store as _store
                _mode = _SH.settings().get("at_exit", "never")
                if _mode in ("ask", "always") and chat.turn_no >= 1:
                    _todo = _SH.unshared([_store.mirror_path(chat.rec.path) or chat.rec.path])[:1]
                    _go = bool(_todo) and _mode == "always"
                    if _todo and _mode == "ask":
                        console.print(Text(f"  share this session (light, scrubbed) to "
                                           f"{_SH.settings().get('repo', _SH.DEFAULT_REPO)}? y (any other key skips)",
                                           style="m.faint"))
                        _go = bool(ui.keys.one_key("yY"))
                    if _go:
                        _ok, _msg, _ = _SH.share(_todo, do_push=True)
                        console.print(Text(("  ✓ " if _ok else "  ✗ ") + _msg, style="m.faint"))
            except Exception as _exc:  # noqa: BLE001 - sharing must never block leaving
                console.print(Text(f"  could not share: {str(_exc)[:120]}", style="m.faint"))
            console.print(Text("  Bye.", style="m.dim"))
            break

        if not user_input.strip():
            continue

        if _is_bang_command(user_input):
            bang_command = _extract_bang_command(user_input)
            _set_current_task(f"Running {bang_command}")
            _cmd_run(bang_command, folded=ui_state.folded)
            continue

        if try_running is not None and not user_input.strip().startswith("/"):
            from app.core import try_app as _late_mod
            _late = _late_mod.new_traceback(try_running)
            if _late:  # E-219: an error the running app printed after /try returned (a click in a GUI, a request)
                console.print(Text(f"  ⚠ `{try_running.label}` printed an error since it started:", style="m.info"))
                console.print(Text("\n".join(_late.splitlines()[-12:]), style="m.faint"))
                if session_mode != "auto" and ui.menu.choose(
                        console, "Fix it with the debug flow? (your message is the bug report)",
                        [("yes", "Yes: reproduce it as a test, fix, run the tests"), ("no", "No: just answer my message")],
                        default="yes") == "yes":
                    _report = f"{user_input}\n\nRunning `{try_running.label}`, it printed:\n{_late}"
                    if _debug_first(_report):
                        continue
                    user_input = _report  # the flow does not fit: the normal turn sees the error too

        # ── Slash commands ────────────────────────────────────────────────────
        user_input = _strip_sentence_dot(user_input)
        _git_cmd = intent_mod.quick_command(user_input)
        if _git_cmd:  # D-099 / D-100: "push it to github", "undo that", "run it": one command, done by code
            console.print(Text(f"  → {_git_cmd}", style="m.faint"))
            user_input = _git_cmd
        cmd = user_input.strip().lower()
        force_kind = ""  # D-065 P3: /plan <task> plans first, /do <task> skips planning
        if cmd.startswith("/plan ") and not cmd.startswith(("/plan template", "/plan check", "/plan help")):
            force_kind, user_input = "big", user_input.strip()[len("/plan "):].strip()
            cmd = user_input.lower()
        elif cmd.startswith("/do "):
            force_kind, user_input = "small", user_input.strip()[len("/do "):].strip()
            cmd = user_input.lower()

        if cmd in ("/help", "help"):
            _print_help()
            continue

        if cmd in ("/clear", "clear", "/reset"):
            messages = [SystemMessage(content=system_prompt)]
            console.print("[dim]Session reset.[/dim]")
            continue

        if cmd in ("/init", "codemitra init"):
            _run_init()
            continue

        if cmd.startswith("/skills"):
            ai_reply = _build_skills_reply(available_skills, user_input, workspace=cfg["workspace"])
            if ai_reply.startswith("✓"):  # added or removed: use_skill sees it now, the short list at the next start
                available_skills[:] = skills_registry.discover(cfg["workspace"], cfg.get("skill_dirs"))
                ai_reply += " The short list in CodeMitra's instructions updates at the next start."
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd in ("/good", "/bad") or cmd.startswith(("/good ", "/bad ")):  # your verdict on the last turn (A4)
            verdict = "good" if cmd.startswith("/good") else "bad"
            note = user_input.strip()[len("/" + verdict):].strip()
            console.print(Text("  " + chat.feedback(verdict, note), style="m.tool"))
            continue

        if cmd.startswith("/context "):  # /context 128k|256k|auto: speed vs room, kept per model (E-046)
            if cfg.get("num_ctx"):
                _say(f"`num_ctx = {cfg['num_ctx']}` is set in codemitra.toml; change it there (it wins over /context).")
                continue
            new_ctx, err = roles_mod.choose_context(model, user_input.strip()[len("/context "):], cfg)
            if err:
                _say(err)
                continue
            num_ctx = new_ctx
            auto_compact_threshold = config.compact_threshold(cfg, num_ctx)
            local_llm = get_local_llm(model, temperature, base_url=cfg.get("ollama_local_base_url"), num_ctx=num_ctx,
                                      num_gpu=num_gpu, reasoning=thinking_setting(cfg.get("thinking")))
            review_llm = codegen_llm = local_llm
            chat.llm, chat.num_ctx = local_llm, num_ctx
            console.print(Text(f"  context: {num_ctx // 1024}K for {model} (kept for next time) · compacts at "
                               f"{auto_compact_threshold:,} tokens · Ollama reloads the model on the next message",
                               style="m.tool"))
            _print_memory_fit(model, num_ctx, cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434")
            continue

        if cmd == "/context":
            ai_reply = _build_context_reply(ctx_used, auto_compact_threshold, num_ctx)
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd == "/status":
            ai_reply = _build_status_reply(
                cfg["workspace"],
                model,
                codegen_model,
                cloud_codegen_enabled=bool(cloud_api_key),
                session_mode=session_mode,
                show_reasoning=show_reasoning,
                total_tokens=ctx_used,
                auto_compact_threshold=auto_compact_threshold,
                num_ctx=num_ctx,
            )
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd == "/mcp" or cmd.startswith("/mcp "):
            ai_reply = _build_mcp_reply(cfg["workspace"], cfg, user_input.strip()[len("/mcp"):].strip())
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd.startswith("/test"):
            target = user_input.strip()[5:].strip() or (  # D-100: in a folder of projects, the one you work on
                f"python -m pytest -q {chat.focus}" if chat.focus and chat._projects() else "pytest")
            ai_reply = _cmd_test(target, cfg["workspace"])
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd.startswith("/logs"):
            ai_reply = _cmd_logs(user_input, cfg["workspace"])
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd == "/mode" or cmd.startswith("/mode "):  # not /model (E-047)
            requested = user_input.strip()[5:].strip()
            if not requested:
                ai_reply = _build_mode_reply(session_mode)
            else:
                normalized = _normalize_session_mode(requested)
                if not _is_known_mode(requested):
                    ai_reply = f"Unknown mode: `{requested}`. Modes: `ask`, `auto-edit`, `plan` (shift+tab cycles them)."
                else:
                    session_mode = normalized
                    _apply_session_mode(cfg, session_mode)
                    ai_reply = _build_mode_reply(session_mode)
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd == "/think" or cmd.startswith("/think "):
            requested = user_input.strip()[len("/think"):].strip().lower()
            if not requested:
                ai_reply = _build_reasoning_reply(show_reasoning)
            elif requested in {"on", "show", "true"}:
                show_reasoning = True
                ai_reply = _build_reasoning_reply(show_reasoning)
            elif requested in {"off", "hide", "false"}:
                show_reasoning = False
                ai_reply = _build_reasoning_reply(show_reasoning)
            else:
                ai_reply = "Usage: `/think on` or `/think off`."
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd == "/role" or cmd == "/model roles":  # which model and tools each role uses
            lines = ["| role | model | context | from | tools | thinking |", "|---|---|---|---|---|---|"]
            have = roles_mod.installed()
            for rn in roles_mod.ROLES:
                r = roles_mod.route(rn, cfg, have)
                mark = " ◀ now" if rn == chat.role else ""
                lines.append(f"| {rn}{mark} | `{r['model']}` | {r['num_ctx'] // 1024}K | {r['source']} | "
                             f"{'all' if r['tools'] is None else len(r['tools'])} | "
                             f"{r['thinking'] or 'as set'} |")
            lines.append("\n`/role <name>` switches role (model, tools, thinking at once) · `/model role <role> <model|default>` "
                         "sets a role's model · `/model use <model>` switches the chat model now")
            _say("\n".join(lines))
            continue

        if cmd.startswith("/role "):
            role_name = cmd.split(maxsplit=1)[1].strip()
            if role_name not in roles_mod.ROLES:
                _say(f"Unknown role `{role_name}`. Roles: {', '.join(roles_mod.ROLES)}.")
                continue
            _apply_role(role_name)
            continue

        if cmd.startswith("/model role "):
            parts = user_input.strip().split()
            if len(parts) < 4 or parts[2].lower() not in roles_mod.ROLES:
                _say(f"Usage: `/model role <role> <model|default>`. Roles: {', '.join(roles_mod.ROLES)}.")
                continue
            role_name, target = parts[2].lower(), parts[3]
            if target != "default" and target not in roles_mod.installed():
                _say(f"`{target}` is not one of CodeMitra's installed models. `/model list` shows them.")
                continue
            roles_mod.save_choice(role_name, target)
            console.print(Text(f"  {role_name} → {target} (kept for next time)", style="m.tool"))
            if role_name == chat.role:
                _apply_role(role_name)
            continue

        if cmd.startswith(("/model use ", "/model switch ", "/model set ")):  # live, no restart (was: restart)
            target = user_input.strip().split(maxsplit=2)[2].strip()
            if target not in roles_mod.installed():
                _say(f"`{target}` is not one of CodeMitra's installed models. `/model list` shows them.")
                continue
            roles_mod.use_for_chat(target)  # beats codemitra.toml local_model and an older chat choice (E-054)
            toml_chat = (cfg.get("roles") or {}).get("chat") if isinstance(cfg.get("roles"), dict) else None
            if toml_chat and toml_chat != target:
                _say(f"codemitra.toml sets `[roles] chat = \"{toml_chat}\"`, which wins over `/model use`: change it there.")
            _apply_role("chat")
            continue

        if cmd.startswith("/model"):
            ai_reply = _handle_model_command(
                user_input,
                model,
                codegen_model,
                cloud_codegen_enabled=bool(cloud_api_key),
            )
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd == "/resume":
            _set_current_task("Resuming session")
            _print_progress_message("Resuming the current session", "Loading the saved session summary, plan, and recent activity.")
            ai_reply = _cmd_resume(cfg["workspace"])
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd == "/diff":
            ai_reply = _build_diff_reply(cfg["workspace"])
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd.startswith("/review"):
            review_target = _parse_review_target(user_input)
            detail = "Checking the staged git diff and status." if review_target == "staged" else "Checking the current git diff or last CodeMitra change set."
            _print_progress_message("Reviewing current changes", detail)
            ai_reply = _cmd_review(cfg["workspace"], review_llm, target=review_target)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd == "/copy":  # D-068 step 1: the last answer (a drafted mail) to the clipboard
            from app.ui import clipboard
            if not last_answer:
                _say("Nothing to copy yet.")
            elif clipboard.copy(last_answer):
                chat.signal("copy")
                console.print(Text(f"  ✓ copied the last answer ({len(last_answer.splitlines())} lines)",
                                   style="m.tool"))
            else:
                _say("Could not reach the clipboard on this system.")
            continue

        if cmd in ("/undo", "/undo all"):
            if cmd == "/undo all":
                entries = [e for journal in session_changes for e in journal]
                if entries:
                    memory.record_last_change_set(cfg["workspace"], {"entries": entries})
                session_changes.clear()
            elif session_changes:
                session_changes.pop()
            chat.signal("undo", all=cmd == "/undo all")  # D-068: you took CodeMitra's change back
            ai_reply = filesystem.undo_last_change_set(cfg["workspace"])
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd.startswith("/commit"):
            rest = user_input.strip()[7:].strip()
            generate = "--generate" in rest or "-g" in rest
            if generate:
                rest = rest.replace("--generate", "").replace("-g", "").strip()
            message = rest if rest and not generate else None
            ai_reply = _cmd_commit(cfg["workspace"], local_llm, message=message, staged=True, generate=generate)
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd == "/try":  # D-100: start the app, watch it, say what happened; an error can go to the debug flow
            from langchain_core.messages import AIMessage as _AIMessage

            from app.core import try_app as try_mod
            _root = pathlib.Path(cfg["workspace"])
            _focus = chat.focus if chat.focus and chat._projects() else ""
            _starts = try_mod.entries(_root / _focus)
            if not _starts:
                _say("I can't tell how this project starts (no main.py, app.py, a script with a `__main__` block, "
                     "package.json script or index.html" + (f" in `{_focus}`" if _focus else "") + "). Run it "
                     "yourself with `! <command>`, e.g. `! python my_app.py`.")
                continue
            _start = _starts[0]
            _key = str(_root / _focus)
            if _key in try_choice:  # E-218: the way you picked last time in this session
                _start = next((s for s in _starts if s.label == try_choice[_key]), _start)
            elif len(_starts) > 1 and session_mode != "auto":
                _pick = ui.menu.choose(console, "This project starts more than one way. Which one?",
                                       [(s.label, s.label) for s in _starts[:6]], default=_starts[0].label)
                _start = next((s for s in _starts if s.label == _pick), _start)
                try_choice[_key] = _start.label
            console.print(Text(f"  ▶ {_start.label}" + (f"  (in {_focus})" if _focus else ""), style="m.tool"))
            _w = try_mod.watch(_start, _root / _focus,
                               _root / ".codemitra" / "runs" / f"app-{time.strftime('%Y%m%d-%H%M%S')}.log")
            ai_reply = _w.text + (f"\n```\n{_w.output}\n```" if _w.output else "")
            try_running = try_mod.follow(_w, _start.label)
            _page = None
            if _w.url and not _w.traceback:  # E-220: a web page: what a person would see go wrong
                from app.core import page_check as page_mod
                console.print(Text(f"  ◌ checking the page in a headless browser: {_w.url}", style="m.faint"))
                _page = page_mod.run(_w.url, _root / ".codemitra" / "runs" / f"page-{time.strftime('%Y%m%d-%H%M%S')}.png")
                ai_reply += "\n\n" + _page.text()
                if try_running is not None:  # loading the page can make the server fail (a 500 with a traceback)
                    _w.traceback = try_mod.new_traceback(try_running)
                    if _w.traceback:
                        ai_reply += "\n\nThe server printed an error while the page loaded:\n```\n" + \
                            "\n".join(_w.traceback.splitlines()[-12:]) + "\n```"
            _say(ai_reply)
            chat.note_request(user_input, "run", "try_app", _w.state,
                              **({"page_ok": _page.ok, "page_errors": len(_page.errors) + len(_page.failed)}
                                 if _page and not _page.skipped else {}))
            messages.append(HumanMessage(content=user_input))
            messages.append(_AIMessage(content=ai_reply))
            if _w.traceback and session_mode != "auto" and ui.menu.choose(
                    console, "It printed an error. Fix it with the debug flow?",
                    [("yes", "Yes: reproduce it as a test, fix, run the tests"), ("no", "No")],
                    default="yes") == "yes":
                if not _debug_first(f"Running `{_start.label}` fails:\n{_w.traceback}"):
                    _say("The debug flow does not fit this project: describe the error and I'll work on it.")
            continue

        if cmd in ("/push", "/pull") or cmd == "/github" or cmd.startswith("/github "):
            ai_reply = _cmd_github(cfg["workspace"], user_input.strip(),
                                   ask=lambda q: ui.menu.choose(console, q, [("yes", "Yes"), ("no", "No")],
                                                                default="no") == "yes")
            _say(ai_reply)
            chat.note_request(user_input, "git", cmd.split()[0].lstrip("/"), "answered")
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            continue

        if cmd.startswith("/fix"):
            fix_command =_extract_fix_command(user_input, last_command=_LAST_SHELL_COMMAND)
            ai_reply = _cmd_fix(fix_command or "", cfg["workspace"], codegen_llm)
            _say(ai_reply)
            memory.append_activity(cfg["workspace"], user_input, ai_reply)
            memory.update_context(cfg["workspace"], user_input)
            continue

        if cmd == "/compact":
            messages = _compact(
                local_llm,
                messages,
                system_prompt,
                workspace=cfg["workspace"],
                reason="manual",
                total_tokens=ctx_used,
                rec=chat.rec,
            )
            sess_in = sess_out = 0
            ctx_used = 0
            continue

        if cmd == "/report":
            import webbrowser

            from app.core import server as dash_server
            if dash_server.running():  # the live page (codemitra dashboard) rebuilds itself on Refresh
                console.print(Text(f"  dashboard: {dash_server.URL}", style="m.faint"))
                webbrowser.open(dash_server.URL)
                continue
            out = _rebuild_dashboard()
            if out:
                webbrowser.open(out.as_uri())
                console.print(Text("  tip: `codemitra dashboard` in another terminal serves it on localhost", style="m.faint"))
            continue

        if cmd == "/doctor":
            from app.doctor import ollama_report
            ollama_url = cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434"
            from app import fit as fit_mod
            ai_reply = "\n\n".join([
                _build_resources_reply(),
                "## Memory fit\n\n" + fit_mod.markdown(fit_mod.check(model, num_ctx, base_url=ollama_url)),
                "## Run data\n\n- **Central store (never deleted, back it up yourself):** " + _store.size_text(),
                "## Ollama\n\n" + ollama_report(model, num_ctx, base_url=ollama_url),
                _build_permissions_reply(cfg, session_mode),
                "## MCP\n\n" + mcp_registry.summarize(mcp_registry.discover(cfg["workspace"])),
            ])
            _say(ai_reply)
            continue

        if cmd == "/kaggle" or cmd.startswith("/kaggle "):  # Kaggle GPU from the chat, switched live (D-061)
            from app import kaggle as kaggle_mod
            from app import remote as remote_mod
            sub = (user_input.strip().split() + ["status"])[1].lower()

            def _walk() -> bool:  # I-34: the setup checklist, the first open step guided
                import webbrowser
                return kaggle_mod.guide(echo=lambda s: console.print(Text("  " + str(s), style="m.tool")),
                                        ask=lambda q: console.input(f"[m.accent]{q}[/m.accent]"),
                                        open_url=webbrowser.open)
            try:
                if sub == "start":
                    console.print(Text("  starting a Kaggle GPU (4-8 min) · ctrl+c stops waiting, not the run",
                                       style="m.dim"))
                    try:
                        kaggle_mod.start(model, 262_144,
                                         echo=lambda s: console.print(Text(str(s), style="m.tool")))
                    except kaggle_mod.NoInternet as exc:  # I-34: walk through the fix, then start again
                        console.print(Text(f"  ✗ {exc}", style="m.err"))
                        if not _walk():
                            continue
                        kaggle_mod.start(model, 262_144,
                                         echo=lambda s: console.print(Text(str(s), style="m.tool")))
                    health.check()
                    _want = backend_mod.route(session_mode, chat.role)
                    if _want == backend_mod.REMOTE:
                        _to_remote("Kaggle is ready")  # this chat now talks to Kaggle at its context
                    else:
                        console.print(Text(f"  ☁ Kaggle is ready; {backend_mod.why(_want, session_mode, chat.role)}"
                                           " until you leave it", style="m.tool"))
                elif sub == "stop":
                    kaggle_mod.stop(echo=lambda s: console.print(Text(str(s), style="m.tool")))
                    health.check()
                    if bsession.kind == backend_mod.REMOTE:
                        _to_laptop("Kaggle stopped")  # back on this machine
                elif sub == "use":  # D-064: when CodeMitra uses Kaggle
                    value = (user_input.strip().split() + ["", "", ""])[2].lower()
                    if value not in backend_mod.USE_VALUES:
                        _say("`/kaggle use now` (start at every CodeMitra start) · `/kaggle use when-needed` (on your "
                             "first write work) · `/kaggle use never` (this machine only)")
                    else:
                        backend_mod.save_prefs(kaggle_use=value, onboarded=True)
                        console.print(Text(f"  ☁ Kaggle {backend_mod.USE_TEXT[value]}", style="m.tool"))
                        if value == "now" and health.s.state not in ("up", "starting") and _has_kaggle_key():
                            _start_kaggle_background()
                elif sub == "setup":
                    if _guide_setup():
                        _walk()
                elif sub == "check":
                    _walk()
                else:
                    use = backend_mod.kaggle_use()
                    console.print(Text(f"  setting: {use or 'not decided yet'} · "
                                       f"{backend_mod.USE_TEXT.get(use, 'asked at the next start')} · "
                                       "`/kaggle use now|when-needed|never`", style="m.tool"))
                    kaggle_mod.status(echo=lambda s: console.print(Text("  " + str(s), style="m.tool")))
            except kaggle_mod.KaggleError as exc:
                console.print(Text(f"  ✗ {exc}", style="m.err"))
            except KeyboardInterrupt:
                console.print(Text("  stopped waiting; the Kaggle run goes on: `/kaggle status`", style="m.info"))
            continue

        if cmd == "/free":  # make RAM room for the model: tick programs, CodeMitra closes them (I-21)
            _cmd_free(model, num_ctx, cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434")
            continue

        if cmd == "/run" or cmd.startswith("/run "):
            parts = user_input.strip().split()
            plan_file = parts[1] if len(parts) > 1 else "plan.md"
            hours = parts[2] if len(parts) > 2 else "4"
            plan_path = (pathlib.Path(cfg["workspace"]) / plan_file.strip('"')).resolve()  # absolute paths work too
            if not plan_path.is_file():
                _say(f"No plan file `{plan_file}` here. Usage: `/run [plan.md] [hours]` (a plan with 'Done when' tests).")
                continue
            try:
                float(hours)
            except ValueError:
                _say("Usage: `/run [plan.md] [hours]`, e.g. `/run plan.md 4`.")
                continue
            project = plan_path.parent  # the project is the plan's folder, so /run works from any folder
            from app.core import night as night_mod
            n_tasks, problem = night_mod.check_plan(plan_path)
            if problem:
                _say(f"The plan cannot run: {problem}\n\n`/plan template` writes a runnable example; "
                     "`/plan check` checks a plan.")
                continue
            try:  # a branch + one commit per task needs a repo with at least one commit
                has_commit = subprocess.run(["git", "rev-parse", "--verify", "HEAD"], cwd=str(project),
                                            capture_output=True, timeout=15).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                has_commit = False
            if not has_commit:
                console.print(Text("  note: this folder's git has no commit yet (or no git): tasks will not get their own "
                                   "commits. First run e.g. `! git init` then `! git add -A` and `! git commit -m start`.",
                                   style="m.info"))
            info = night_mod.launch(plan_path, project, float(hours), model)
            chat.night_started(plan_path, info["started"])  # /good /bad judge it; its edits are not yours (E-052, E-057)
            console.print(Text(f"  ⏾ night run started: {plan_path.name} ({n_tasks} tasks) in {project} · {model} · "
                               f"up to {hours} h", style="m.tool"))
            import time as _t
            _t.sleep(6)  # an error in the first seconds is shown here, not lost in a closing window
            if info["proc"].poll() is not None:
                st = night_mod.status(n=40)
                if st and st["report"]:  # it ran, just fast (e.g. every task skipped): show what happened, not an error
                    console.print(Text("  ⏾ the night run finished within seconds:", style="m.info"))
                    console.print(Text(st["tail"] or "", style="m.dim"))
                    console.print(Markdown(st["report"]))
                else:
                    console.print(Text("  ✗ the night run stopped right away:", style="m.err"))
                    console.print(Text(night_mod.tail(pathlib.Path(info["console_log"]), 25) or "(no output)",
                                       style="m.dim"))
            else:
                console.print(Text("    showing it live here · ctrl+c stops watching (the night keeps going, also if you "
                                   "close CodeMitra) · `/night` shows it again · don't chat meanwhile", style="m.faint"))
                _follow_night()
            continue

        if cmd == "/spec" or cmd.startswith("/spec "):  # Stage 2.2: the project's feature specs
            from app.core import specs as specs_mod
            root = pathlib.Path(cfg["workspace"])
            rows = specs_mod.listing(root)
            want = user_input.strip().split()[1].upper() if len(user_input.strip().split()) > 1 else ""
            if not rows:
                _say("No feature specs here yet. Ask for a bigger change (a feature, an app) and CodeMitra writes "
                     "one in `specs/` for you to approve before any code.")
            elif want:
                hit = next((name for name, _, _ in rows if name.upper().startswith(want)), "")
                if hit:
                    console.print(Markdown((specs_mod.spec_dir(root) / hit).read_text(encoding="utf-8")))
                else:
                    _say(f"No spec {want} in `specs/` ({', '.join(n.split('-', 2)[0] + '-' + n.split('-', 2)[1] for n, _, _ in rows)}).")
            else:
                _say("\n".join(["Feature specs (`/spec F-001` shows one):"]
                                + [f"- `{name}` {title} · {status}" for name, title, status in rows]))
            continue

        if cmd in ("/plan", "/plan help") or cmd.startswith(("/plan template", "/plan check")):  # runnable plans (D-055)
            from app.core import plans as plans_mod
            parts = user_input.strip().split()
            sub = parts[1].lower() if len(parts) > 1 else "help"
            target = pathlib.Path(cfg["workspace"]) / (parts[2] if len(parts) > 2 else "plan.md")
            if sub == "template":
                if target.exists():
                    _say(f"`{target.name}` already exists here; `/plan check` checks it.")
                else:
                    target.write_text(plans_mod.TEMPLATE, encoding="utf-8")
                    _say(f"Wrote the plan template to `{target}`. Fill it in (or ask CodeMitra: \"fill plan.md for <idea>\"), "
                         "then `/plan check` and `/run plan.md`.")
            elif sub == "check":
                if not target.is_file():
                    _say(f"No `{target.name}` here. `/plan template` writes one.")
                else:
                    n, problem = plans_mod.check_text(target.read_text(encoding="utf-8"), target.resolve().parent.name)
                    _say(f"✗ `{target.name}` cannot run: {problem}" if problem
                         else f"✓ `{target.name}` is runnable with `/run {target.name}` ({n} tasks).")
            else:
                _say("`/plan template` writes a runnable plan template here · `/plan check [file]` checks a plan · "
                     "`/run [plan] [hours]` builds it (CodeMitra writing whole plans itself comes with the planner).")
            continue

        if cmd == "/night":  # the latest night run: live while it runs, then the report
            from app.core import night as night_mod
            st = night_mod.status()
            if st and st["running"]:
                console.print(Text(f"  ⏾ night running · {st['elapsed_min']} min of up to {st['hours']} h · "
                                   "live below · ctrl+c stops watching", style="m.tool"))
                _follow_night()
                continue
            if not st:
                _say("No night run yet. Start one with `/run <plan.md> [hours]`.")
                continue
            state = "running" if st["running"] else "finished"
            lines = [f"**Night:** {state} · {pathlib.Path(st['plan']).name} in `{st['project']}` · {st['model']} · "
                     f"{st['elapsed_min']} min of up to {st['hours']} h"]
            if st["tail"]:
                lines += ["", "Latest lines:", "```", st["tail"], "```"]
            if st["report"] and not st["running"]:
                lines += ["", st["report"]]
            elif not st["running"] and not st["report"]:
                lines += ["", f"No report was written: see `{st['console_log']}`."]
            _say("\n".join(lines))
            continue

        if user_input.strip().startswith("/"):
            unknown = user_input.strip().split()[0]
            _rest = user_input.strip()[len(unknown):].strip()
            if unknown.lower() in ("/codemitra", "/mitra") and _rest:  # live 2026-11-14: "/codemitra kaggle start"
                _first = "/" + _rest.split()[0].lower()
                if any(c[0].split()[0] == _first for c in _COMMAND_HELP):
                    typed_ahead = "/" + _rest  # the chat's own command, ready in the input box: press Enter
                    _say(f"In the chat that is `/{_rest}`: it is in the input box, press Enter.")
                else:
                    _say(f"`codemitra {_rest}` is a terminal command: run it in another terminal (this chat can stay "
                         "open).")
                continue
            _say(f"Unknown command `{unknown}`. Type `/help` for the list.")
            continue

        _cli = intent_mod.terminal_command(user_input)
        if _cli:  # live 2026-11-11: "codemitra score" typed in the chat was explained as a question about the project
            chat.note_request(user_input, "terminal_command", "cli_hint", "answered")
            _say(f"`{_cli}` is a terminal command, not a chat message. Run it in **another terminal** "
                 f"(this chat can stay open)" + (": `codemitra score --remote` uses the Kaggle GPU, `codemitra score` the "
                                                  "laptop; it takes a while, don't chat on the same GPU meanwhile."
                                                  if _cli.startswith("codemitra score") else "."))
            continue

        # ── What kind of request (D-065 P3) ───────────────────────────────────
        request_kind = force_kind or intent_mod.classify(user_input, previous=last_kind, project_words=project_words)
        # "ok lets build it" after a discussion; an explicit `/plan <task>` is its own task
        talked_first = not force_kind and last_kind in ("general", "question")
        last_kind = request_kind
        if request_kind == "resume":  # from CodeMitra's records: instant, no model call, no searching
            _brief = resume_mod.brief(pathlib.Path(cfg["workspace"]))
            chat.note_request(user_input, "resume", "resume_brief", "answered" if _brief else "nothing_recorded")
            console.print(Markdown(_brief or "Nothing recorded for this project yet."))
            console.print(Text("  (from CodeMitra's records, no model call) · ask for the next step, or "
                               "`/plan <task>` to plan a bigger change", style="m.faint"))
            continue

        # ── Where this turn runs: laptop or Kaggle (D-062) ─────────────────────────
        for _note in bsession.notes:
            console.print(Text("  ✗ " + _note, style="m.err"))
        bsession.notes.clear()
        _hstate = health.check().state if (remote_mod.active() or bsession.kind == backend_mod.REMOTE) else "none"
        if bsession.kind == backend_mod.REMOTE and _hstate == "offline":  # must-have 13: not "Kaggle ended"
            _to_laptop(OFFLINE_KAGGLE)
        elif bsession.kind == backend_mod.REMOTE and _hstate != "up":
            _kaggle_ended("the Kaggle GPU stopped answering (30 min unused, its time limit, or stopped on Kaggle)")
            typed_ahead = user_input
            console.print(Text("  your message was not sent: it is back in the input box (enter sends it on the "
                               "laptop)", style="m.faint"))
            continue
        if _hstate == "up":
            _want = backend_mod.route(session_mode, chat.role)
            if _want != bsession.kind:
                (_to_remote if _want == backend_mod.REMOTE else _to_laptop)(
                    backend_mod.why(_want, session_mode, chat.role))
        elif _hstate != "offline" and backend_mod.route(session_mode, chat.role) == backend_mod.REMOTE and not (
                architecture == "phased" and chat.role == "chat" and not force_kind):
            _maybe_offer_kaggle()  # phased chat: only after a turn that worked (below), never for talk (D-074)

        if request_kind == "big" and (force_kind or not one_codemitra):  # D-065 P4/P5: plan first (one CodeMitra: /plan)
            _t_plan = time.monotonic()
            _plan_info = _plan_first(planner_mod.with_discussion(user_input, messages) if talked_first
                                     else user_input) or {}
            chat.note_request(user_input, "big", "plan_first", _plan_info.pop("outcome", "plan_cancelled"),
                              seconds=time.monotonic() - _t_plan, **_plan_info)
            continue

        from app.core import debug_flow as _dbg_mod
        if not force_kind and _dbg_mod.wants(user_input, request_kind) and _debug_first(user_input):
            continue  # D-100: a reported bug: reproduced, fixed and checked by the debug flow

        _before_turn = len(messages)  # Stage 2.1: a turn handed to the planner is taken back out of the history
        messages.append(HumanMessage(content=user_input))

        console.print()
        turn_started = time.monotonic()
        _turn_clock["start"] = turn_started  # the working footer counts from here
        ui.notify.working(console)

        try:
            # ── One turn of the core loop (M1 stage 2) ────────────────────────
            turn_in = turn_out = 0
            chat.mode = session_mode
            chat.request_kind, chat.path = request_kind, "loop"  # D-068: recorded with the turn
            typed_buffer.clear()
            if one_codemitra and chat.role == "chat" and not force_kind:  # D-071: the model decides
                _extra = "\n\n".join(x for x in (_fresh_notes(), threads_mod.relevant_text(user_input)) if x)
                _talk = None
                if bsession.kind == backend_mod.REMOTE and architecture == "phased":
                    _talk = _laptop_talk()  # D-074: talk on the laptop, the work on the remote GPU
                    if _talk and not backend_mod.talk_on_laptop(bsession.kind, architecture, ctx_used, _talk[1]):
                        _talk = None  # the conversation is bigger than the laptop's context: all on the remote
                if architecture == "phased":
                    turn = chat.phased(messages, notes=_extra, talk_llm=_talk[0] if _talk else None,
                                       talk_ctx=_talk[1] if _talk else 0)
                    if turn.plan_goal:  # Stage 2.1 (SPEC_DRIVEN S0): plan it for real, Go runs the step runner
                        del messages[_before_turn:]  # _run_planned adds the request and what was built
                        _t_plan = time.monotonic()
                        _plan_info = _plan_first(planner_mod.with_discussion(user_input, messages) if talked_first
                                                 else user_input) or {}
                        chat.note_request(user_input, "big", "plan_first", _plan_info.pop("outcome", "plan_cancelled"),
                                          seconds=time.monotonic() - _t_plan, via="decide", **_plan_info)
                        ui.notify.done(console, time.monotonic() - turn_started)
                        continue
                    if (chat.last_phase and bsession.kind != backend_mod.REMOTE
                            and backend_mod.route(session_mode, chat.role) == backend_mod.REMOTE):
                        _maybe_offer_kaggle()  # D-074: this turn did work, so Kaggle starts for the next ones
                else:
                    turn = chat.converse(messages, notes=_extra)
            elif request_kind in intent_mod.EVERYDAY:  # D-068 step 1: one call, no tools, thinking off
                turn = chat.reply(messages, request_kind, _reply_llm(),
                                  notes=_fresh_notes())
            elif request_kind == "question" and chat.role == "chat":  # D-068 step 2: read only, 6 steps, an answer
                turn = chat.explain(messages, notes=_fresh_notes())
            else:
                turn = chat.turn(messages)
            if chat.noticed:  # your edits since the last turn: recorded as corrections (self-improvement)
                console.print(Text(f"  ✎ noticed your change to {', '.join(chat.noticed[:3])}"
                                   f"{' …' if len(chat.noticed) > 3 else ''}: recorded as a correction of the turn before",
                                   style="m.faint"))
                chat.noticed.clear()
            typed_ahead += "".join(typed_buffer)
            turn_in, turn_out = turn.tokens_in, turn.tokens_out
            ctx_used = turn.ctx_used or ctx_used
            ai_reply = turn.text.strip()
            last_answer = ai_reply or last_answer
            if turn.journal:
                memory.record_last_change_set(cfg["workspace"], {"entries": turn.journal})
                session_changes.append(list(turn.journal))
            if turn.stopped and turn.stop_reason:
                console.print(ui.tool_line("Stopped", ok=False, detail=turn.stop_reason))
            elif not ai_reply:
                console.print(ui.tool_line("Empty reply", ok=False, detail="the model wrote no answer. Try again."))
            if getattr(chat, "last_evidence", ""):  # Stage 2.6: CodeMitra's own record of the change
                console.print(Markdown(chat.last_evidence))
            if getattr(turn, "unverified", None):  # E-110: a claim no tool result of this turn backs
                from app.core import grounding as grounding_mod
                console.print(ui.tool_line("Unverified", ok=False, detail=grounding_mod.warning(turn.unverified)))

            # ── Token bar ─────────────────────────────────────────────────────
            sess_in += turn_in; sess_out += turn_out
            if turn_in or turn_out:
                console.print(ui.turn_summary(
                    seconds=time.monotonic() - turn_started, steps=turn.steps,
                    files=len({e["path"] for e in turn.journal}), tests_run=turn.tests_run,
                    last_test_ok=turn.last_test_ok, tokens_in=turn_in, tokens_out=turn_out))
            ui.notify.done(console, time.monotonic() - turn_started)
            if ai_reply:  # D-079: + / - now rates this answer; a rare hint after a turn that changed files
                ui_state.can_rate = True
                if turn.journal and chat.turn_no - _rate_hint["last"] >= RATE_HINT_EVERY:
                    _rate_hint["last"] = chat.turn_no
                    console.print(Text("  worked?  + yes  ·  − no   (or just keep typing)", style="m.faint"))
            last_test_summary = turn.last_test_summary or last_test_summary
            if turn.remote_gone:  # D-062 B3: the remote stopped in the middle of the turn
                if health.check().state == "offline":  # must-have 13: the internet went, not Kaggle
                    _to_laptop(OFFLINE_KAGGLE)
                    console.print(Text("  the turn stopped when the internet went; send it again to run it here",
                                       style="m.faint"))
                else:
                    _kaggle_ended("the Kaggle GPU stopped answering in the middle of the turn")
                continue

            # ── Auto-compact ──────────────────────────────────────────────────
            if ctx_used >= auto_compact_threshold:  # E-025: compare the real context size
                console.print(ui.tool_line("Compacting", detail="the context is 80% full; summarising older turns"))
                tokens_before = ctx_used
                msg_count_before = len(messages)
                messages = _compact(
                    local_llm,
                    messages,
                    system_prompt,
                    workspace=cfg["workspace"],
                    reason="auto",
                    total_tokens=ctx_used,
                    rec=chat.rec,
                )
                tokens_after = 0
                msg_count_after = len(messages)
                event_bus.emit(event_bus.CompactCompleteEvent(
                    workspace=cfg["workspace"],
                    reason="auto",
                    tokens_before=tokens_before,
                    tokens_after=tokens_after,
                    messages_removed=msg_count_before - msg_count_after,
                    context=hook_ctx,
                ))
                sess_in = sess_out = 0
                ctx_used = 0

            # ── Persist to memory ─────────────────────────────────────────
            if ai_reply:
                memory.append_activity(cfg["workspace"], user_input, ai_reply)
                memory.update_context(cfg["workspace"], user_input)

        except KeyboardInterrupt:
            _set_current_task("Ready")
            repair_history(messages)
            console.print(Text("\n  Interrupted.", style="m.dim"))
        except Exception as e:
            _set_current_task("Ready")
            repair_history(messages)
            _log_error(cfg["workspace"], e)
            try:  # crashes reach the store and the dashboard too (item 0)
                import traceback as _tb
                chat.rec.write("crash", turn=chat.turn_no, error=f"{type(e).__name__}: {e}"[:500],
                               trace="".join(_tb.format_exception(e)[-8:])[-3000:])
            except Exception:
                pass
            console.print(ui.tool_line("Error", ok=False,
                                       detail=f"{_friendly_error(e)} (full trace in .codemitra/errors.log)"))


# ── Guided Builder (/create) ──────────────────────────────────────────────────


def _amend_command(original: str) -> str | None:
    """Let the user edit the command inline before running it.

    Pre-fills the prompt with the original command so the user can adjust it.
    Returns the edited command, or None if the user cancels (Ctrl+C / empty submit).
    """
    from prompt_toolkit import prompt as pt_prompt
    from prompt_toolkit.history import InMemoryHistory

    console.print(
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


def _cmd_run(command: str, workspace: str | None = None, *, folded=None) -> None:
    """`! <command>`: run a command the user typed, in their shell, inside the workspace."""
    if not command:
        console.print("[dim]Usage: [m.info]! <command>[/m.info]  e.g. ! pytest -q[/dim]")
        return
    global _LAST_SHELL_COMMAND
    _LAST_SHELL_COMMAND = command
    console.print(ui.shell_start(command))
    result = shell_agent.execute(command=command, cwd=workspace, console=console, typed_by_user=True)
    console.print(ui.shell_done(result))
    if folded is not None:
        folded.remember(f"Output of {command}", result.output)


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


def _cmd_fix(command: str, workspace: str, codegen_llm) -> str:
    global _LAST_SHELL_COMMAND
    if not command:
        return _build_fix_usage(_LAST_SHELL_COMMAND)
    _LAST_SHELL_COMMAND = command
    from app.core import fix_flow as FF
    from app.core import tools as T
    from app.core.cli import EventPrinter
    from app.core.loop import solve

    ws = T.Workspace(pathlib.Path(workspace), test_command=command, read_only=())
    ws.spill_dir = ws.root / ".codemitra" / "output"
    journal: list = []
    ws.journal = journal
    task = f"Make this command succeed: `{command}`. Find the cause of the failure and fix the code."
    record = ws.root / ".codemitra" / "runs" / time.strftime("fix-%Y%m%d-%H%M%S.jsonl")
    first = T.run_tests(ws)
    if first.passed:
        return f"`{command}` already passes ({first.summary}); nothing to fix."
    fails = T.failures(first.raw)
    # E-217: a failing pytest run that leads to project code takes the fix flow (D-096), as a pasted error does;
    # any other failure (not pytest, a crash outside a test) takes the loop, as before
    if fails and FF.locate(ws, fails):
        console.print(Text("  → fix flow: the failing tests, the code they reach, fix, run again", style="m.faint"))
        res = FF.fix(task, ws, codegen_llm, first=first, on_event=EventPrinter(console), record_path=record)
        how = "fix flow"
    else:
        res = solve(task, ws, codegen_llm, on_event=EventPrinter(console), record_path=record)
        how = "loop"
    if journal:
        memory.record_last_change_set(workspace, {"entries": journal})
    status = "fixed" if res.status == "passed" else f"not fixed ({res.status})"
    return f"`{command}`: {status} ({how}). {res.summary}"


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








# ── Tokens at which auto-compact kicks in ────────────────────────────────────
_AUTO_COMPACT_THRESHOLD = 0  # 0 = 80% of num_ctx (E-046); overridden at runtime from codemitra.toml


def _compact(
    llm,
    messages: list,
    system_prompt: str,
    *,
    workspace: str | None = None,
    reason: str = "manual",
    total_tokens: int | None = None,
    rec=None,
) -> list:
    """
    Summarise the conversation so far and return a fresh messages list.
    The system prompt is kept; everything else is replaced with a single
    HumanMessage containing the condensed history.
    Preserves structured artifacts: plan state, change sets, failures.
    """
    from langchain_core.messages import HumanMessage as HM

    # Only summarise if there is history beyond the system prompt
    history = [m for m in messages if not isinstance(m, SystemMessage)]
    if not history:
        console.print("[dim]Nothing to compact.[/dim]")
        return messages

    turns_text = []
    for m in history:
        role = type(m).__name__.replace("Message", "")
        turns_text.append(f"{role}: {getattr(m, 'content', '') or ''}")
    history_blob = "\n".join(turns_text)

    # Load structured artifacts to include in compaction
    plan_summary = ""
    change_summary = ""
    failure_summary = ""
    if workspace:
        plan_text = memory.load_plan(workspace)
        if plan_text:
            plan_summary = f"\n\n--- Active Plan ---\n{plan_text}"
        change_set = memory.load_last_change_set(workspace)
        if change_set:
            entries = change_set.get("entries") or []
            if entries:
                change_summary = f"\n\n--- Last Change Set ({len(entries)} steps) ---\n"
                for e in entries:
                    kind = e.get("kind", "unknown")
                    path = e.get("path") or e.get("src") or e.get("dest") or ""
                    change_summary += f"  {kind}: {path}\n"
        # Check activity for recent failures
        recent = memory.load_recent_activity(workspace, limit=10)
        failures = [r for r in recent if "error" in r.get("assistant", "").lower() or "failed" in r.get("assistant", "").lower() or "✗" in r.get("assistant", "")]
        if failures:
            failure_summary = f"\n\n--- Recent Failures ({len(failures)}) ---\n"
            for f in failures[-3:]:
                failure_summary += f"  {f.get('assistant', '')[:200]}\n"

    summarise_prompt = (
        "Summarise the following conversation history concisely. "
        "PRESERVE THESE EXPLICITLY:\n"
        "1. Key decisions and rationale\n"
        "2. Files created/modified/deleted\n"
        "3. Errors, failures, and their resolutions (or lack thereof)\n"
        "4. Active plan steps (completed, in-progress, pending)\n"
        "5. Next steps and unresolved blockers\n"
        "Output plain text — no JSON, no tool calls.\n\n"
        + history_blob
        + plan_summary
        + change_summary
        + failure_summary
    )

    with console.status("[m.dim]Compacting history...[/m.dim]", spinner_style="m.accent"):
        summary_msg = llm.invoke([HM(content=summarise_prompt)])
    if rec is not None:  # the compaction call is traced too (item 0)
        rec.trace([HM(content=summarise_prompt)], summary_msg, model=str(getattr(llm, "model", "") or ""),
                  purpose="compact", reason=reason)

    summary = (summary_msg.content or "").strip()
    if workspace:
        session_meta = session_agent.ensure_session(workspace)
        compact_meta = {
            "reason": reason,
            "summary": summary,
            "compacted_at": datetime.now().isoformat(timespec="seconds"),
            "turns_compacted": len(history),
            "preserved_artifacts": {
                "plan": bool(plan_summary),
                "change_set": bool(change_summary),
                "failures": bool(failure_summary),
            },
        }
        if total_tokens is not None:
            compact_meta["usage_tokens_before"] = total_tokens
        memory.save_session_metadata(
            workspace,
            {
                **session_meta,
                "last_compaction": compact_meta,
            },
        )
    console.print(ui.tool_line("Compacted", detail="the conversation was summarised to free context"))
    console.print(ui.detail_block(summary, max_lines=20))
    out = [
        SystemMessage(content=system_prompt),
        HM(content=f"[Compacted context from previous turns]\n\n{summary}"),
    ]
    from app.core import spec_status as ss_mod
    active = ss_mod.active_plan(workspace) if workspace else ""
    if active:  # Stage 2 (Mingbird): the plan goes back word for word, not through the model's summary
        out.append(HM(content=active))
        if rec is not None:
            rec.write("compact_plan", chars=len(active))
    return out


def _print_help(extra_commands=None):
    table = Table.grid(padding=(0, 2))
    table.add_column(style="m.accent", no_wrap=True)
    table.add_column(style="m.dim")
    commands = list(_COMMAND_HELP)
    for cmd, desc in commands:
        table.add_row(cmd, desc)
    console.print()
    console.print(table)
    keys = Table.grid(padding=(0, 2))
    keys.add_column(style="m.accent", no_wrap=True)
    keys.add_column(style="m.dim")
    for key, desc in _KEY_HELP:
        keys.add_row(key, desc)
    console.print()
    console.print(Text("  Keys", style="m.tool"))
    console.print(keys)


# ── D-104 D2: moved to app/commands/, re-exported for main's own code and its callers ──
from app.commands.project import (  # noqa: E402,F401
    _print_phase0_config, _print_phase0_models, _raw_tail_after, cmd_config, cmd_init, cmd_logs, cmd_mcp, cmd_models,
    cmd_skills, cmd_status, cmd_test,
)
from app.commands.runs import (  # noqa: E402,F401
    _kaggle_model, cmd_harness, cmd_kaggle, cmd_night, cmd_remote, cmd_report, cmd_solve, cmd_trace,
)
from app.commands.learn import (  # noqa: E402,F401
    _improve_chat, _practice_skill, _review_signals, _score_model, cmd_cases, cmd_coach, cmd_dashboard, cmd_improve,
    cmd_practice, cmd_score,
)
from app.commands.admin import (  # noqa: E402,F401
    cmd_setup, cmd_share, cmd_update,
)


if __name__ == "__main__":
    # `python -m app.main` runs this file as __main__; the commands registered on the importable app.main's `cli`
    from app.main import cli as _cli
    _cli()
