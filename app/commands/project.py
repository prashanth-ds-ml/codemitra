"""The project commands: init, status, config, models, test, mcp, skills, logs.

D-104 D2: moved from app/main.py without change. A name main still owns is used as `M.name`, so a patch
on `app.main` still reaches it."""
import sys
import typer
from app import config
from app import logs as app_logs
from app import mcp as mcp_registry
from app import skills as skills_registry
from app import ui

from app import main as M
from app.plural import counted


@M.cli.command("init")
@M.cli.command("/init", hidden=True)
def cmd_init():
    """Initialise CodeMitra in the current project directory."""
    M._run_init()


def _print_phase0_config(cwd: str | None = None) -> None:
    workspace = M._resolve_phase0_workspace(cwd)
    cfg = config.load(cwd=str(workspace))
    logger = app_logs.setup_logging(str(workspace))
    paths = config.get_config_paths(str(workspace))

    logger.info("config command workspace=%s", workspace)

    path_table = M.Table(title="Config Layers")
    path_table.add_column("Layer", style="cyan", no_wrap=True)
    path_table.add_column("Path", style="white")
    path_table.add_column("State", style="white")
    for layer in ("user", "project", "local", "rules"):
        path = paths[layer]
        path_table.add_row(layer, str(path), "present" if path.exists() else "missing")

    value_table = M.Table(title="Resolved Settings")
    value_table.add_column("Key", style="cyan", no_wrap=True)
    value_table.add_column("Value", style="white")
    for key in (
        "local_model",
        "codegen_model",
        "temperature",
        "session_mode",
        "work_mode",
        "num_ctx",
        "ollama_local_base_url",
    ):
        value = cfg.get(key, "")
        if value in ("", None):
            value = "(empty)"
        elif key == "ollama_local_base_url":  # E-228: a Kaggle remote's URL carries its token
            from app import remote
            value = remote.shown(str(value))
        value_table.add_row(key, str(value))

    M.console.print(path_table)
    M.console.print(value_table)


def _print_phase0_models(cwd: str | None = None, show_all: bool = False) -> None:
    workspace = M._resolve_phase0_workspace(cwd)
    cfg = config.load(cwd=str(workspace))
    logger = app_logs.setup_logging(str(workspace))
    ollama_ok, ollama_message = M.probe_ollama(cfg.get("ollama_local_base_url"))
    inventory = config.get_local_model_inventory(include_incompatible=show_all)

    logger.info("models command workspace=%s model_count=%s", workspace, len(inventory))

    if not inventory:
        M.console.print(ui.tool_line("Local models", ok=False, detail=ollama_message if not ollama_ok else "none installed (ollama pull qwen3.5:4b)"))
        return

    table = M.Table(title="Local Models" + ("" if show_all else " (compatible with CodeMitra)"))
    table.add_column("Model", style="cyan")
    table.add_column("Size", style="white")
    table.add_column("Placement", style="white")
    table.add_column("Recommended", style="white")
    if show_all:
        table.add_column("CodeMitra", style="white")
    for item in inventory:
        row = [item.name, item.size_text or "-", item.placement, "yes" if item.recommended else "no"]
        if show_all:
            problem = config.compatibility_problem(config.get_model_facts(item.name), item.name)
            row.append("ok" if problem is None else f"hidden: {problem}")
        table.add_row(*row)
    M.console.print(table)
    if not show_all:
        hidden = len(config.get_local_model_inventory(include_incompatible=True)) - len(inventory)
        if hidden:
            M.console.print(f"[m.dim]{counted(hidden, 'more installed model')} cannot run CodeMitra; `codemitra models --all` shows why.[/m.dim]")


def cmd_status(cwd: str | None = typer.Option(None, "--cwd", help="Start path for project root detection."),
               check: bool = typer.Option(False, "--check", help="Run every feature's criteria checks now (no model).")
               ) -> None:
    """Where the project's features stand (specs/, Stage 2.7), then the workspace and Ollama status."""
    from app.core import spec_status as ss_mod
    workspace = M._resolve_phase0_workspace(cwd)
    if check:
        n = ss_mod.check_now(workspace, on_feature=lambda fid, title: M.console.print(
            M.Text(f"  checking {fid} {title} …", style="m.faint")))
        M.console.print(M.Text(f"  checked {counted(n, 'feature')}", style="m.tool"))
    if (workspace / "specs").is_dir() or check:
        M.console.print(ss_mod.render(ss_mod.collect(workspace)), markup=False, highlight=False)
        M.console.print()
    M._print_phase0_status(cwd)


