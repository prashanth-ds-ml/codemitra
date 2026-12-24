"""The chat's status, model and memory replies: /status, /context, /model, /mode, /think, /free, the model picker and the memory fit.

D-104 D2: moved from app/main.py without change. A name main still owns is used as `M.name`, so a patch
on `app.main` still reaches it."""
import pathlib
from app import config
from app import mcp as mcp_registry
from app import memory
from app import ui
from app.agents import session as session_agent
from app.agents import shell as shell_agent

from app import main as M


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
        f"- **Behavior:** {M._mode_summary(session_mode)}\n"
        f"- **Workspace:** `{cfg['workspace']}`\n"
        f"- **Current shell cwd:** `{shell_agent.get_cwd()}`\n"
        f"- **Additional allowed roots:** {roots_text}\n"
        f"- **Disabled file tools:** {tools_text}\n"
        f"- **Disabled shell commands:** {commands_text}\n"
        "- **Shell trust:** approved commands can be trusted per directory and then auto-approved on repeat.\n\n"
        "Use `/mode` to change the session behavior. Edit `codemitra.toml` to change allowed roots or disabled tools and commands."
    )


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
        f"- **Behavior:** {M._mode_summary(session_mode)}\n\n"
        "Modes: `ask` (approve each change), `auto-edit` (change files without asking), "
        "`plan` (read and plan only). Shift+tab cycles them."
    )


def _build_reasoning_reply(show_reasoning: bool) -> str:
    state = "shown" if show_reasoning else "hidden"
    return (
        "## Reasoning display\n\n"
        f"- **Current setting:** `{state}`\n"
        "- **Behavior:** raw `<think>` output stays hidden by default; a one-line 'thought for N s' shows instead."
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
    state = M._detect_project_state(
        workspace,
        has_memory=bool(memory.load_context(workspace)),
        has_plan=bool(memory.load_plan(workspace)),
    )
    session_meta = session_agent.ensure_session(workspace)
    shell_cwd = shell_agent.get_cwd()
    approval_mode = M._mode_summary(session_mode)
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
        f"- **Plan:** {M._summarize_plan_progress(workspace)}\n"
        f"- **Memory:** {'Loaded' if state['has_memory'] else 'Not loaded yet'}\n"
        f"- **Mode:** `{ui.mode_label(session_mode)}`\n"
        f"- **Reasoning display:** {'shown' if show_reasoning else 'hidden'}\n"
        f"- **Model:** `{model}`\n"
        f"- **MCP:** {mcp_summary}\n"
        f"- **Context settings:** `{num_ctx:,}` max · compact at `{auto_compact_threshold:,}`\n"
        f"- **Session usage:** {M._format_session_usage(total_tokens, auto_compact_threshold)}\n"
        f"- **Resources:** {' · '.join(resource_parts) if resource_parts else 'Unavailable'}\n"
        f"- **Behavior:** {approval_mode}\n"
        f"- **Git:** {M._build_git_summary(workspace)}\n"
        f"- **Commit readiness:** {M._build_commit_readiness(workspace)}\n"
        f"- **Last undoable change:** {M._describe_last_change(workspace)}"
    )


