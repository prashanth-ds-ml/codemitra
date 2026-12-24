import contextlib
import difflib
import os
import json
import pathlib
import re
import signal
import subprocess
import sys
import time
import traceback
from datetime import datetime

from app import install

install.ensure()  # D-117: before the packages it checks are loaded

import typer  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from rich.console import Console
from app.ui.theme import md as Markdown  # D-076: theme styles + Phosphor code
from rich.table import Table
from rich.text import Text

from app.llm import get_local_llm, probe_ollama, thinking_setting
from app.agents import filesystem
from app.agents import session as session_agent
from app.agents import shell as shell_agent
from app.agents import web as web_agent
from app import ui
from app.plural import counted
from app import config, logs as app_logs, memory, skills as skills_registry, mcp as mcp_registry, policy as policy_module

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




_START_NOTES: list[str] = []  # notes from before the chat's screen is drawn (migration), shown after the header
EXIT_KEY_WAIT_S = 10.0  # audit: the exit's share question waited 20 s
KAGGLE_START_CHECK_S = 8.0  # E-242: the start's Kaggle check waits this long, then the chat opens


def _edit_answer(choice: str | None, ask_why) -> str:
    """The write approval's answer: "yes", "all" or "no: <why>". E-243: Esc (None) is a plain no; only the
    "No, and tell CodeMitra why" option asks why."""
    if choice in ("yes", "all"):
        return choice
    if choice != "no":
        return "no: "
    try:
        return f"no: {str(ask_why()).strip()}"
    except (EOFError, KeyboardInterrupt):
        return "no: "


def _say(markdown_text: str) -> None:
    """CodeMitra's reply to a command: plain markdown in the Phosphor theme, no box (D-031)."""
    console.print()
    console.print(Markdown(markdown_text or ""))


def _in_chat(text: str) -> str:
    """A message written for the terminal, as the chat shows it (audit 2026-12-10): kaggle.py says
    `codemitra kaggle start`, which inside the chat is `/kaggle start`."""
    return str(text).replace("codemitra kaggle ", "/kaggle ").replace("codemitra remote off", "/kaggle stop")


def _kaggle_echo(text: str, style: str = "m.tool") -> None:
    """One kaggle.py line in the chat: chat syntax, the same indent for every /kaggle subcommand, styled `code`."""
    console.print(ui.note_line(_in_chat(text), style=style))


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
        console.print("[m.dim]Edit CODEMITRA.md to add your project rules.[/m.dim]")
    else:
        console.print("[m.dim]Nothing to create — already initialised.[/m.dim]")

    # Always scaffold the Obsidian memory vault (skips existing files)
    vault_files = memory.init_memory(str(cwd))
    if vault_files:
        console.print("\n[m.ok]✓ Memory vault:[/m.ok] .codemitra/")
        for f in vault_files:
            console.print(f"    [m.info]{f}[/m.info]")
    else:
        console.print("[m.dim]Memory vault already exists — skipped.[/m.dim]")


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
    from app import remote as _remote  # E-228: a Kaggle remote's URL carries its token
    table.add_row("Local endpoint", _remote.shown(cfg.get("ollama_local_base_url", "http://localhost:11434")))
    console.print(table)


RATE_HINT_EVERY = 5           # D-079: the 'worked? + / -' hint at most once in this many turns
KAGGLE_FEW_HOURS = 3.0
REVIEW_STEP = 25  # D-115: the start mentions the answers that wait for your review again after this many more
OFFLINE_KAGGLE = "no internet on this machine: Kaggle keeps running and is used again when you are back online"


def _phase5_workspace(cwd: str | None = None) -> tuple[dict, str]:
    cfg = config.load(cwd=cwd)
    workspace = cfg["workspace"]
    _apply_session_mode(cfg, _normalize_session_mode(cfg.get("session_mode")))
    return cfg, workspace














def _version() -> str:
    from app import update
    if update.current():  # the installed metadata lags behind an update (D-117)
        return update.current()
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
        _START_NOTES.extend(f"✻ CodeMitra (was Mitra): {n}" for n in migrate.run())  # shown after the header
    if show_version:
        console.print(f"codemitra {_version()}")
        raise typer.Exit(0)
    if ctx.invoked_subcommand is not None:  # no chat screen: the notes now
        for _note in _START_NOTES:
            console.print(Text("  " + _note, style="m.faint"))
        _START_NOTES.clear()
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
    finally:
        ui.work.finish()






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
    ("context length",            "The conversation is too long. `/compact` shortens it, `/clear` starts fresh."),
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
    ("tab",          "Take the grey suggestion on the empty line"),
    ("enter",        "While CodeMitra works: line up your next message (↑ takes it back)"),
    ("esc",          "Stop the work; esc esc clears the input, on an empty line goes back to an earlier message"),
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
        ("/last",          "The full handoff note of the last workflow (what changed, checked, not checked, next)"),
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
        ("/rate <1-5>",    "Rate this whole session"),
        ("/theme [name]",  "Colours: phosphor, light (for a white terminal) or contrast (colour-blind friendly)"),
        ("/model",         "Show the active models (/model list: installed Ollama models)"),
        ("/context",       "Context use and when it compacts · /context 128k|256k|auto changes the size"),
        ("/think on|off",  "Show or hide the model's reasoning"),
        ("/mode [name]",   "Show or change the session mode"),
        ("/project [name]", "The project CodeMitra works on, in a folder that holds several"),
        ("! <command>",    "Run a shell command in the workspace (e.g. ! pytest -q)"),
        ("/test [cmd]",    "Run the tests (default: pytest)"),
        ("/fix <cmd>",     "Run a command, and edit + retry until it passes (bounded)"),
        ("/diff",          "Show the git diff or CodeMitra's last change set"),
        ("/undo [all]",    "Undo CodeMitra's last change (all: every change this session)"),
        ("/rewind",        "Go back to an earlier message: its files, the conversation, or both (esc esc)"),
        ("/copy",          "Copy CodeMitra's last answer (e.g. a drafted mail) to the clipboard"),
        ("/commit [msg]",  "Commit staged changes (--generate drafts the message); never pushes"),
        ("/try [args]",    "Start the app the way it starts, watch it for errors (\"run it\", \"run it with data.csv\"; - = no args)"),
        ("/new <name>",    "Make a new project: script, Streamlit app or package; git, .venv, a passing test, first commit"),
        ("/add <library>", "Install a library into the project's .venv (uv) and list it in pyproject/requirements"),
        ("/push · /pull",  "Push your commits to GitHub / pull new ones (asks first; never forces; pull fast-forwards)"),
        ("/github [use <account>]", "Your GitHub account: who CodeMitra is signed in as (GitHub's MCP), switch it"),
        ("/review [staged]", "Review the current or staged diff for real problems"),
        ("/mcp",           "MCP servers: list, test, tools, add, remove, on/off, trust, import, call"),
        ("/skills",        "Skills: list, show <name>, add <folder or git URL>, remove, import claude"),
        ("/rules",         "Project rules in .codemitra/rules/ and the files each is for"),
        ("/logs [name]",   "Inspect .codemitra logs"),
        ("/spec [F-nnn]",  "Feature specs in specs/: list them, or show one"),
        ("/resume",        "Saved session summary and recent activity"),
        ("/compact",       "Compress the conversation to free context"),
        ("/clear",         "Clear the conversation (saved files are kept)"),
        ("exit / quit",    "Exit CodeMitra"),
]
# W7 (D-111): `/help` shows these 12 most used; `/help all` shows every command
_HELP_TOP = ("/help", "/plan <task>", "/try [args]", "/fix <cmd>", "/test [cmd]", "/diff", "/undo [all]",
             "/commit [msg]", "/push · /pull", "/new <name>", "/add <library>", "/status")
# D-113: `/help all` and the groups it is read in; a command in no group is listed under "More"
_HELP_GROUPS = (
    ("Every day", ("/plan", "/try", "/test", "/fix", "/diff", "/undo", "/rewind", "/review", "/copy", "/last", "!")),
    ("Your project", ("/project", "/new", "/add", "/init", "/rules", "/spec", "/commit", "/push", "/github")),
    ("This chat", ("/help", "/status", "/mode", "/theme", "/context", "/compact", "/clear", "/resume", "/good", "/bad",
                   "/rate", "exit")),
    ("Model and machine", ("/model", "/role", "/think", "/free", "/kaggle", "/doctor")),
    ("Unattended and records", ("/run", "/night", "/report", "/logs", "/skills", "/mcp")),
)
_LAST_SHELL_COMMAND: str | None = None





def _shorten_display(text: str, max_len: int = 28) -> str:
    value = re.sub(r"\s+", " ", (text or "").strip())
    if len(value) <= max_len:
        return value
    return value[: max_len - 1].rstrip() + "…"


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


def _yes_to_offer(user_input: str, messages: list) -> bool:
    """E-272: CodeMitra's last answer ended by offering to do something and this message is a plain yes to it."""
    from app.core import chat as _chat_mod
    answer = next((str(m.content or "") for m in reversed(messages) if isinstance(m, AIMessage)
                   and not getattr(m, "tool_calls", None) and str(m.content or "").strip()), "")
    return bool(answer) and _chat_mod.is_go_ahead(user_input) and _chat_mod.offered_phase(answer) is not None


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














def _rebuild_dashboard(quiet: bool = False):
    """Rebuild ~/.codemitra/dashboard.html from the central store. Never raises (an exit must not fail on it)."""
    from app.core import dashboard as D
    try:
        out, _ = D.build()
    except Exception as exc:
        if not quiet:
            console.print(Text(f"  ✗ dashboard not rebuilt: {exc}", style="m.err"))
        return None
    if not quiet:  # audit: every exit printed the dashboard path
        console.print(Text(f"  dashboard: {out}", style="m.faint"))
    return out


def _header_extras(cfg: dict, harness, model: str = "") -> tuple[str, str, str]:
    """Header rows (audit 2026-12-10: only what tells the user something): the role models when one differs from the
    chat's model, CodeMitra's version (the title), the dashboard link when it runs."""
    roles_line = version = dash = ""
    try:
        from app.core import roles as R
        have = R.installed()
        picks = [(r, R.resolve(r, cfg, have)[0]) for r in ("planner", "builder")]
        if any(m != model for _, m in picks):
            roles_line = " · ".join(f"{r} {m}" for r, m in picks) + " · /role to switch"
    except Exception:
        pass
    try:
        from app import update
        version = update.current()  # the number a friend can tell you; the records keep the commit
    except Exception:
        pass
    try:
        from app.core import server as dash_server
        dash = dash_server.URL if dash_server.running() else ""
    except Exception:
        pass
    return roles_line, version, dash


def _tail_display(path: str, max_len: int = 60) -> str:
    """A long folder keeps its end (the project's name), not its start (audit 2026-12-10)."""
    value = (path or "").strip()
    return value if len(value) <= max_len else "…" + value[-(max_len - 1):]


def _why_left(r: dict) -> str:
    """Why a step of a build is not done, for the closing card (E-341: a skipped step said "2 tests passed")."""
    if r.get("status") == "check_passes":
        return "not built: its check passed before any work, so it proves nothing"
    tests = str(r.get("tests") or "")
    if tests and not re.fullmatch(r"\d+ passed.*", tests):
        return tests[:120]
    return " ".join(str(r.get("summary") or r.get("status") or "").split())[:160]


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
            console.print(ui.note_line(f"  ✻ learned since last time: {harness.note or 'harness v' + str(harness.version)}"
                               f" · `codemitra harness` shows it · `codemitra harness revert {seen}` undoes it",
                               style="m.tool"))
        seen_file.parent.mkdir(parents=True, exist_ok=True)
        seen_file.write_text(json.dumps({"version": harness.version}), encoding="utf-8")
        line = coach_mod.reminder(st.stored_files())
        if line:
            console.print(Text("  ✻ " + line, style="m.faint"))
        from app.core import fix_memory as _fm, improve_summary as _isum  # W8: lessons waiting, a summary due
        _due = _isum.due()
        for line in (_fm.reminder(), _due and f"{_due}: `codemitra improve summary`"):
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