def cmd_config(cwd: str | None = typer.Option(None, "--cwd", help="Start path for project root detection.")) -> None:
    """Show resolved configuration layers."""
    _print_phase0_config(cwd)


def cmd_models(
    cwd: str | None = typer.Option(None, "--cwd", help="Start path for project root detection."),
    show_all: bool = typer.Option(False, "--all", help="Also list models CodeMitra cannot use, and why."),
) -> None:
    """List the local models CodeMitra can use (qwen3.5, 4B or larger; --all shows the others and why)."""
    _print_phase0_models(cwd, show_all=show_all)


def cmd_test(command: str = typer.Argument("pytest"), cwd: str | None = typer.Option(None, "--cwd", help="Start path for project root detection.")) -> None:
    """Run a test command in the workspace."""
    _cfg, workspace = M._phase5_workspace(cwd)
    output = M._cmd_test(command, workspace)
    if output:
        M._say(output)


def cmd_mcp(
    args: list[str] | None = typer.Argument(None, help="list | test <name> | tools <name> | on|off <name> | trust | import | call <server> <tool> {json}"),
    cwd: str | None = typer.Option(None, "--cwd", help="Start path for project root detection."),
) -> None:
    """List, test and manage MCP servers; add or remove one (`codemitra mcp add <name> -- <command> [args]`)."""
    cfg, workspace = M._phase5_workspace(cwd)
    words = list(args or [])
    if words and words[0].lower() in {"add", "remove", "rm"}:
        argv = _raw_tail_after("mcp") or words  # click drops `--`; the raw argv keeps it and Windows paths as typed
        reply = mcp_registry.handle_add_remove(
            workspace, argv, test=lambda name: mcp_registry.handle_command(workspace, f"test {name}"))
        M._say(reply)
        if reply.startswith("✗"):
            raise typer.Exit(1)
        return
    reply = M._build_mcp_reply(workspace, cfg, " ".join(words))
    M._say(reply)


def _raw_tail_after(command: str) -> list[str]:
    """The words typed after `codemitra <command>`, without --cwd (E-134: `mcp add x -- npx …` keeps its `--`)."""
    argv = sys.argv[1:]
    if command not in argv:
        return []
    tail = argv[argv.index(command) + 1:]
    out, skip = [], False
    for word in tail:
        if skip:
            skip = False
            continue
        if word == "--cwd" and "--" not in out:
            skip = True
            continue
        if word.startswith("--cwd=") and "--" not in out:
            continue
        out.append(word)
    return out


def cmd_logs(target: str = typer.Argument("summary"), cwd: str | None = typer.Option(None, "--cwd", help="Start path for project root detection.")) -> None:
    """Inspect saved `.codemitra` logs and traces."""
    _cfg, workspace = M._phase5_workspace(cwd)
    reply = M._build_logs_reply(workspace, target)
    M._say(reply)


M.cli.command("status")(cmd_status)


M.cli.command("/status", hidden=True)(cmd_status)


M.cli.command("config")(cmd_config)


M.cli.command("/config", hidden=True)(cmd_config)


M.cli.command("models")(cmd_models)


M.cli.command("/models", hidden=True)(cmd_models)


M.cli.command("test")(cmd_test)


M.cli.command("/test", hidden=True)(cmd_test)


M.cli.command("mcp", context_settings={"ignore_unknown_options": True})(cmd_mcp)


def cmd_skills(
    args: list[str] | None = typer.Argument(None, help="list | show <name> | add <folder or git URL> [name] "
                                            "[--project] [--replace] | remove <name> [--project] | import claude"),
    cwd: str | None = typer.Option(None, "--cwd", help="Start path for project root detection."),
) -> None:
    """List, add, remove and import skills (playbooks CodeMitra opens when a request matches)."""
    cfg, workspace = M._phase5_workspace(cwd)
    words = [a for a in (args or []) if a != "list"]
    found = skills_registry.discover(workspace, cfg.get("skill_dirs"))
    reply = M._build_skills_reply(found, "/skills " + " ".join(words), workspace=workspace)
    M._say(reply)
    if reply.startswith("✗"):
        raise typer.Exit(1)


M.cli.command("skills", context_settings={"ignore_unknown_options": True})(cmd_skills)


M.cli.command("/mcp", hidden=True, context_settings={"ignore_unknown_options": True})(cmd_mcp)


M.cli.command("logs")(cmd_logs)


M.cli.command("/logs", hidden=True)(cmd_logs)