def _build_logs_reply(workspace: str, target: str = "summary") -> str:
    vault = pathlib.Path(workspace) / ".codemitra"
    if not vault.exists():
        return "No `.codemitra/` workspace logs exist yet. Run `/init` or start a session first."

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
    lines.append("Use `/logs <history|session|trace|decisions|errors|tasks|plan>` for one artifact.")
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
    lines.append("Use `/free` to close programs and make RAM room for the model.")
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
        lines.append("Use `/free` to close these and free memory.")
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
    M.console.print(M.Text(f"  {model} · {num_ctx // 1024}K · " + fit_mod.summary(before), style=style))
    if before.verdict == "remote":
        M.console.print(ui.note_line("    nothing to free here: `/kaggle stop` goes back to this machine", style="m.faint"))
        return
    programs, pre = fit_mod.free_choices(before, fit_mod.live_programs())
    unload = [m.split(" (")[0] for m in before.unload]
    options = [fit_mod.label(p) for p in programs] + [f"unload {m} from Ollama" for m in unload]
    pre = pre | {len(programs) + i for i in range(len(unload))}
    if not options:
        M.console.print(M.Text("    nothing big enough to close (CodeMitra's terminal, Ollama and Windows are never listed)",
                           style="m.faint"))
        return
    picked = tick(M.console, "Close which programs to make room? (CodeMitra's terminal, Ollama and Windows are never "
                           "listed)", options, pre)
    if not picked:
        if picked is not None:
            M.console.print(M.Text("    nothing ticked: nothing closed", style="m.faint"))
        return
    chosen = [programs[i] for i in picked if i < len(programs)]
    models = [unload[i - len(programs)] for i in picked if i >= len(programs)]
    if models:
        done = fit_mod.unload_models(models, base_url)
        M.console.print(M.Text(f"    unloaded from Ollama: {', '.join(done) or 'none (Ollama did not answer)'}",
                           style="m.tool"))
    if chosen:
        M.console.print(M.Text(f"    closing {', '.join(p.name for p in chosen)} (like clicking ✕, up to 10 s) …",
                           style="m.dim"))
        result = fit_mod.close_programs(chosen)
        still = [p for p in chosen if not result.get(p.name)]
        if still:
            names = ", ".join(p.name for p in still)
            answer = choose(M.console, f"{names} did not close (a save prompt or a hidden window?). Force it?",
                            [("no", "No, leave it open (finish its prompts yourself, then /free again)"),
                             ("yes", "Yes, force it now: unsaved work in it is lost")], default="no")
            if answer == "yes":
                result.update(fit_mod.close_programs(still, force=True, wait_s=5.0))
        closed = [n for n, ok in result.items() if ok]
        left = [n for n, ok in result.items() if not ok]
        M.console.print(M.Text("    " + (f"✓ closed {', '.join(closed)}" if closed else "nothing closed")
                           + (f" · still open: {', '.join(left)}" if left else ""),
                           style="m.ok" if closed else "m.info"))
    after = fit_mod.check(model, num_ctx, base_url=base_url)
    gained = (after.free_ram_gb or 0.0) - (before.free_ram_gb or 0.0)
    style = {"ok": "m.ok", "tight": "m.info", "no": "m.err"}.get(after.verdict, "m.faint")
    M.console.print(M.Text(f"  freed {max(gained, 0.0):.1f} GB · " + fit_mod.summary(after), style=style))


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


def _offer_bigger_context(cfg: dict, model: str, num_ctx: int, *, best=None, choose=None) -> int:
    """D-107: the chat is about to compact. If a bigger context fits free memory comfortably now, ask: grow to it for
    this chat, or compact as usual. Returns the new size (0 = compact). Never asks on Kaggle, with num_ctx set in
    codemitra.toml, or twice in one session (once asked, yes or no, it does not ask again; when nothing bigger fits
    comfortably it does not ask, and checks again at the next compaction)."""
    from app import fit as fit_mod
    from app.ui import menu
    if cfg.get("remote") or cfg.get("num_ctx") or cfg.get("_grow_asked"):
        return 0
    native = int((config.get_model_facts(model) or {}).get("context") or 0)
    if native <= num_ctx:
        return 0
    try:
        got = (best or fit_mod.best_context)(model, native,
                                             base_url=cfg.get("ollama_local_base_url") or "http://127.0.0.1:11434")
    except Exception:  # noqa: BLE001 - a failed check never stops the chat; it compacts as before
        return 0
    if not got or got[0] <= num_ctx or got[1].verdict != "ok":
        return 0  # nothing bigger fits comfortably now: compact, and ask again later in the chat
    size = got[0]
    cfg["_grow_asked"] = True
    answer = (choose or menu.choose)(
        M.console,
        f"This chat has used 80% of its {num_ctx // 1024}K context. {size // 1024}K fits the free memory now "
        f"({got[1].free_ram_gb} GB free). Grow?",
        [("grow", f"Grow to {size // 1024}K for this session (Ollama reloads the model once; replies get slower)"),
         ("compact", "No, summarise older turns as usual")],
        default="grow")
    return size if answer == "grow" else 0