def _apply_session_mode(cfg: dict, session_mode: str) -> None:
    normalized = _normalize_session_mode(session_mode)
    read_only_tools = {"git_status", "git_diff"}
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
        confirm_tool = None  # audit: the filesystem write tools were test-only and are gone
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
    ui.bottom.start(console)
    console.print()  # right under your command (D-120)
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
    from app.core.chat import ChatSession, Hooks, refers_back, repair_history
    from app.core.cli import EventPrinter

    typed = ui.TypeAhead()       # D-113: what you type while CodeMitra works
    ui.keys.use(typed)           # every question puts the keys typed before it aside, into the same place
    reads = ui.Reads(console)    # files read one after another are shown as one line

    def _busy(label, steps=None):
        """The live part of a workflow (plan, fix): esc stops it the way ctrl+c does."""
        return ui.work.Working(console, label, steps=steps, on_esc=lambda: signal.raise_signal(signal.SIGINT))

    def _ask_line(question: str) -> str:
        """A typed answer, in the box (D-116)."""
        return ui.menu.ask(console, question)

    _screen = {"tool": False, "card": ""}  # a tool's lines were the last thing shown; the file whose card was shown

    def _before_answer():
        if reads.held:
            _screen["tool"] = True
        reads.flush()
        if _screen["tool"]:  # E-329: a blank line between a tool's result and the words after it
            console.print()
            _screen["tool"] = False

    def _chat_stream(chunks, step=1):
        held = len(reads.held)
        with ui.work.hold(), ui.KeyWatcher(typed) as keys:  # the turn's live line makes room for this one (E-320)
            if ui.work.Working.active is not None:
                ui.work.Working.active.say("Working")  # what it says between two model calls and at the end
            return ui.stream_reply(console, chunks, show_reasoning=show_reasoning, stop=keys.stop,
                                   folded=ui_state.folded,
                                   label=f"Thinking · step {step}" + (f" · read {held} file{'s' * (held > 1)}" if held
                                                                      else ""),
                                   thinking_line=False, before_answer=_before_answer,
                                   under=lambda speed: ui.box.lines(typed, console.width, speed))

    def _chat_show(name, args, out, ok):
        if name == "read_file" and ok:
            reads.add(name, args, out)
            return
        reads.flush()
        _screen["tool"] = True
        if name in ("run_command", "run_plan"):
            return  # shown by their own hooks
        if name == "run_tests":
            first = out.splitlines()[0] if out else ""
            console.print(ui.tool_line("Tests", ok=ok, detail=ui.words.plain(first)))
            ui_state.folded.remember("Test output", out)
            return
        if name in ("write_file", "edit_file"):
            first, _, warning = out.partition("\n")
            card, _screen["card"] = _screen["card"], ""
            if ok and card and card == str(args.get("path", "")).replace("\\", "/"):  # its card was just shown: no repeat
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
        _screen["card"] = str(rel).replace("\\", "/")
        console.print()
        console.print(view)
        if hidden:
            ui_state.folded.remember(f"{rel} (proposed)", new if old is None else "\n".join(
                difflib.unified_diff((old or "").splitlines(), new.splitlines(), lineterm="")))
        verb = "Create this file" if old is None else "Apply this edit"
        choice = ui.menu.choose(console, f"{verb}?", [("yes", "Yes"), ("all", "Yes to all for this request"),
                                                     ("no", "No, and tell CodeMitra why")], default="yes")
        return _edit_answer(choice, lambda: _ask_line("Why not? CodeMitra works with your answer."))

    def _chat_confirm_delete(ask):
        """D-121: what goes, what still uses it, and the names it could be mistaken for; "no" is the default."""
        reads.flush()
        console.print()
        console.print(ui.tool_line("Run" if ask.kind == "script" else "Delete", ask.what))
        for line in ask.detail():
            console.print(Text("  ⎿  " + line, style="m.err" if line.startswith("⚠") else "m.dim"))
        script = ask.kind == "script"
        options = [("no", "No, do not run it" if script else "No, keep it"),
                   ("yes", "Yes, run it" if script else f"Yes, delete {ask.what}"),
                   *((s, f"No, I meant {s}") for s in ask.similar[:2])]
        choice = ui.menu.choose(console, ask.question(), options, default="no") or "no"
        if choice in ("yes", "no"):
            return choice
        return f"no: They meant {choice}: call delete_file for that one."

    def _turn_live(call):
        """E-320: one live line from Enter to the end of the turn, so no step before, between or after the model calls
        leaves the screen without a sign of life. The answer and other live parts take its place while they show."""
        with ui.work.Working(console, "Getting ready"):
            return call()

    def _chat_working(label):
        reads.flush()
        return ui.work.Working(console, label)

    def _asker():
        """W6 / W7: y/n, typed answers and picks for /try, /new, /add; with no terminal nothing is asked."""
        from app.commands.run_new import Asker
        try:
            _tty = bool(sys.stdin.isatty())
        except (AttributeError, ValueError, OSError):
            _tty = False
        return Asker(_tty,
                     yes_no=lambda q, d: ui.menu.choose(console, q, [("yes", "Yes"), ("no", "No")],
                                                        default="yes" if d else "no") == "yes",
                     text=_ask_line,
                     pick=lambda q, opts, d: ui.menu.choose(console, q, opts, default=d))

    def _show_note(text):
        """W9: a workflow's handoff note, 5 lines in Chat."""
        console.print(ui.note_card(text))

    def _chat_confirm(title, detail, question):
        choice = _choose_approval_option(title, f"{detail}\n\n{question}",
                                         [("approve", "Yes"), ("deny", "No")], fallback_default="approve")
        return choice == "approve"

    def _chat_shell(command, approved: bool = False):
        from app.commands import approvals as approvals_mod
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
        reads.flush()
        console.print()
        console.print(ui.shell_start(command))
        approvals_mod.ANNOUNCED["command"] = command
        try:
            # E-329: its output prints above the live line and the box (a hanging command showed nothing at all).
            # It gets no keys: they are yours, for your next message and esc
            with _busy(ui.work.label_for("run_command", {"command": command})):
                result = shell_agent.execute(command=command, cwd=None, console=console)
        finally:
            approvals_mod.ANNOUNCED["command"] = ""
        console.print(ui.shell_done(result))
        ui_state.folded.remember(f"Output of {command}", result.output)
        return (result.to_llm_summary(spill_dir=chat.ws.spill_dir),  # D-102 P13: long output to a file
                result.ok or result.still_running)  # E-041: running != failed

    if _me_created:
        console.print(Text(f"  ✎  created {_me_created}: add your name, mail signature, tone and stack; CodeMitra reads it "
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
            confirm_delete=_chat_confirm_delete,
            working=_chat_working,
            planner=True,  # Stage 2.1: a propose_plan decide goes to the real planner and the step runner
        ),
    )


    # ── Header + prompt setup ─────────────────────────────────────────────────
    try:
        _mcp_names = [spec.name for spec in mcp_registry.discover(cfg["workspace"]) if spec.usable]
    except Exception:
        _mcp_names = []
    console.print()
    _roles_line, _version_line, _dash_line = _header_extras(cfg, harness, model)
    console.print(ui.header.header(
        model=model,
        folder=_tail_display(str(cfg["workspace"]), 60),
        context=num_ctx,
        placement=_placement,
        roles=_roles_line,
        version=_version_line,
        dashboard=_dash_line,
    ))
    if _fit_note:
        console.print(Text("  " + _fit_note, style="m.info"))
    _fit = _print_memory_fit(model, num_ctx, cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434", quiet_ok=True)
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

    def _machine_block(speed: float | None = None) -> dict:
        """Right side of the status line: last answer's speed, CPU, RAM free, GPU (only what you can act on).
        RAM is orange below 2 GB, or below what the model still needs before its first load."""
        need = (getattr(_fit, "need_ram_gb", 0) or 0) if (_fit is not None and not chat.turn_no) else 0
        sample = sysmon.current()
        args = dict(speed=speed or chat.last_speed, slow=chat.speed_is_slow, ram_warn_gb=max(2.0, need))
        return {"right": sysmon.segments(sample, **args), "right_compact": sysmon.segments(sample, compact=True, **args)}

    def _status(speed: float | None = None, width: int | None = None) -> list[tuple[str, str]]:
        """The status line: under your input, and under everything CodeMitra shows while it works (D-114)."""
        return ui.status_line(
            model=model if chat.role == "chat" else f"{chat.role} · {model}",
            mode=ui.mode_label(ui_state.mode),
            total_tokens=ctx_used,          # E-025: what is in the context now, not the sum of all calls
            context_limit=num_ctx,
            cwd=shell_agent.get_cwd(),
            notice=ui_state.current_notice(),
            width=width,
            project=chat.focus if chat.several_projects() else "",
            **dict(zip(("backend", "backend_level"),
                       backend_mod.status_text(bsession.kind, model, num_ctx, health.s))),
            **_machine_block(speed),
        )

    ui.box.use_status(_status)
    input_box = ui.InputBox(
        workspace=cfg["workspace"],
        commands=list(_COMMAND_HELP),
        state=ui_state,
        message=ui.prompt_message,
        top=_HELP_TOP,
        toolbar=lambda: ui.framed_status(_status()),
        print_folded=_print_folded,
    )
    typed_ahead = ""
    session_changes: list[list[dict]] = []  # one journal per turn, for /undo all
    from app.core import rewind as rewind_mod
    rewind_points: list[rewind_mod.Point] = []  # D-113: where the session stood before each of your messages
    try_choice: dict[str, str] = {}  # E-218: how /try starts each project, once picked
    try_running = None  # E-219: the app /try left running; its later errors are read on your next message
    try_kept: list = []  # E-306: earlier apps you kept running when another /try started; asked about when you leave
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
            rewind_mod.forget_messages(rewind_points)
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
        console.print(Text(f"  ☁  {reason} → {cfg.get('remote') or 'remote'} · {model} {num_ctx // 1024}K",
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
            # D-115: "Last time" below says what it was; `/resume` and the report have the rest
            console.print(Text("  " + handoff.startup_line(all_turns, ws_path, session_min, path).split(" · ")[0],
                               style="m.info"))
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

    _kaggle_start: dict = {"cancel": None}  # the background start that runs now

    def _start_kaggle_background() -> None:
        """B5 a: start Kaggle while you keep working here; the next turn after it is ready moves write work there."""
        import threading as _threading
        if health.s.state == "starting":
            console.print(ui.note_line(f"  ☁  Kaggle is starting already: {health.s.stage or 'a moment'} · `/kaggle stop` stops it",
                               style="m.info"))
            return
        health.starting("uploading the notebook")
        cancel = _kaggle_start["cancel"] = _threading.Event()

        def stage(line) -> None:
            said = str(line).strip(" ·✓⏳☁").strip()
            if not cancel.is_set() and not said.startswith("still "):  # the status line counts the minutes itself
                health.starting(said[:60])

        def run():
            try:
                kaggle_mod.start(model, 262_144, echo=stage, cancel=cancel)
                health.check()
            except kaggle_mod.Cancelled:
                pass  # you stopped it: `/kaggle stop` said so
            except Exception as exc:  # noqa: BLE001 - reported before the next turn
                if cancel.is_set():
                    return
                health.s.state, health.s.stage = "none", ""
                hint = " · `/kaggle check` walks you through it" if isinstance(exc, kaggle_mod.NoInternet) else ""
                bsession.notes.append(_in_chat(f"Kaggle did not start: {exc}{hint}"))

        _threading.Thread(target=run, daemon=True, name="codemitra-kaggle-start").start()
        console.print(Text("  ☁  starting Kaggle (4-8 min, longer in a queue) · keep working, it takes over when ready",
                           style="m.tool"))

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
                _say_line(f"☁  Kaggle {backend_mod.USE_TEXT[answer]} · `/kaggle use now|when-needed|never` "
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
            token = ui.menu.ask(console, "Paste the token here (enter = later)", password=True)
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
                _say_line("☁  Kaggle: no key on this machine any more · `/kaggle setup <token>`", "m.info")
            return
        # E-242: two Kaggle API calls (60 s timeout each) held the first prompt up to 2 minutes; wait a few seconds
        import threading as _th
        _box: dict = {}

        def _readiness() -> None:
            try:
                _box["r"] = kaggle_mod.readiness()
            except Exception as exc:  # noqa: BLE001 - raised below, on this thread (E-211 handles it)
                _box["error"] = exc
        _check = _th.Thread(target=_readiness, daemon=True, name="codemitra-kaggle-check")
        _check.start()
        _check.join(KAGGLE_START_CHECK_S)
        if "error" in _box:
            raise _box["error"]
        if "r" not in _box:
            if use == "now":
                _start_kaggle_background()  # the start checks again and says what is wrong
            else:
                _say_line(f"☁  Kaggle did not answer in {KAGGLE_START_CHECK_S:.0f} s: working on this machine · "
                          "`/kaggle status` checks again", "m.faint")
            return
        r = _box["r"]
        if r["problem"]:                                             # case 4: something to fix, with the fix
            if use is not None or not backend_mod.asked_later_today():
                _say_line("☁  " + r["problem"], "m.info")
            return
        if use is None:                                              # case 2: works, never asked
            if not interactive or backend_mod.asked_later_today():
                return
            use = _ask_use(r["user"], r["left_h"])
            if use is None or use == "never":
                return
        if use == "now":                                             # case 3: said yes
            _start_kaggle_background()
        elif (r["left_h"] or 0) < KAGGLE_FEW_HOURS:  # D-115: said when it matters; `/kaggle` always shows it
            _say_line(f"☁  Kaggle: only {r['left_h'] or 0:.1f} h left this week", "m.info")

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
    last_idea = False   # E-272: the last request was a build idea talked through, not an instruction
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

    chat.check_claims = True  # E-327
    chat.keep_memory, chat.memory_llm = True, _reply_llm  # I-41: .codemitra/memory.md after every work turn

    if one_codemitra:  # sessions closed without `exit` were not remembered yet: catch up in the background (D-071)
        _runs_dir = pathlib.Path(cfg["workspace"]) / ".codemitra" / "runs"
        from app.core import after_exit as _after_exit
        _behind = [f for f in sorted(_runs_dir.glob("chat-*.jsonl"))[-3:] if threads_mod.pending_turns(f)
                   and not _after_exit.busy(f)]  # D-113: the last exit's background work is on it already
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

    _do_flag = {"on": False}  # D-111: set by /do for the next plan

    def _plan_task(said: str, talked: bool) -> str:
        """What the planner is asked: your message, with the discussion when it leans on it; for a yes the work
        CodeMitra offered (E-332: "yes" alone reached the planner, which picked a project itself)."""
        from app.core.chat import _last_answer, is_go_ahead, offered_phase
        offered = offered_phase(_last_answer(messages, len(messages))) if is_go_ahead(said) else None
        if offered or talked or refers_back(said) or (is_go_ahead(said) and len(said.split()) <= 3):
            return planner_mod.with_discussion(said, messages, folder=chat.focus, offer=offered[1] if offered else "")
        if chat.pinned:  # D-115
            return f"{said}\n\nThe work is in the folder `{chat.focus}/`: every file and test goes there."
        return said

    def _plan_first(task: str) -> dict:
        """P4 + Stage 2.2: a feature spec (criteria with checks, needs, tasks) from a small context pack; you approve
        it: Go / Change / Save / Cancel (auto mode: Go). Missing libraries are offered for install first. Returns
        what happened for the records (D-068): outcome, your choice, rounds, steps passed, the feature id."""
        from app.core import specs as specs_mod
        do_now, _do_flag["on"] = _do_flag["on"], False  # E-288: /do approves this plan only, never a later one
        looks_only = session_mode in ("plan", "read-only")  # E-293: these modes change nothing: no build from here
        console.print(ui.note_line("  ✎  a bigger change: a spec first (what done means), then small steps · "
                           "`/do <task>` skips it", style="m.tool"))
        pack = planner_mod.context_pack(pathlib.Path(cfg["workspace"]), task)
        text, feedback, choice = "", "", None
        rounds = fixes = 0
        for _round in range(6):
            rounds = _round + 1
            try:
                with _busy("Writing the spec"):
                    text, problem = planner_mod.make_spec(local_llm, task, pack, feedback=feedback,
                                                          previous=text if feedback else "",
                                                          root=pathlib.Path(cfg["workspace"]))
            except KeyboardInterrupt:
                console.print(Text("  planning stopped", style="m.info"))
                return {"outcome": "interrupted", "choice": "stopped", "rounds": rounds}
            except Exception as exc:  # noqa: BLE001 - shown, the chat goes on
                console.print(Text(f"  ✗ the planner failed: {exc}", style="m.err"))
                return {"outcome": "error", "choice": "", "rounds": rounds, "reason": str(exc)[:300]}
            from app.core.loop import parse_plan as _parse_plan
            console.print()
            console.print(ui.spec_card(specs_mod.parse(text), _parse_plan(text)[1],
                                       list(dict.fromkeys(planner_mod.spec_paths(text))), problem))
            if (session_mode == "auto" or (do_now and not looks_only)) and not problem:
                choice = "go"
                console.print(Text("  /do: approved automatically, building it now" if do_now
                                   else "  auto mode: building it now", style="m.faint"))
                chat.rec.write("answer", question="Approve this spec?", choice="go", default="go",
                               unattended=False, auto=True, source="harness")
                break
            do_now = False  # you are asked now, so the next round asks too
            _build = [] if looks_only else [("go", "Build it anyway" if problem else "Go: approve and build it step by step")]
            _fix = [("fix", "Let CodeMitra fix that first")] if problem and fixes < 2 else []  # E-335
            _less = [("full", "Show the whole spec")]  # D-118: the rare choices are behind "More"
            _less += _build if problem and _fix else []
            _less += [] if looks_only else [("save", "Approve and save it for `/run`, unattended")]
            _first = (_fix or _build) if problem else _build
            _first = _first + ([("save", "Approve and save it for `/run`")] if looks_only else [])
            _more = False
            while True:
                choice = ui.menu.choose(
                    console, "Approve this spec?" + (f" ({session_mode} mode builds nothing: shift+tab to another mode to "
                                                     "build)" if looks_only else ""),
                    _first + [("change", "Change it (say how)")] + (_less if _more else [("more", "More …")])
                    + [("cancel", "Cancel")],
                    default=_less[0][0] if _more and _less else
                    _fix[0][0] if _fix else "change" if problem else "save" if looks_only else "go")
                if choice == "more":
                    _more = True
                    continue
                if choice != "full":
                    break
                console.print(Markdown(text))
                _less = [x for x in _less if x[0] != "full"]
            if choice == "fix":
                fixes += 1
                feedback = f"fix this and keep the rest: {problem}"
                continue
            if choice != "change":
                break
            try:
                feedback = _ask_line("What should change?").strip()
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
            console.print(ui.note_line(f"  not building yet: install {', '.join(still)} first, then `/run {rel}` (the spec is "
                               "saved)", style="m.info"))
            specs_mod.set_status(path, f"waiting: install {', '.join(still)}")
            return {"outcome": "needs_env", "choice": "go", "rounds": rounds, "feature": fid, "needs": still}
        if choice == "save":
            rel = path.relative_to(pathlib.Path(cfg["workspace"])).as_posix()
            console.print(ui.note_line(f"  saved · `/run {rel} 4` builds it unattended", style="m.tool"))
            return {"outcome": "plan_saved", "choice": "save", "rounds": rounds, "feature": fid}
        from app.core import handoff_note as _hn
        from app.core import workbranch as _wb
        _root = pathlib.Path(cfg["workspace"])
        _branch = _wb.start(_root, "change", task.splitlines()[0])  # E-292: the work goes on its own branch
        if _branch and _branch.base != _branch.name:
            console.print(Text(f"  working on the branch {_branch.name} (your {_branch.base} stays as it is)",
                               style="m.faint"))
        try:
            done = _run_planned(task, text, path, spec=spec, git=_branch is not None)
        except BaseException:
            _wb.finish(_root, _branch, "leave", journal=chat.ws.journal)  # E-287: never left on the work branch
            raise
        _end = ""
        if _branch and _branch.base != _branch.name and not _wb.count(_root, _branch):
            _wb.finish(_root, _branch, "drop")  # no commit: back on your branch, whatever is on disk stays
        elif _branch and _branch.base == _branch.name:
            _end = _wb.finish(_root, _branch, "keep")  # it was a work branch already: say so, merge nothing
            console.print(Text("  " + _end, style="m.info"))
        elif _branch and done.get("paused"):
            _end = f"the work so far is on {_branch.name}; `git switch {_branch.base}` goes back to your branch"
            console.print(Text("  " + _end, style="m.info"))
        elif _branch:
            # D-111 W4: back in Chat, you choose what happens to the task commits
            _default = "k" if done["ok"] or done["only_old"] else "l"  # unfinished work is not merged unless you say so
            _pick, _asked = _default, _has_tty() and session_mode != "auto"
            _both = _wb.mixed(_branch, done.get("files") or [])
            if _asked:
                _pick = ui.menu.choose(console, f"Keep the work of {_branch.name} on {_branch.base}?"
                                       + (f" (the commits also hold your own unsaved edits in {', '.join(_both)}; "
                                          "drop puts them back as they were)" if _both else ""),
                                       [("k", "Keep: merge the task commits"), ("s", "Squash: one commit"),
                                        ("l", "Leave it on its branch for now"),
                                        ("d", "Drop: delete the branch, back to how it was")], default=_default)
            chat.rec.write("answer", question="keep, squash, leave or drop", choice=_pick, default=_default,
                           unattended=not _has_tty(), source="user" if _asked else "harness")
            _end = _wb.finish(_root, _branch, {"k": "keep", "s": "squash", "d": "drop"}.get(_pick, "leave"),
                              journal=chat.ws.journal)
            console.print(Text("  " + _end, style="m.info"))
            if not chat.ws.journal:  # dropped or left: already undone here: /undo must not run over newer edits
                memory.clear_last_change_set(cfg["workspace"])
                if session_changes:
                    session_changes.pop()
        _unfinished = [] if done["nothing"] or done["passed"] == done["total"] else [
            f"{done['passed']} of {counted(done['total'], 'step')} finished"]
        _note = _hn.save(_root, _hn.Note(
            "change", "done" if done["ok"] else "not_checked" if done["nothing"] or done["only_old"] else ("stopped" if done.get("paused") or done.get("stopped_at") else "failed"), task.splitlines()[0][:120],
            changed=([] if done["nothing"] else ([done["changed"]] if done["changed"] else []) + (
                [])) + ([_end] if _end else []),
            checked=["every step"] + ([] if done["no_tests"] else [f"the project's tests: {done['final']}"])
            if done["ok"] else ["every step"] if done["problems"] else [],
            not_checked=[f"yours to check: {t[:140]}" for t in done["open"]]
            + (["the project has no tests"] if done["no_tests"] else []) if done["ok"] else done["problems"] + _unfinished if done["problems"] else [f"what you meant: this plan's checks pass already; the whole suite: "
                                               f"{done['final']}"] if done["nothing"] else [f"you stopped it at {done['stopped_at']}: the whole suite was not run", *_unfinished]
            if done.get("stopped_at") else [*_unfinished, *done["left"][:4], *(["details in .codemitra/reports/"] if (_root / ".codemitra" / "reports").is_dir() else [])],
            next="say what is still wrong: an error, a wrong result or a failing test" if done["nothing"] else
                 "say \"fix the failing tests\", or what does not hold yet" if done["problems"] else
                 "/run the saved spec to resume" if done.get("paused") else
                 "look at the changes, then ask again for what is left" if done.get("stopped_at") else ("nothing" if done["ok"] else
                 "read the report: fix plan, fix the test, a hint, or drop")), chat.rec)
        console.print()
        console.print(ui.note_card(_hn.short(_note)))
        ui_state.suggestion = _after_workflow("change", _note.status)
        return {"outcome": "nothing_to_build" if done["nothing"] else "paused" if done.get("paused") else "interrupted" if done.get("stopped_at") else "tests_passed" if done["ok"] else "tests_failed",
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
            console.print(Text(f"  ⚠  still missing: {', '.join(still)}", style="m.info"))
        return still

    def _run_planned(task: str, text: str, path, spec=None, git: bool = False) -> dict:
        """P5: one step at a time with a fresh small context and its check; failed steps re-planned once; the
        resume note written; the chat remembers what was done. Stage 2.2: each task's check must fail before the
        task (fail-first), the records carry the feature, and "you check" criteria are asked at the end."""
        from app.core import loop as loop_mod
        from app.core import specs as specs_mod
        _, tasks = loop_mod.parse_plan(text)
        titles = {t.id: t.title for t in tasks}
        # E-208: in a folder of projects the spec lives in one project folder: the chat works on it from now on,
        # and the full tests after the steps are that project's, never every project's together
        _tops = planner_mod._by_project(text)[0] if chat._projects() else []
        folder = _tops[0] if len(_tops) == 1 else ""
        full_tests = planner_mod.full_tests(text, chat.ws.root, chat.focus)  # E-334
        if folder and folder != chat.focus:
            chat.focus, chat.pinned = folder, False  # the spec you approved is for this one
            chat.rec.write("focus", turn=chat.turn_no, folder=folder, by="spec")
        console.print(Text(f"  ▶ building {len(tasks)} step{'s, one at a time' if len(tasks) != 1 else ''} · "
                           "esc stops", style="m.tool"))
        record_dir = pathlib.Path(cfg["workspace"]) / ".codemitra" / "runs" / f"plan-{time.strftime('%Y%m%d-%H%M%S')}"
        saved_hook, chat.ws.before_write = chat.ws.before_write, None
        # Stage 2.1: each step's record carries the chat session, the plan and its task ID (filled in run_plan)
        _plan_ctx = {"session_id": chat.session_id, "plan": pathlib.Path(path).name}
        if spec is not None:  # Stage 2.2: the feature and its spec file on every row of every step
            _plan_ctx.update(spec=pathlib.Path(path).name, feature=spec.feature)
            chat.work.update(spec=pathlib.Path(path).name, feature=spec.feature)
        chat.ws.journal = []
        results: dict = {}
        final, suite_ok, tests_before = "not run", False, {}
        checked: list = []  # every criterion after the build, and your answers
        answers: dict = {}
        paused = ""
        stopped_at = ""  # E-318: the step you stopped the build at
        nothing = False  # E-326: every check of the plan passed before any work
        live: list = []  # the steps of each run, and how each one ended

        def _plan(plan_text: str, **kw) -> dict:
            """E-214: a plan the RAM guard paused is yours to decide (go on anyway, make room, stop), never a failure
            to re-plan. The guard counts the chat model's own memory, so in the chat it asks instead of stopping."""
            nonlocal paused
            printer = EventPrinter(console)
            kw = {"full_test_command": full_tests, "on_event": printer, "record_dir": record_dir,
                  "num_ctx": num_ctx, "git": git, "harness": harness, **kw}
            steps = ui.work.Steps([(t.id, t.title) for t in loop_mod.parse_plan(plan_text)[1]])
            live.append(steps)

            def _build(**more) -> dict:
                try:
                    with _busy("Building", steps):
                        return loop_mod.run_plan(plan_text, chat.ws, local_llm, **{**kw, **more})
                finally:
                    printer.reads.flush()

            got = _build()
            while got.get("paused"):
                said = "stop" if session_mode == "auto" else ui.menu.choose(
                    console, f"Paused before the next step: {got['paused']}. Most of that memory is the model itself; "
                             "going on works but is slower.",
                    [("anyway", "Go on anyway (slower)"), ("free", "Make room first (/free), then go on"),
                     ("stop", "Stop here (nothing is half-done)")], default="anyway")
                chat.rec.write("plan_paused", reason=got["paused"], choice=said or "stop", by="user")
                if said == "free":
                    _cmd_free(model, num_ctx, cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434")
                    got = _build(resume=True)
                elif said == "anyway":
                    got = _build(resume=True, min_ram_gb=0.0)
                else:
                    paused = got["paused"]
                    break
            return got

        try:
            out = _plan(text, record_ctx=_plan_ctx, fail_first=spec is not None)
            results, final, suite_ok = dict(out["tasks"]), out["final_tests"], bool(out.get("final_tests_passed"))
            tests_before = out.get("tests_before") or {}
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
                    console.print(Text(f"  ▶ running {ui.words.steps(', '.join(t.id for t in again))} again with the library "
                                       "installed", style="m.tool"))
                    # their checks already failed before their work: no fail-first on the rerun
                    out3 = _plan(sub, record_ctx={**_plan_ctx, "after_install": True})
                    results.update(out3["tasks"])
                    final, suite_ok = out3["final_tests"], bool(out3.get("final_tests_passed"))
                    env = dict(out3.get("needs_env") or {})
            failed = {tid: f"{r.get('tests', '')} · {str(r.get('summary', ''))[:300]}"
                      for tid, r in results.items() if r.get("status") not in ("passed", "needs_env")}
            if not paused:  # E-214: a paused plan's later steps were not skipped for a failure; they wait
                failed.update({t.id: "skipped: it needed a step that failed" for t in tasks
                               if t.id not in results and not env})
            else:
                console.print(ui.note_line(f"  ⏸  stopped before the next step ({paused}); nothing is half-done. Ask again "
                                   "when there is room (`/free` helps).", style="m.info"))
            if env:
                console.print(ui.note_line(f"  ⚠  still needs installing: {', '.join(sorted(set(env.values())))} "
                                   "(the steps that need it keep their work; `/run` the spec again after)", style="m.info"))
            if (spec is not None and not paused and results and not chat.ws.journal
                    and all(r.get("status") == "check_passes" for r in results.values())):
                # E-326 (live 2026-12-23): every check of the plan passed before any work; planning it again gave
                # the same checks, and "failed, 0 of 2 tasks" said nothing about what is wrong
                nothing = all(r["status"] in ("passed", "you") for r in specs_mod.verify(spec, chat.ws))
            if nothing:
                console.print(Text("  – nothing to build: every check of this plan passes already. If something is "
                                   "still wrong, say what you see (an error, a wrong result, a failing test).",
                                   style="m.info"))
            elif failed and not paused:  # E-214: no re-plan of a pause
                console.print(Text(f"  ↻  {counted(len(failed), 'step')} did not pass: re-planning them once, smaller …",
                                   style="m.info"))
                with _busy("Planning the failed steps again"):
                    retry = planner_mod.replan_failed(local_llm, text, failed)
                if retry:
                    _, rtasks = loop_mod.parse_plan(retry)
                    titles.update({t.id: t.title for t in rtasks})
                    console.print(Text("\n".join(f"    • {t.title}" for t in rtasks), style="m.text"))
                    out2 = _plan(retry, record_ctx={**_plan_ctx, "replan": True}, fail_first=spec is not None)
                    results.update(out2["tasks"])
                    final, suite_ok = out2["final_tests"], bool(out2.get("final_tests_passed"))
                else:
                    console.print(Text("  the planner could not split them further: your call", style="m.info"))
        except KeyboardInterrupt:
            for s in live:  # what the run said before it was stopped: only these steps are done
                results.update({tid: {**results.get(tid, {}), "status": "passed"} for tid, how in s.state.items()
                                if how == "done"})
            at = next((f"{tid} {title}" for tid, title in (live[-1].items if live else [])
                       if live[-1].state.get(tid) not in ("done", "failed", "skipped")), "the last checks")
            stopped_at = at
            console.print(ui.note_line("  stopped: the steps done so far stay; `/undo` takes back the last change set",
                               style="m.info"))
        finally:
            chat.ws.before_write = saved_hook
            chat.work.update(spec="", feature="", task_id="")
        for tid, r in results.items():
            r["title"] = titles.get(tid, "")
        built_all = bool(results) and not stopped_at and all(r.get("status") == "passed" for r in results.values())
        note = ""
        if spec is not None:
            # Stage 2.3: every criterion's own check once more after the build (a later task may have broken an
            # earlier one), and the "you check" ones asked: your answer is recorded, never assumed
            checked = specs_mod.verify(spec, chat.ws) if results and not stopped_at else []
            for r in checked:
                if r["status"] != "you":
                    continue
                if session_mode == "auto":
                    continue  # nobody to ask now: it stays open
                said = ui.menu.choose(console, f"Does this hold? {r['text'][:160]}",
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
        not_met = [f"{r['id']} ({r['text'][:100]})" for r in checked if r["status"] == "failed" or answers.get(r["id"]) == "no"]
        problems, only_old = planner_mod.end_problems(final, suite_ok, tests_before, not_met) if built_all else ([], False)
        if spec is not None:
            if mine_open:  # never counted as verified
                note += "You check (not verified by CodeMitra):\n" + "\n".join(
                    f"- {r['id']}: {r['text']}" for r in mine_open) + "\n"
            ok_all = bool(checked) and all(r["status"] in ("passed", "you") for r in checked) and \
                "no" not in answers.values()
            ok_all = ok_all and (not problems or only_old)
            specs_mod.set_status(path, (f"built: {line}" if ok_all else f"in progress: {line}") if checked
                                 else f"in progress: stopped at {stopped_at}" if stopped_at else "in progress: not built")
        note = planner_mod.resume_note(task, path, results, final, stopped_at, problems) + (
            # E-214: say why nothing (more) was built, not "tests failed"
            f"\nPaused before the next step: {paused}. Nothing is half-done.\n" if paused else "") + note
        from app.core import evidence as ev_mod
        from app.core import turnfacts as tf_mod
        built = ev_mod.changed_line(tf_mod.change_rows(list(chat.ws.journal or []), chat.ws.root))
        if built:  # Stage 2.6: what the build changed, from the change journal (not the model)
            note += f"\nChanged: {built}\n"
        resume_file = pathlib.Path(cfg["workspace"]) / ".codemitra" / "resume.md"
        resume_file.parent.mkdir(parents=True, exist_ok=True)
        resume_file.write_text(note, encoding="utf-8")
        from app.core import change as _change_mod  # the note is for the records and the model; you get the card (D-115)
        journal = list(chat.ws.journal or [])
        if journal:
            memory.record_last_change_set(cfg["workspace"], {"entries": journal})
            session_changes.append(journal)
        from langchain_core.messages import AIMessage as _AIMessage
        messages.append(HumanMessage(content=task))
        in_folders = {T_top for e in journal if (T_top := chat.project_of(e["path"]))}
        if len(in_folders) == 1 and not folder and not chat.pinned:  # E-332: the next message is about what was just built
            chat.focus = in_folders.pop()
            chat.rec.write("focus", turn=chat.turn_no, folder=chat.focus, by="build")
        messages.append(_AIMessage(content="I planned this and built it step by step:\n" + note))
        ok = built_all and not problems  # E-333: never "done" next to failing tests or a criterion that does not hold
        chat.turn_log.append({"no": len(chat.turn_log) + 1, "user": task[:300],
                              "outcome": "paused" if paused else "stopped_by_user" if stopped_at else "tests_passed" if ok
                              else "tests_failed",
                              "files": [e["path"] for e in journal]})
        return {"ok": ok, "passed": sum(1 for r in results.values() if r.get("status") == "passed"),
                "total": len(tasks) if stopped_at else len(results), "paused": paused, "final": final,
                "stopped_at": stopped_at, "nothing": nothing, "problems": problems, "only_old": only_old,
                "open": [r["text"] for r in mine_open], "no_tests": built_all and not suite_ok and not problems,
                "changed": built, "left": [f"{r.get('title') or tid}: {_why_left(r)}"
                                           for tid, r in results.items() if r.get("status") != "passed"],
                "files": sorted({T_rel for e in journal if (T_rel := _change_mod.rel(chat.ws, e))})}

    def _after_workflow(workflow: str, status: str) -> str:
        """The suggestion after a workflow; /try only where there is something to start."""
        said = ui.suggest.after_workflow(workflow, status)
        if said == "/try":
            from app.core import try_app as _ta
            try:
                return said if _ta.entries(pathlib.Path(cfg["workspace"])) else ""
            except Exception:  # noqa: BLE001 - a suggestion is never worth an error
                return ""
        return said

    def _finish_session() -> None:
        """What a session leaves behind: how the answers went, the conversation's threads, the dashboard. D-113: in a
        terminal a background process does it and you are out at once; without one it runs here, as before."""
        from app.core import after_exit
        if not chat.turn_no:
            return
        if _has_tty():
            _reply_llm()  # fills _think_cache for this model
            if after_exit.start({"record": str(chat.rec.path), "ctx": dict(chat.rec.ctx), "model": model,
                                 "temperature": temperature, "base_url": cfg.get("ollama_local_base_url"),
                                 "num_ctx": num_ctx, "num_gpu": num_gpu,
                                 "reasoning": False if _think_cache.get(model) else None, "threads": one_codemitra,
                                 "project": pathlib.Path(cfg["workspace"]).name}):
                return
        _rebuild_dashboard(quiet=True)  # the page always shows every session so far (D-041)
        try:
            if signals_mod.unlabelled_pairs(chat.rec.path):  # must-have 9: what the rules left open, one call
                chat.label_turns(_reply_llm())
            if one_codemitra and threads_mod.pending_turns(chat.rec.path):
                console.print(Text("  remembering this conversation (ctrl+c skips) …", style="m.faint"))
                _titles = threads_mod.summarize(_reply_llm(), chat.rec.path, pathlib.Path(cfg["workspace"]).name)
                if _titles:
                    console.print(Text("  ✎  threads: " + " · ".join(_titles[:4]), style="m.faint"))
        except KeyboardInterrupt:
            pass
        except Exception as _exc:  # noqa: BLE001 - memory must never block leaving
            console.print(Text(f"  could not save the threads: {str(_exc)[:120]}", style="m.faint"))

    def _rewind() -> str:
        """`/rewind`: pick an earlier message and what goes back. Returns that message, for the input box."""
        nonlocal messages
        points = rewind_points[-rewind_mod.MAX_SHOWN:]
        if not points:
            _say("Nothing to go back to yet: this session has no message before this one.")
            return ""
        labels = [(str(i), rewind_mod.label(p, session_changes)) for i, p in enumerate(points)]
        picked = ui.menu.choose(console, "Go back to just before which message?", labels, default=labels[-1][0])
        if picked is None:
            return ""
        point = points[int(picked)]
        changes = rewind_mod.entries(point, session_changes)
        files = len({e.get("path") for e in changes})
        options = []
        if changes and point.messages is not None:
            options.append(("both", f"The files ({files}) and the conversation"))
        if changes:
            options.append(("files", f"Only the files ({files})"))
        if point.messages is not None:
            options.append(("chat", "Only the conversation" + ("; the files stay as they are" if changes else "")))
        if not options:
            _say("Nothing changed since that message, and the conversation before it was summarised.")
            return ""
        yours = rewind_mod.edited_since(changes)
        what = ui.menu.choose(console, "What goes back?" + (f" Your own later edits in {', '.join(yours[:4])} would be "
                                                            "lost with the files." if yours else ""),
                              options, default="chat" if yours and point.messages is not None else options[0][0])
        if what is None:
            return ""
        if what in ("both", "files"):
            memory.record_last_change_set(cfg["workspace"], {"entries": changes})
            said = filesystem.undo_last_change_set(cfg["workspace"])
            if not said.startswith("Undid"):
                _say(said)  # nothing else goes back when the files could not
                return ""
            del session_changes[point.changes:]
            chat.signal("undo", all=False)
            from app.core import router as _router_mod
            _router_mod.mark_undone(pathlib.Path(cfg["workspace"]))
        if what in ("both", "chat"):
            messages = messages[:point.messages]
        del rewind_points[rewind_points.index(point):]
        chat.rec.write("rewind", what=what, files=files if what != "chat" else 0, author="user")
        console.print(Text({"both": f"  ✓ back: {counted(files, 'file')} and the conversation",
                            "files": f"  ✓ back: {counted(files, 'file')}; the conversation stays",
                            "chat": "  ✓ back: the conversation; the files stay"}[what]
                           + (" · commits already made stay in git" if what != "chat" else ""), style="m.tool"))
        return point.text

    def _has_tty() -> bool:
        """D-111 fit rule 1: with no terminal nothing is asked (every question gets its default, recorded)."""
        try:
            return bool(sys.stdin.isatty())
        except (AttributeError, ValueError, OSError):
            return False

    def _debug_first(task: str) -> bool:
        """D-100: a reported bug goes through the debug flow (reproduce as a test, fix flow, a fresh full run decides).
        True when the flow handled the turn; False when it does not fit (a normal turn runs, as before)."""
        from app.core import debug_flow as dbg_mod
        from app.core import handoff_note as handoff_note_mod
        from app.core import tools as tools_mod
        root = pathlib.Path(cfg["workspace"])
        focus = chat.focus if chat.focus and chat._projects() else ""
        ws = tools_mod.Workspace(root=root / focus, test_command=chat.ws.test_command, python=chat.ws.python,
                                 pythonpath=str(root) if focus else "", journal=[])
        if not dbg_mod.is_python_project(ws):
            return False
        if session_mode in ("plan", "read-only"):  # E-293: these modes change nothing; the chat can still explain it
            return False
        t0 = time.monotonic()
        console.print(Text("  → debug flow: reproduce it as a test, fix, run the tests (done only when they pass)",
                           style="m.faint"))
        record = root / ".codemitra" / "runs" / f"debug-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
        record.parent.mkdir(parents=True, exist_ok=True)
        from app.core import fix_workflow as fixwf_mod  # D-111 W3: one Fix workflow around the debug flow
        printer = EventPrinter(console)
        try:
            with _busy("Looking at the bug"):
                _out = fixwf_mod.run(
                    task, ws, local_llm, num_ctx=num_ctx, on_event=printer, record_path=record,
                    ask=lambda q, d, opts=(): (ui.menu.choose(console, q, list(opts), default=d) if opts else
                                               _ask_line(q).strip()) or d,
                    say=lambda t: console.print(Text("  " + t, style="m.faint")), auto=session_mode == "auto",
                    unattended=not _has_tty())
            printer.reads.flush()
            result, test, why = _out.result, _out.test, _out.why
            if _out.note is not None:
                console.print()
                console.print(ui.note_card(handoff_note_mod.short(_out.note)))
                ui_state.suggestion = _after_workflow("fix", _out.note.status)
            if _out.handled and result is None:
                if ws.journal:  # E-287: the note promises /undo, so the changes are recorded for it
                    memory.record_last_change_set(cfg["workspace"], {"entries": list(ws.journal)})
                    session_changes.append(list(ws.journal))
                return True
        except KeyboardInterrupt:
            result, test, why = None, "", ""
            printer.reads.flush()
            console.print(ui.note_line("  stopped: `/undo` takes back what changed", style="m.info"))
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
                       if test else "")
                    + (f"\n\n{_out.end}." if _out.end else ""))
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
        _say_line(f"☁  Kaggle check failed ({type(_exc).__name__}); working on this machine", "m.faint")
    _learning_notices(harness)
    for _note in _START_NOTES:  # audit: printed before the screen was cleared, so never seen
        console.print(Text("  " + _note, style="m.faint"))
    _START_NOTES.clear()
    _waiting = ui.prefs.load()  # D-098: CodeMitra never starts learning by itself; it says when more waits for you
    if (_new := (_waiting.get("review_waiting") or 0) - (_waiting.get("review_shown") or 0)) >= REVIEW_STEP:
        console.print(ui.note_line(f"  ✻  {_waiting['review_waiting']} notes on past answers wait for your review: "
                           "`codemitra improve --chat --review` in a terminal", style="m.faint"))
    if _waiting.get("review_waiting") is not None and (_new >= REVIEW_STEP or _new < 0):
        ui.prefs.save(review_shown=_waiting["review_waiting"])
    _last_time = resume_mod.last_time(pathlib.Path(cfg["workspace"]))  # D-113: what you did last, what is next
    if _last_time:
        console.print()
        console.print(ui.header.welcome_back(_last_time))
    ui_state.suggestion = ui.suggest.at_start(has_past_work=bool(_last_time), has_files=bool(project_words))
    console.print()  # audit: the tip last, right above the prompt; the empty box names / @ and ? (D-115)
    console.print(ui.header.tip(ui.prefs.count_start()))

    while True:
        ui.work.finish()
        _set_current_task("Ready")
        ui_state.mode = session_mode
        ui.notify.ready(console)
        # D-113: a message you lined up while CodeMitra worked is sent now; when something went wrong meanwhile
        # (typed_ahead is set) nothing is sent by itself: everything waits in the input box
        ui.keys.drain()  # E-322: keys typed just before the box opens reach it in one burst, which reads as a paste
        _lined_up = "" if typed_ahead else typed.next()
        if _lined_up:
            console.print()
            console.print(ui.wrap.you_said(_lined_up, console.width))
            input_box.remember(_lined_up)
            user_input = ui.input.rating(ui_state, _lined_up)
        else:
            _draft = typed.take_all() if typed_ahead else typed.take_text()
            typed_ahead = "\n".join(x for x in (typed_ahead, _draft) if x)
            try:
                user_input = input_box.prompt(default=typed_ahead)
                if getattr(input_box, "shown", ""):
                    console.print(Text("\n" + ui.status._rule(), style="m.faint"), no_wrap=True, overflow="crop")
                    console.print(ui.wrap.you_said(input_box.shown, console.width))
            except (EOFError, KeyboardInterrupt):
                user_input = "exit"
        typed_ahead = ""
        typed.stop_asked = False
        ui_state.suggestion = ""
        _do_flag["on"] = False  # E-288: a /do whose plan never started approves nothing later
        ui_state.can_rate = False
        if user_input in (ui.input.RATE_GOOD, ui.input.RATE_BAD):  # D-079: + / - on the empty prompt
            _verdict = "good" if user_input == ui.input.RATE_GOOD else "bad"
            console.print(ui.note_line("  " + chat.feedback(_verdict, via="key")
                               + ("  ·  `/bad <why>` adds a reason" if _verdict == "bad" else ""), style="m.faint"))
            continue
        if user_input.strip() not in ("/exit", "exit", "quit", "/quit"):
            ui.work.begin(console)  # D-116: the box is there until the next prompt
        if ui_state.mode != session_mode:   # shift+tab while typing
            session_mode = ui_state.mode
            _apply_session_mode(cfg, session_mode)

        if user_input.strip() in ["/exit", "exit", "quit", "/quit"]:  # audit: help says "exit / quit"
            try:  # W6: "<name> is still running. Stop it? y/n" (default no; unattended: never asked, kept)
                from app.commands import run_new as _rn
                for _app in [*try_kept, try_running]:
                    _rn.stop_at_exit(_app, _asker(), record=chat.rec.write,
                                     line=lambda t: console.print(Text("  " + t, style="m.faint")))
            except KeyboardInterrupt:
                pass
            _finish_session()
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
                        _go = bool(ui.keys.one_key("yY", timeout=EXIT_KEY_WAIT_S))
                    if _go:
                        _ok, _msg, _ = _SH.share(_todo, do_push=True)
                        console.print(Text(("  ✓ " if _ok else "  ✗ ") + _msg, style="m.faint"))
            except KeyboardInterrupt:  # E-247
                pass
            except Exception as _exc:  # noqa: BLE001 - sharing must never block leaving
                console.print(Text(f"  could not share: {str(_exc)[:120]}", style="m.faint"))
            _files = len({e.get("path") for journal in session_changes for e in journal})
            console.print(Text.assemble(("  ✓ saved", "m.ok"), (
                (f" · {chat.turn_no} message{'s' if chat.turn_no != 1 else ''}" if chat.turn_no else "")
                + (f" · {_files} file{'s' if _files != 1 else ''} changed" if _files else "")
                + (" · the next start shows where you stopped" if chat.turn_no else "") + ". Bye.", "m.dim")))
            break

        if not user_input.strip():
            continue

        try:  # E-235: Ctrl+C in `! cmd` or a slash command stops that command, not CodeMitra
            if _is_bang_command(user_input):
                bang_command = _extract_bang_command(user_input)
                _set_current_task(f"Running {bang_command}")
                _cmd_run(bang_command, folded=ui_state.folded, rec=chat.rec, live=True)  # W9: logged, run as typed
                continue

            if try_running is not None and not user_input.strip().startswith("/"):
                from app.core import try_app as _late_mod
                _late = _late_mod.new_traceback(try_running)
                if _late:  # E-219: an error the running app printed after /try returned (a click in a GUI, a request)
                    console.print(ui.note_line(f"  ⚠  `{try_running.label}` printed an error since it started:", style="m.info"))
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
            from app.core import try_app as _try_words
            _git_cmd = _try_words.args_request(user_input) or intent_mod.quick_command(user_input)  # W6: "run it with x"
            if _git_cmd:  # D-099 / D-100: "push it to github", "undo that", "run it": one command, done by code
                console.print(Text(f"  → {_git_cmd}", style="m.faint"))
                user_input = _git_cmd
            cmd = user_input.strip().lower()
            force_kind = ""  # D-065 P3: /plan <task> plans first, /do <task> skips planning
            idea_yes = False  # E-272: set below when this message says yes to building a talked-through idea
            if cmd.startswith("/plan ") and not cmd.startswith(("/plan template", "/plan check", "/plan help")):
                force_kind, user_input = "big", user_input.strip()[len("/plan "):].strip()
                cmd = user_input.lower()
            elif cmd.startswith("/do "):
                # D-111 fit rule 5: /do = Change with the plan approved automatically (recorded)
                force_kind, user_input = "big", user_input.strip()[len("/do "):].strip()
                _do_flag["on"] = True
                cmd = user_input.lower()

            if cmd == "?":
                _print_keys()
                continue

            if cmd == "/rewind":
                typed_ahead = _rewind()
                continue

            if cmd == "/theme" or cmd.startswith("/theme "):
                _pick = cmd[len("/theme"):].strip() or ui.menu.choose(
                    console, "Which colours?", list(ui.theme.ABOUT.items()), default=ui.theme.name())
                if _pick is None:
                    continue
                if not ui.theme.use(_pick, console):
                    _say(f"No theme `{_pick}`: {', '.join(ui.theme.SCHEMES)}.")
                    continue
                ui.prefs.save(theme=_pick)
                console.print(Text(f"  ✓ {ui.theme.ABOUT[_pick]} (kept for next time)", style="m.tool"))
                continue

            if cmd == "/rate" or cmd.startswith("/rate "):
                _stars = cmd[len("/rate"):].strip()
                if _stars in ("1", "2", "3", "4", "5"):
                    chat.rate_session(int(_stars))
                    console.print(Text(f"  thanks: {_stars}/5 noted", style="m.faint"))
                else:
                    _say("Rate the session from 1 (bad) to 5 (great), for example `/rate 4`.")
                continue

            if cmd in ("/help", "help", "/help all"):
                _print_help(show_all=cmd == "/help all")
                continue

            if cmd in ("/clear", "clear", "/reset"):
                messages = [SystemMessage(content=system_prompt)]
                rewind_mod.forget_messages(rewind_points)
                sess_in = sess_out = 0  # E-245: the status line kept "ctx 85%" after /clear
                ctx_used = 0
                console.print(Text("  Conversation cleared (saved files are kept).", style="m.dim"))
                continue

            if cmd in ("/init", "codemitra init"):
                _run_init()
                continue

            if cmd == "/rules":  # D-109 C1: path-scoped project rules
                from app.core import rules as _rules_mod
                _say(_rules_mod.listing(pathlib.Path(cfg["workspace"])))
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
                from app.core import runinfo
                if num_ctx > 131072 and runinfo.small_machine():  # E-357: the model fits, a build may still pause
                    console.print(Text("  a build needs 3 GB of free memory and may pause at this size; /context 128k "
                                       "leaves more", style="m.dim"))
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
                ai_reply += "".join(f"\n- **{k}:** {', '.join(v)}" for k, v in (("MCP servers", _mcp_names),
                                                                                ("Loaded", loaded)) if v)
                _say(ai_reply)
                memory.append_activity(cfg["workspace"], user_input, ai_reply)
                memory.update_context(cfg["workspace"], user_input)
                continue

            if cmd == "/mcp" or cmd.startswith("/mcp "):
                with _busy("Asking the MCP servers"):
                    ai_reply = _build_mcp_reply(cfg["workspace"], cfg, user_input.strip()[len("/mcp"):].strip())
                _say(ai_reply)
                memory.append_activity(cfg["workspace"], user_input, ai_reply)
                memory.update_context(cfg["workspace"], user_input)
                continue

            if cmd.startswith("/test"):
                target = user_input.strip()[5:].strip() or (  # D-100: in a folder of projects, the one you work on
                    f"python -m pytest -q {chat.focus}" if chat.focus and chat._projects() else "pytest")
                with _busy("Running the tests"):
                    ai_reply = _cmd_test(target, cfg["workspace"])
                memory.append_activity(cfg["workspace"], user_input, ai_reply)
                memory.update_context(cfg["workspace"], user_input)
                continue

            if cmd == "/last":  # D-111 W2: the full handoff note of the last workflow
                from app.core import handoff_note
                _note = handoff_note.last(pathlib.Path(cfg["workspace"]))
                _say(handoff_note.full(_note) if _note else "No workflow has finished in this project yet.")
                continue

            if cmd.startswith("/logs"):
                ai_reply = _cmd_logs(user_input, cfg["workspace"])
                _say(ai_reply)
                memory.append_activity(cfg["workspace"], user_input, ai_reply)
                memory.update_context(cfg["workspace"], user_input)
                continue

            if cmd == "/project" or cmd.startswith("/project "):  # D-115
                _want = user_input.strip()[len("/project"):].strip().strip("/\\")
                _all = chat._projects()
                if not _all:
                    _say("This folder is one project: CodeMitra already works on all of it.")
                elif not _want:
                    _say((f"Working in `{chat.focus}/`." if chat.focus else "No project picked yet: CodeMitra goes by what "
                          "you ask.") + "\n\nProjects here: " + ", ".join(f"`{p}`" for p in _all)
                         + ".\n\n`/project <name>` switches · `/project off` leaves it to CodeMitra.")
                elif _want.lower() in ("off", "none", "auto"):
                    chat.work_on("")
                    _say("No fixed project any more: CodeMitra goes by what you ask.")
                elif _hit := next((p for p in _all if p.lower() == _want.lower()), "") or chat._named_project(_want):
                    chat.work_on(_hit)
                    _say(f"Working in `{_hit}/` now: new files, changes and tests stay there until you switch or name "
                         "another project.")
                else:
                    _close = difflib.get_close_matches(_want.lower(), [p.lower() for p in _all], n=1, cutoff=0.5)
                    _say(f"No project folder `{_want}` here." + (f" Did you mean `{_close[0]}`?" if _close else "")
                         + " Projects: " + ", ".join(f"`{p}`" for p in _all) + ".")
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
                with _busy("Reviewing the changes"):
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
                from app.core import router as _router_mod  # D-111 W5: an undone small edit counts against its arm
                _router_mod.mark_undone(pathlib.Path(cfg["workspace"]))
                if cmd == "/undo all":
                    entries = [e for journal in session_changes for e in journal]
                    if entries:
                        memory.record_last_change_set(cfg["workspace"], {"entries": entries})
                    session_changes.clear()
                elif session_changes:
                    session_changes.pop()
                chat.signal("undo", all=cmd == "/undo all")  # D-068: you took CodeMitra's change back
                from app.commands import run_new as _rn
                ai_reply = _rn.logged_command(chat.rec, cmd, lambda: filesystem.undo_last_change_set(cfg["workspace"]))
                _say(ai_reply)
                memory.append_activity(cfg["workspace"], user_input, ai_reply)
                memory.update_context(cfg["workspace"], user_input)
                continue

            if cmd.startswith("/commit"):
                rest = user_input.strip()[7:].strip()
                # E-244: whole words only; "/commit fix log-gen" turned on --generate (it contains "-g")
                words = rest.split()
                generate = any(w in ("--generate", "-g") for w in words)
                if generate:
                    rest = " ".join(w for w in words if w not in ("--generate", "-g"))
                message = rest if rest and not generate else None
                from app.commands import run_new as _rn
                ai_reply = _rn.logged_command(chat.rec, "/commit", lambda: _cmd_commit(
                    cfg["workspace"], local_llm, message=message, staged=True, generate=generate), generate=generate)
                _say(ai_reply)
                memory.append_activity(cfg["workspace"], user_input, ai_reply)
                memory.update_context(cfg["workspace"], user_input)
                continue

            if cmd == "/try" or cmd.startswith("/try "):  # D-100, W6: start the app, watch it, say what happened
                from langchain_core.messages import AIMessage as _AIMessage

                from app.commands import run_new as _rn
                _focus = chat.focus if chat.focus and chat._projects() else ""

                def _try_report(res, _user=user_input):
                    _page = res.page
                    chat.note_request(_user, "run", "try_app", res.state,
                                      **({"page_ok": _page.ok, "page_errors": len(_page.errors) + len(_page.failed)}
                                         if _page is not None and not _page.skipped else {}))
                    messages.append(HumanMessage(content=_user))
                    messages.append(_AIMessage(content=res.reply))

                _kept = _rn.before_another(try_running, _asker(), record=chat.rec.write,
                                           line=lambda t: console.print(Text("  " + t, style="m.tool")))
                if _kept is not None:
                    try_kept.append(_kept)
                try_running = None
                with _busy("Starting your app"):
                    _res = _rn.cmd_try(pathlib.Path(cfg["workspace"]), _focus, user_input.strip()[len("/try"):], _asker(),
                                       choice=try_choice, say=_say, line=lambda t: console.print(Text("  " + t, style="m.tool")),
                                       on_report=_try_report, debug=_debug_first, rec=chat.rec, show_note=_show_note,
                                       offer_fix=session_mode != "auto", can_pick=session_mode != "auto")
                try_running = _res.running
                continue

            if cmd.startswith("/new") and cmd.split()[0] == "/new":  # W7: a new project, then the chat moves into it
                from app.commands import run_new as _rn
                with _busy("Making the project"):
                    _made = _rn.cmd_new(pathlib.Path(cfg["workspace"]), user_input.strip()[len("/new"):].strip(), _asker(),
                                        rec=chat.rec, show_note=(_notes := []).append,
                                        line=lambda t: console.print(Text("  " + t, style="m.tool")))
                _reply = _made.text
                if _made.ok and _made.folder is not None:
                    _ws = pathlib.Path(cfg["workspace"]).resolve()
                    if _made.folder.resolve().parent == _ws and _made.folder.name in chat._projects():
                        chat.focus = _made.folder.name  # the same switch a spec's folder makes (E-208)
                        chat.rec.write("focus", turn=chat.turn_no, folder=_made.folder.name, by="new")
                        _reply += f"\n\nThe chat works on `{_made.folder.name}/` now: `/try` starts it."
                    else:
                        _reply += (f"\n\nIt is outside this chat's folder: to work on it, start CodeMitra there "
                                   f"(`cd {_made.folder}` then `codemitra`).")
                _say(_reply)
                for _t in _notes:  # W9: the handoff note after the reply
                    _show_note(_t)
                chat.note_request(user_input, "command", "new", "made" if _made.ok else "not_made")
                continue

            if cmd.startswith("/add") and cmd.split()[0] == "/add":  # W7: a library into the project's .venv
                from app.commands import run_new as _rn
                _focus = chat.focus if chat.focus and chat._projects() else ""
                with _busy("Adding the library"):
                    _reply = _rn.cmd_add(pathlib.Path(cfg["workspace"]), _focus, user_input.strip()[len("/add"):].strip(),
                                         _asker(), rec=chat.rec, show_note=(_notes := []).append,
                                         line=lambda t: console.print(Text("  " + t, style="m.tool")))
                _say(_reply)
                for _t in _notes:  # W9: the handoff note after the reply
                    _show_note(_t)
                chat.note_request(user_input, "command", "add", "added" if _reply.startswith("✓") else "not_added")
                continue

            if cmd in ("/push", "/pull") or cmd == "/github" or cmd.startswith("/github "):
                from app.commands import run_new as _rn

                def _gh_ask(q):  # W9: every y/n is an `answer` row
                    said = ui.menu.choose(console, q, [("yes", "Yes"), ("no", "No")], default="no") == "yes"
                    _rn.answered(chat.rec.write, q, "yes" if said else "no", default="no", about=cmd.split()[0])
                    return said

                with _busy("Talking to GitHub"):
                    if cmd in ("/push", "/pull"):  # change something: logged; /push ends with a handoff note
                        ai_reply = _rn.logged_command(chat.rec, cmd, lambda: _cmd_github(
                            cfg["workspace"], user_input.strip(), ask=_gh_ask), root=pathlib.Path(cfg["workspace"]),
                            note=_rn.push_note if cmd == "/push" else None, show=(_notes := []).append)
                    else:
                        ai_reply, _notes = _cmd_github(cfg["workspace"], user_input.strip(), ask=_gh_ask), []
                _say(ai_reply)
                for _t in _notes:  # W9: the handoff note after the reply
                    _show_note(_t)
                chat.note_request(user_input, "git", cmd.split()[0].lstrip("/"), "answered")
                memory.append_activity(cfg["workspace"], user_input, ai_reply)
                continue

            if cmd.startswith("/fix"):
                fix_command =_extract_fix_command(user_input, last_command=_LAST_SHELL_COMMAND)
                if fix_command:  # D-111 W3: a failing command is a bug report for the one Fix workflow
                    from app.core import fix_workflow as fixwf_mod
                    with _busy(f"Running {fix_command}"):
                        _ran = fixwf_mod.run_command(fix_command, pathlib.Path(cfg["workspace"]))
                    if _ran is None:
                        _say(f"`{fix_command}` passes: nothing to fix.")
                        continue
                    if _debug_first(_ran):
                        continue
                with _busy("Fixing"):
                    ai_reply = _cmd_fix(fix_command or "", cfg["workspace"], codegen_llm)
                _say(ai_reply)
                memory.append_activity(cfg["workspace"], user_input, ai_reply)
                memory.update_context(cfg["workspace"], user_input)
                continue

            if cmd == "/compact":
                rewind_mod.forget_messages(rewind_points)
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
                    console.print(ui.note_line("  tip: `codemitra dashboard` in another terminal serves it on localhost", style="m.faint"))
                continue

            if cmd == "/doctor":
                from app.doctor import launchers_report, ollama_report
                ollama_url = cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434"
                from app import fit as fit_mod
                ai_reply = "\n\n".join([
                    _build_resources_reply(),
                    "## Memory fit\n\n" + fit_mod.markdown(fit_mod.check(model, num_ctx, base_url=ollama_url)),
                    "## Run data\n\n- **Central store (never deleted, back it up yourself):** " + _store.size_text(),
                    "## Ollama\n\n" + ollama_report(model, num_ctx, base_url=ollama_url),
                    _build_permissions_reply(cfg, session_mode),
                    "## MCP\n\n" + mcp_registry.summarize(mcp_registry.discover(cfg["workspace"]))
                    + "\n" + launchers_report(),  # fit rule 9: npx and uvx, a warning when missing
                ])
                _say(ai_reply)
                continue

            if cmd == "/kaggle" or cmd.startswith("/kaggle "):  # Kaggle GPU from the chat, switched live (D-061)
                from app import kaggle as kaggle_mod
                from app import remote as remote_mod
                sub = (user_input.strip().split() + ["status"])[1].lower()

                def _walk() -> bool:  # I-34: the setup checklist, the first open step guided
                    import webbrowser
                    return kaggle_mod.guide(echo=_kaggle_echo,
                                            ask=lambda q: ui.menu.ask(console, q.strip(" ›:")),
                                            open_url=webbrowser.open)
                try:
                    if sub == "start":
                        if remote_mod.active() and health.check().state == "up":
                            _want = backend_mod.route(session_mode, chat.role)
                            if _want == backend_mod.REMOTE and bsession.kind != backend_mod.REMOTE:
                                _to_remote("Kaggle is ready")  # this chat now talks to Kaggle at its context
                            else:
                                console.print(Text("  ☁  Kaggle is ready already" + (
                                    "" if _want == backend_mod.REMOTE else
                                    f"; {backend_mod.why(_want, session_mode, chat.role)} until you leave it"),
                                    style="m.tool"))
                        else:
                            _start_kaggle_background()  # E-331: a queue of 30 minutes held the chat
                    elif sub == "stop":
                        if _kaggle_start["cancel"] is not None and health.s.state == "starting":
                            _kaggle_start["cancel"].set()
                            health.s.state, health.s.stage = "none", ""
                            _kaggle_echo("  ✓ no longer waiting for the Kaggle start")
                        kaggle_mod.stop(echo=_kaggle_echo)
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
                            console.print(Text(f"  ☁  Kaggle {backend_mod.USE_TEXT[value]}", style="m.tool"))
                            if value == "now" and health.s.state not in ("up", "starting") and _has_kaggle_key():
                                _start_kaggle_background()
                    elif sub == "setup":
                        if _guide_setup():
                            _walk()
                    elif sub == "check":
                        _walk()
                    elif sub == "status":
                        use = backend_mod.kaggle_use()
                        _kaggle_echo(f"setting: {use or 'not decided yet'} · "
                                     f"{backend_mod.USE_TEXT.get(use, 'asked at the next start')} · "
                                     "`/kaggle use now|when-needed|never`")
                        kaggle_mod.status(echo=_kaggle_echo)
                    else:  # audit: `/kaggle strat` silently showed the status
                        _kaggle_echo("`/kaggle status` · `/kaggle start` · `/kaggle stop` · "
                                     "`/kaggle use now|when-needed|never` · `/kaggle setup` · `/kaggle check`", "m.info")
                except kaggle_mod.KaggleError as exc:
                    _kaggle_echo(f"✗ {exc}", style="m.err")
                except KeyboardInterrupt:
                    if sub == "stop":
                        _kaggle_echo("stopped waiting; the stop was asked for: `/kaggle status` shows the run", "m.info")
                    else:
                        _kaggle_echo("Interrupted.", "m.dim")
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
                    console.print(ui.note_line("  note: this folder's git has no commit yet (or no git): tasks will not get their own "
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
                    console.print(ui.note_line("    showing it live here · ctrl+c stops watching (the night keeps going, also if you "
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
                _known = sorted({w for c in _COMMAND_HELP for w in re.findall(r"/[\w-]+", c[0])})
                _near = difflib.get_close_matches(unknown.lower(), _known, n=1, cutoff=0.6)
                if _near:  # the command you meant, ready in the box; nothing runs until you press Enter
                    typed_ahead = f"{_near[0]} {_rest}".strip()
                _say(f"Unknown command `{unknown}`." + (f" Did you mean `{_near[0]}`? It is in the input box, press Enter."
                                                        if _near else " Type `/help` for the list."))
                continue

            _slash = intent_mod.chat_command(user_input, {w for c in _COMMAND_HELP for w in re.findall(r"/[\w-]+", c[0])})
            if _slash:  # audit: "codemitra kaggle status" / "kaggle status" typed in the chat: the chat's own command
                typed_ahead = _slash
                _say(f"In the chat that is `{_slash}`: it is in the input box, press Enter.")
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
            # a message lined up before the offer was on screen is no yes to it (D-113)
            idea_yes = not force_kind and not _lined_up and last_idea and _yes_to_offer(user_input, messages)
            if idea_yes:
                request_kind = "big"  # E-272: yes to "want me to build this?" after an idea: plan it, with the talk
            last_idea = not force_kind and intent_mod.is_idea(user_input, request_kind)
            last_kind = request_kind
            if request_kind == "resume":  # from CodeMitra's records: instant, no model call, no searching
                _brief = resume_mod.brief(pathlib.Path(cfg["workspace"]))
                chat.note_request(user_input, "resume", "resume_brief", "answered" if _brief else "nothing_recorded")
                console.print(Markdown(_brief or "Nothing recorded for this project yet."))
                console.print(ui.note_line("  (from CodeMitra's records, no model call) · ask for the next step, or "
                                   "`/plan <task>` to plan a bigger change", style="m.faint"))
                continue
        except KeyboardInterrupt:
            console.print(Text("  Interrupted.", style="m.dim"))
            continue

        rewind_points.append(rewind_mod.Point(user_input, len(messages), len(session_changes)))
        # ── Where this turn runs: laptop or Kaggle (D-062) ─────────────────────────
        if remote_mod.active():  # E-331: an earlier start gave up, a later one connected: that failure is old news
            bsession.notes[:] = [n for n in bsession.notes if not n.startswith("Kaggle did not start")]
        for _note in bsession.notes:
            console.print(Text("  ✗ " + _note, style="m.err"))
        bsession.notes.clear()
        _hstate = health.check().state if (remote_mod.active() or bsession.kind == backend_mod.REMOTE) else "none"
        if bsession.kind == backend_mod.REMOTE and _hstate == "offline":  # must-have 13: not "Kaggle ended"
            _to_laptop(OFFLINE_KAGGLE)
        elif bsession.kind == backend_mod.REMOTE and _hstate != "up":
            _kaggle_ended("Kaggle ended (unused for 30 min, or its time was up)")
            typed_ahead = user_input
            console.print(Text("  not sent: your message is back in the box, enter sends it", style="m.faint"))
            continue
        if _hstate == "up":
            _want = backend_mod.route(session_mode, chat.role)
            if _want != bsession.kind:
                (_to_remote if _want == backend_mod.REMOTE else _to_laptop)(
                    backend_mod.why(_want, session_mode, chat.role))
        elif _hstate != "offline" and backend_mod.route(session_mode, chat.role) == backend_mod.REMOTE and not (
                architecture == "phased" and chat.role == "chat" and not force_kind):
            _maybe_offer_kaggle()  # phased chat: only after a turn that worked (below), never for talk (D-074)

        try:  # esc / ctrl+c between two parts of a workflow: the workflow ends, not the chat (E-317)
            from app.core import router as router_mod
            _jobs = [] if force_kind else router_mod.jobs(user_input)
            if len(_jobs) == 2:  # D-111 W5: two jobs in one message, in priority order (the fix first)
                console.print(Text("  Two jobs, in this order:\n" + "\n".join(
                    f"    {i}. {k.capitalize()}: {p}" for i, (k, p) in enumerate(_jobs, 1)), style="m.info"))
                chat.rec.write("jobs", jobs=[{"kind": k, "text": p[:200]} for k, p in _jobs])
                if not _debug_first(_jobs[0][1]):
                    console.print(Text("  the fix did not fit the Fix workflow; it goes with the change", style="m.faint"))
                _t_plan = time.monotonic()
                _plan_info = _plan_first(_jobs[1][1]) or {}
                chat.note_request(_jobs[1][1], "big", "plan_first", _plan_info.pop("outcome", "plan_cancelled"),
                                  seconds=time.monotonic() - _t_plan, via="jobs", **_plan_info)
                continue

            if request_kind == "big" and (force_kind or not one_codemitra or idea_yes):  # D-065 P4/P5: plan first
                _t_plan = time.monotonic()
                _plan_info = _plan_first(_plan_task(user_input, talked_first)) or {}
                chat.note_request(user_input, "big", "plan_first", _plan_info.pop("outcome", "plan_cancelled"),
                                  seconds=time.monotonic() - _t_plan, **_plan_info)
                continue

            from app.core import debug_flow as _dbg_mod
            if not force_kind and _dbg_mod.wants(user_input, request_kind) and _debug_first(user_input):
                continue  # D-100: a reported bug: reproduced, fixed and checked by the debug flow
        except KeyboardInterrupt:
            repair_history(messages)
            typed_ahead = typed.take_all()
            console.print(Text("\n  Interrupted.", style="m.dim"))
            continue

        _before_turn = len(messages)  # Stage 2.1: a turn handed to the planner is taken back out of the history
        messages.append(HumanMessage(content=user_input))

        console.print()
        turn_started = time.monotonic()
        ui.notify.working(console)

        try:
            # ── One turn of the core loop (M1 stage 2) ────────────────────────
            turn_in = turn_out = 0
            chat.mode = session_mode
            chat.request_kind, chat.path = request_kind, "loop"  # D-068: recorded with the turn
            if one_codemitra and chat.role == "chat" and not force_kind:  # D-071: the model decides
                _extra = "\n\n".join(x for x in (_fresh_notes(), threads_mod.relevant_text(user_input)) if x)
                _talk = None
                if bsession.kind == backend_mod.REMOTE and architecture == "phased":
                    _talk = _laptop_talk()  # D-074: talk on the laptop, the work on the remote GPU
                    if _talk and not backend_mod.talk_on_laptop(bsession.kind, architecture, ctx_used, _talk[1]):
                        _talk = None  # the conversation is bigger than the laptop's context: all on the remote
                if architecture == "phased":
                    turn = _turn_live(lambda: chat.phased(messages, notes=_extra, talk_llm=_talk[0] if _talk else None,
                                                          talk_ctx=_talk[1] if _talk else 0))
                    if turn.plan_goal:  # Stage 2.1 (SPEC_DRIVEN S0): plan it for real, Go runs the step runner
                        del messages[_before_turn:]  # _run_planned adds the request and what was built
                        _t_plan = time.monotonic()
                        _plan_info = _plan_first(_plan_task(user_input, talked_first)) or {}
                        _outcome = _plan_info.pop("outcome", "plan_cancelled")
                        if getattr(chat, "_trial_arm", "") == "change":  # D-111 W5: the change arm's outcome
                            router_mod.log_outcome(pathlib.Path(cfg["workspace"]), "tests_passed" if _outcome
                                                   in ("built", "tests_passed", "passed") else str(_outcome))
                            chat._trial_arm = ""
                        chat.note_request(user_input, "big", "plan_first", _outcome,
                                          seconds=time.monotonic() - _t_plan, via="decide", **_plan_info)
                        ui.notify.done(console, time.monotonic() - turn_started)
                        continue
                    if (chat.last_phase and bsession.kind != backend_mod.REMOTE
                            and backend_mod.route(session_mode, chat.role) == backend_mod.REMOTE):
                        _maybe_offer_kaggle()  # D-074: this turn did work, so Kaggle starts for the next ones
                else:
                    turn = _turn_live(lambda: chat.converse(messages, notes=_extra))
            elif request_kind in intent_mod.EVERYDAY:  # D-068 step 1: one call, no tools, thinking off
                turn = _turn_live(lambda: chat.reply(messages, request_kind, _reply_llm(), notes=_fresh_notes()))
            elif request_kind == "question" and chat.role == "chat":  # D-068 step 2: read only, 6 steps, an answer
                turn = _turn_live(lambda: chat.explain(messages, notes=_fresh_notes()))
            else:
                turn = _turn_live(lambda: chat.turn(messages))
            if chat.noticed:  # your edits since the last turn: recorded as corrections (self-improvement)
                console.print(Text(f"  ✎  noticed your change to {', '.join(chat.noticed[:3])}"
                                   f"{' …' if len(chat.noticed) > 3 else ''}: recorded as a correction of the turn before",
                                   style="m.faint"))
                chat.noticed.clear()
            reads.flush()
            turn_in, turn_out = turn.tokens_in, turn.tokens_out
            ctx_used = turn.ctx_used or ctx_used
            ai_reply = turn.text.strip()
            last_answer = ai_reply or last_answer
            if turn.journal:
                memory.record_last_change_set(cfg["workspace"], {"entries": turn.journal})
                session_changes.append(list(turn.journal))
            if turn.stopped and turn.stop_reason == "stopped by you (esc)":
                pass  # the stream said so already, under the partial answer
            elif turn.stopped and turn.stop_reason:
                console.print(ui.tool_line("Stopped", ok=False, detail=turn.stop_reason))
                if turn.give_up:  # E-324
                    console.print(ui.note_line("  your call: say what to try next · `/undo` takes these changes back · "
                                       "\"continue\" gives it another round", style="m.info"))
            elif not ai_reply:
                console.print(ui.tool_line("Empty reply", ok=False, detail="the model wrote no answer. Try again."))
            if getattr(chat, "last_evidence", ""):  # Stage 2.6: CodeMitra's own record of the change
                console.print(Markdown(chat.last_evidence))
            if getattr(turn, "unverified", None):  # E-110: a claim no tool result of this turn backs
                from app.core import grounding as grounding_mod
                if grounding_mod.only_a_look(turn.unverified):  # D-115: red is for "it works", "fixed", "tests pass"
                    console.print(Text("  –  not looked up in this turn: " + "; ".join(
                        f"“{c[:110]}{'…' if len(c) > 110 else ''}”" for c in turn.unverified[:2]), style="m.info"))
                else:
                    console.print(ui.tool_line("Unverified", ok=False, detail=grounding_mod.warning(turn.unverified)))
            if getattr(turn, "recalled", ""):  # E-226: said from an earlier session's summary, not checked again now
                console.print(Text("  ↺  " + turn.recalled, style="m.faint"))

            # ── Token bar ─────────────────────────────────────────────────────
            sess_in += turn_in; sess_out += turn_out
            if turn_in or turn_out:
                console.print(ui.turn_summary(
                    seconds=time.monotonic() - turn_started, steps=turn.steps,
                    files=len({e["path"] for e in turn.journal}), tests_run=turn.tests_run,
                    last_test_ok=turn.last_test_ok, stopped=turn.stopped, uncovered=turn.uncovered,
                    deleted=[pathlib.Path(e["path"]).name + ("/" if e.get("folder") else "")
                             for e in turn.journal if e.get("trash")]))
                ui_state.suggestion = ui.suggest.after_turn(
                    files_changed=len(turn.journal), tests_run=turn.tests_run, last_test_ok=turn.last_test_ok,
                    has_tests=(pathlib.Path(cfg["workspace"]) / "tests").is_dir()) if not turn.stopped else ""
            ui.notify.done(console, time.monotonic() - turn_started)
            if ai_reply:  # D-079: + / - now rates this answer; a rare hint after a turn that changed files
                ui_state.can_rate = True
                if turn.journal and chat.turn_no - _rate_hint["last"] >= RATE_HINT_EVERY:
                    _rate_hint["last"] = chat.turn_no
                    console.print(Text("  worked?  + yes  ·  - no  (then enter; or just keep typing)", style="m.faint"))
            last_test_summary = turn.last_test_summary or last_test_summary
            if turn.remote_gone:  # D-062 B3: the remote stopped in the middle of the turn
                if health.check().state == "offline":  # must-have 13: the internet went, not Kaggle
                    _to_laptop(OFFLINE_KAGGLE)
                    console.print(Text("  the turn stopped when the internet went; send it again to run it here",
                                       style="m.faint"))
                else:
                    _kaggle_ended("the Kaggle GPU stopped answering in the middle of the turn")
                typed_ahead = typed.take_all()  # nothing lined up is sent to the laptop by itself
                continue

            # ── Auto-compact ──────────────────────────────────────────────────
            if ctx_used >= auto_compact_threshold:  # D-107: ask to grow first, when a bigger context fits now
                grown = _offer_bigger_context(cfg, model, num_ctx)
                if grown:
                    num_ctx = grown  # this session only: not saved, the next start is back at the default
                    cfg.setdefault("_grown_ctx", {})[model] = grown  # a role switch keeps it (roles.context_for)
                    auto_compact_threshold = config.compact_threshold(cfg, num_ctx)
                    local_llm = get_local_llm(model, temperature, base_url=cfg.get("ollama_local_base_url"),
                                              num_ctx=num_ctx, num_gpu=num_gpu,
                                              reasoning=thinking_setting(cfg.get("thinking")))
                    review_llm = codegen_llm = local_llm
                    chat.llm, chat.num_ctx = local_llm, num_ctx
                    console.print(Text(f"  context: {num_ctx // 1024}K for this session · compacts at "
                                       f"{auto_compact_threshold:,} tokens · Ollama reloads the model on the next "
                                       "message", style="m.tool"))
            if ctx_used >= auto_compact_threshold:  # E-025: compare the real context size
                console.print(ui.tool_line("Compacting", detail="the context is 80% full; summarising older turns"))
                rewind_mod.forget_messages(rewind_points)
                messages = _compact(
                    local_llm,
                    messages,
                    system_prompt,
                    workspace=cfg["workspace"],
                    reason="auto",
                    total_tokens=ctx_used,
                    rec=chat.rec,
                )
                sess_in = sess_out = 0
                ctx_used = 0

            # ── Persist to memory ─────────────────────────────────────────
            if ai_reply:
                memory.append_activity(cfg["workspace"], user_input, ai_reply)
                memory.update_context(cfg["workspace"], user_input)

        except KeyboardInterrupt:
            _set_current_task("Ready")
            repair_history(messages)
            reads.flush()
            typed_ahead = typed.take_all()
            console.print(Text("\n  Interrupted.", style="m.dim"))
        except Exception as e:
            _set_current_task("Ready")
            repair_history(messages)
            reads.flush()
            typed_ahead = typed.take_all()
            _log_error(cfg["workspace"], e)
            try:  # crashes reach the store and the dashboard too (item 0)
                import traceback as _tb
                chat.rec.write("crash", turn=chat.turn_no, error=f"{type(e).__name__}: {e}"[:500],
                               trace="".join(_tb.format_exception(e)[-8:])[-3000:])
            except Exception:
                pass
            console.print(ui.tool_line("Error", ok=False,
                                       detail=f"{_friendly_error(e)} · details: .codemitra/errors.log"))


# ── Guided Builder (/create) ──────────────────────────────────────────────────


def _cmd_run(command: str, workspace: str | None = None, *, folded=None, rec=None, live: bool = False) -> None:
    """`! <command>`: run a command the user typed, in their shell, inside the workspace. W9: logged on `rec` (a
    `command` run with a `command` row: the command and its exit code)."""
    if not command:
        console.print("[m.dim]Usage: [m.info]! <command>[/m.info]  e.g. ! pytest -q[/m.dim]")
        return
    global _LAST_SHELL_COMMAND
    _LAST_SHELL_COMMAND = command
    console.print(ui.shell_start(command))
    from app.commands.run_new import shell_logged
    with ui.work.Working(console, ui.work.label_for("run_command", {"command": command}), watch=False) if live else \
            contextlib.nullcontext():  # D-116: the box stays; the keyboard is the command's
        result = shell_logged(rec, command, lambda c: shell_agent.execute(command=c, cwd=workspace, console=console,
                                                                           typed_by_user=True))
    console.print(ui.shell_done(result))
    if folded is not None:
        folded.remember(f"Output of {command}", result.output)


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
    try:
        if fails and FF.locate(ws, fails):
            console.print(Text("  → fix flow: the failing tests, the code they reach, fix, run again", style="m.faint"))
            res = FF.fix(task, ws, codegen_llm, first=first, on_event=EventPrinter(console), record_path=record)
            how = "fix flow"
        else:
            res = solve(task, ws, codegen_llm, on_event=EventPrinter(console), record_path=record)
            how = "loop"
    finally:  # E-343: stopped with esc or ctrl+c too: /undo takes back what it changed
        if journal:
            memory.record_last_change_set(workspace, {"entries": journal})
    status = "fixed" if res.status == "passed" else f"not fixed ({res.status})"
    return f"`{command}`: {status} ({how}). {res.summary}"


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
        console.print("[m.dim]Nothing to compact.[/m.dim]")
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

    with ui.work.Working(console, "Summarising the older turns"):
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


def _help_rows(commands) -> Table:
    table = Table.grid(padding=(0, 2))
    table.add_column(style="m.accent", no_wrap=True)
    table.add_column(style="m.dim")
    for cmd, desc in commands:
        table.add_row(Text(f"  {cmd}"), Text(desc))  # "/undo [all]" is not Rich markup (it was dropped)
    return table


def _help_groups() -> list[tuple[str, list[tuple[str, str]]]]:
    """Every command once, in the groups of _HELP_GROUPS; one that is in no group comes last, under "More"."""
    left, out = list(_COMMAND_HELP), []
    for title, words in _HELP_GROUPS:
        rows = [c for w in words for c in left if c[0].split()[0] == w]
        left = [c for c in left if c not in rows]
        out.append((title, rows))
    return out + ([("More", left)] if left else [])


def _print_help(extra_commands=None, show_all: bool = False):
    if show_all:
        for title, rows in _help_groups():
            console.print()
            console.print(Text(f"  {title}", style="m.tool"))
            console.print(_help_rows(rows))
    else:
        console.print()
        console.print(_help_rows([c for c in _COMMAND_HELP if c[0] in _HELP_TOP]))  # W7: the 12 most used first
        console.print(ui.note_line(f"  `/help all` shows all {len(_COMMAND_HELP)} commands · `! <command>` runs a shell command "
                           "· exit quits", style="m.faint"))
    _print_keys()


def _print_keys() -> None:
    console.print()
    console.print(Text("  Keys", style="m.tool"))
    console.print(_help_rows(_KEY_HELP))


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
from app.commands.git_cmds import (  # noqa: E402,F401
    _REVIEW_INCOMPLETE_PATTERNS, _REVIEW_RISK_PATTERNS, _append_review_risk_summary, _build_change_set_diff_reply,
    _build_change_set_review_input, _build_commit_readiness, _build_diff_reply, _build_git_review_input,
    _build_git_summary, _cmd_commit, _cmd_github, _cmd_review, _collect_review_risk_signals,
    _generate_commit_message, _get_review_material, _git_output, _is_git_repo, _parse_git_status_counts,
    _parse_review_target, _render_change_entry_diff, _truncate_diff,
)
from app.commands.status_model import (  # noqa: E402,F401
    _build_context_reply, _build_logs_reply, _build_mode_reply, _build_model_inventory_reply, _build_model_reply,
    _build_permissions_reply, _build_reasoning_reply, _build_resources_reply, _build_status_reply, _cmd_free,
    _fit_context, _handle_model_command, _offer_bigger_context, _pick_model, _print_memory_fit, _resolve_codegen_model, _startup_model,
)
from app.commands.approvals import (  # noqa: E402,F401
    _amend_command, _build_fix_usage,
    _choose_approval_option, _confirm_shell, _extract_command, _extract_fix_command,
    _print_approval_result, _shell_command_name,
)


if __name__ == "__main__":
    # `python -m app.main` runs this file as __main__; the commands registered on the importable app.main's `cli`
    from app.main import cli as _cli
    _cli()