def _print_memory_fit(model: str, num_ctx: int, base_url: str, quiet_ok: bool = False) -> None:
    """Startup line: can this machine run the model at this context, and what to close if not (D-040).
    `quiet_ok`: nothing is said when it fits (D-115, the start screen).
    Only warns; never blocks the start."""
    from app import fit as fit_mod
    try:
        fit = fit_mod.check(model, num_ctx, base_url=base_url)
    except Exception as exc:  # a failed check must not stop CodeMitra
        M.console.print(M.Text(f"  ? could not check memory: {exc}", style="m.faint"))
        return None
    if quiet_ok and fit.verdict == "ok":
        return fit
    style = {"ok": "m.ok", "tight": "m.info", "no": "m.err"}.get(fit.verdict, "m.faint")
    M.console.print(M.Text("  " + fit_mod.summary(fit), style=style))
    for line in fit_mod.advice(fit):
        M.console.print(M.Text("    " + line, style="m.dim"))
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
    M.console.print()
    M.console.print(ui.header.title_line())
    M.console.print()
    return _pick_model(cfg)


def _pick_model(cfg: dict) -> str:
    """Return the model to use: from config if set, otherwise prompt the user."""
    configured = cfg.get("local_model") or cfg.get("model")
    if configured:
        M.console.print(f"[m.faint]  · model from config: {configured}[/m.faint]")
        return configured

    while True:
        inventory = config.get_local_model_inventory()
        if not inventory:
            M.console.print(
                "[m.err]No compatible local Ollama models found. CodeMitra needs a chat model with tool calling, "
                "e.g. 'ollama pull qwen3.5:4b'.[/m.err]"
            )
            raise SystemExit(1)
        incompatible = len(config.get_local_model_inventory(include_incompatible=True)) - len(inventory)
        if incompatible > 0:
            M.console.print(ui.note_line(
                f"  {incompatible} other installed models hidden: CodeMitra runs on qwen3.5 4B (128K context) and 9B (256K). "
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

        M.console.print(M.Text("  Pick a model", style="m.tool"))
        M.console.print(ui.header.hardware_line(
            vram_gib=vram_gib,
            vram_free_gib=gpu_info.free_gib if gpu_info else None,
            ram_free_gib=free_ram_gib,
            ram_total_gib=total_ram_gib,
        ))
        if gpu_info is not None and budget_gib is not None and gpu_info.free_gib + 0.5 < budget_gib:
            M.console.print(M.Text("  GPU memory is partly in use by another program; larger models may spill to CPU.",
                               style="m.err"))
        if not recommended_models:
            M.console.print(M.Text("  No model fits the GPU right now, so all installed models are listed.", style="m.err"))
        M.console.print()
        M.console.print(ui.header.model_table(visible_models))
        if hidden_models:
            M.console.print(M.Text("\n  Too large for the GPU (slow): " + ", ".join(m.name for m in hidden_models),
                               style="m.faint"))
        M.console.print(M.Text("\n  number or name · rm <n> deletes a model · refresh reloads", style="m.faint"))

        choice = M.console.input("\n[m.accent]›[/m.accent] ").strip()
        if not choice:
            M.console.print("[m.dim]Pick a model name or number.[/m.dim]")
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
                    M.console.print("[m.dim]Invalid model number to remove.[/m.dim]")
                    continue
            elif target not in {model.name for model in inventory}:
                M.console.print("[m.dim]Unknown model name to remove.[/m.dim]")
                continue

            success, detail = config.remove_local_model(target)
            style = "green" if success else "red"
            M.console.print(f"[{style}]{detail}[/{style}]")
            continue

        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(visible_models):
                return visible_models[idx].name
        elif choice in {model.name for model in visible_models}:
            return choice
        elif choice in {model.name for model in hidden_models}:
            M.console.print("[m.err]  That model runs on CPU only (too large for GPU); expect slow replies.[/m.err]")
            return choice
        else:
            # Typing the exact name of a hidden model still works, with a warning.
            others = {m.name: m for m in config.get_local_model_inventory(include_incompatible=True)}
            if choice in others:
                problem = config.compatibility_problem(config.get_model_facts(choice), choice) or "untested with CodeMitra"
                M.console.print(f"[m.err]  {choice} is not a CodeMitra model ({problem}); it may fail at tool calls.[/m.err]")
                return choice
        M.console.print("[m.dim]Invalid choice, try again.[/m.dim]")


def _resolve_codegen_model(cfg: dict) -> str:
    """Return the cloud model to use for code generation when enabled."""
    return (cfg.get("codegen_model") or M._DEFAULT_CLOUD_CODEGEN_MODEL).strip()
