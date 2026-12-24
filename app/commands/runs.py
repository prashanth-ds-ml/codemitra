"""The run commands: solve, night, remote, kaggle, harness, report, trace.

D-104 D2: moved from app/main.py without change. A name main still owns is used as `M.name`, so a patch
on `app.main` still reaches it."""
import json
import pathlib
import sys
import typer
from app import config

from app import main as M
from app.plural import counted


def cmd_solve(
    task: str = typer.Argument("", help="What to do. Leave empty with --plan."),
    test: str = typer.Option("python -m pytest -q", "--test", help="Command that decides when the task is done."),
    plan: str = typer.Option("", "--plan", help="A plan file: do its tasks one at a time (plan, implement, test, fix)."),
    workspace: str = typer.Option(".", "--workspace", "-w", help="Project folder."),
    model: str = typer.Option("", "--model", help="Local model (default: the last one used, else qwen3.5:4b)."),
    max_steps: int = typer.Option(0, "--max-steps", help="Model calls per task before stopping (0 = the harness "
                                  "setting, 20 by default)."),
    as_json: bool = typer.Option(False, "--json", help="Print a JSON result instead of progress."),
    write_tests: bool = typer.Option(False, "--write-tests", help="Let CodeMitra write tests/ (tests-first plans)."),
    resume: bool = typer.Option(False, "--resume", help="With --plan: continue a stopped run from its next "
                                "task (a checkpoint is kept after every task)."),
    flow: bool = typer.Option(False, "--flow", help="Fixed steps instead of the tool loop (D-096): a failing "
                              "test -> the code its traceback leads to is fixed and the tests rerun, up to 4 tries; "
                              "a one-file task -> tests that quote the task, then the whole file."),
    loop: bool = typer.Option(False, "--loop", help="The tool loop even when a fix task has a failing test (by "
                              "default that goes to the fix flow, D-103)."),
) -> None:
    """Work on a task until its tests pass (the core loop, M1). Exit 0 = tests pass."""
    from app.core.cli import cmd_solve as _solve

    raise typer.Exit(_solve(task, test=test, plan=plan, workspace=workspace, model=model,
                            max_steps=max_steps or None, as_json=as_json, write_tests=write_tests,
                            resume=resume, flow=flow, loop=loop))


def cmd_night(
    plan: str = typer.Argument("plan.md", help="The plan file (tasks with 'Done when' tests)."),
    workspace: str = typer.Option(".", "--workspace", "-w", help="Project folder."),
    hours: float = typer.Option(4.0, "--hours", help="Stop after this many hours."),
    model: str = typer.Option("", "--model", help="Model (default: the builder role)."),
    read_only_tests: bool = typer.Option(False, "--read-only-tests", help="CodeMitra may not write tests/."),
) -> None:
    """Build a plan unattended (overnight): keeps Windows awake, stops at the time limit, writes NIGHT_REPORT.md."""
    from app.core import night

    raise typer.Exit(night.run(plan, workspace=workspace, hours=hours, model=model,
                               write_tests=not read_only_tests, echo=lambda s: M.console.print(s)))


M.cli.command("night")(cmd_night)


def cmd_remote(
    action: str = typer.Argument("status", help="status | set <url> | off"),
    url: str = typer.Argument("", help="For set: the URL the Kaggle notebook printed (it holds the token)."),
    ctx: int = typer.Option(262_144, "--ctx", help="Context to run at on the remote (default 256K)."),
    name: str = typer.Option("kaggle", "--name", help="A short name for records and the header."),
) -> None:
    """Run the model on a remote Ollama (a Kaggle GPU, see remote/kaggle/README.md) instead of this machine (D-060)."""
    from app import remote

    if action == "set":
        if not url:
            M.console.print("Usage: codemitra remote set <url from the notebook> [--ctx 262144]")
            raise typer.Exit(2)
        target = remote.clean_url(url)
        models, err = remote.probe(target)
        if err:
            M.console.print(f"✗ cannot reach {remote.shown(target)}: {err}\n  Is the notebook still running? Copy the "
                          "whole line it printed (the token is part of the URL).")
            raise typer.Exit(1)
        data = remote.set_remote(target, ctx, name)
        names = ", ".join(str(m.get("name")) for m in models) or "none yet"
        M.console.print(f"☁  remote set: {name} · {remote.shown(data['url'])} · {ctx // 1024}K context · models: {names}\n"
                      "  Start (or restart) CodeMitra: every model call now goes there. `codemitra remote off` to go back.")
        return
    if action == "off":
        M.console.print("✓ back to this machine's Ollama" if remote.clear() else "No remote was set.")
        return
    r = remote.active()
    if not r:
        M.console.print("No remote: CodeMitra uses this machine's Ollama. `codemitra remote set <url>` uses a Kaggle GPU.")
        return
    models, err = remote.probe(r["url"], timeout=10)
    state = f"✗ not reachable ({err})" if err else "✓ reachable · models: " + (
        ", ".join(str(m.get("name")) for m in models) or "none")
    M.console.print(f"☁  {r.get('name')} · {remote.shown(r['url'])} · {int(r.get('num_ctx') or 0) // 1024}K · {state}")


M.cli.command("remote")(cmd_remote)


def _kaggle_model() -> str:
    from app.core import roles
    return roles.resolve("chat", config.load())[0]


def cmd_kaggle(
    action: str = typer.Argument("status", help="setup [token|path] | check | start | stop | status | "
                                                "use <now|when-needed|never>"),
    path: str = typer.Argument("", help="For setup: the downloaded kaggle.json (default: look in Downloads)."),
    model: str = typer.Option("", "--model", help="Model to run there (default: your chat model)."),
    ctx: int = typer.Option(262_144, "--ctx", help="Context (default 256K, the model's maximum)."),
    idle: int = typer.Option(30, "--idle", help="Stop by itself after this many minutes unused."),
    hours: float = typer.Option(11.5, "--hours", help="Hard time limit for the run."),
) -> None:
    """Use your Kaggle GPU hours from CodeMitra: start a private GPU notebook, stop it, see hours left (D-061)."""
    from app import kaggle

    def walk() -> bool:  # I-34: the setup checklist, the first open step guided (asks only in a terminal)
        if sys.stdin.isatty():
            import webbrowser
            return kaggle.guide(echo=M.console.print, ask=lambda q: M.console.input(q), open_url=webbrowser.open)
        steps = kaggle.checklist(probe=True, echo=M.console.print)
        for line in kaggle.render(steps):
            M.console.print(line)
        return kaggle.first_open(steps) is None

    try:
        if action == "setup":
            if not kaggle.setup(path, echo=M.console.print, next_hint=False):
                raise typer.Exit(1)
            if not walk():
                raise typer.Exit(1)
        elif action == "check":
            if not walk():
                raise typer.Exit(1)
        elif action == "use":  # D-064: when CodeMitra uses Kaggle
            from app import backend
            if path not in backend.USE_VALUES:
                M.console.print("Usage: codemitra kaggle use now|when-needed|never")
                raise typer.Exit(2)
            backend.save_prefs(kaggle_use=path, onboarded=True)
            M.console.print(f"☁  Kaggle {backend.USE_TEXT[path]}")
        elif action == "start":
            try:
                kaggle.start(model or _kaggle_model(), ctx, idle_min=idle, max_hours=hours, echo=M.console.print)
            except kaggle.NoInternet as exc:  # I-34: walk through the fix, then start again
                M.console.print(f"✗ {exc}")
                if not (sys.stdin.isatty() and walk()):
                    raise typer.Exit(1)
                kaggle.start(model or _kaggle_model(), ctx, idle_min=idle, max_hours=hours, echo=M.console.print)
            M.console.print("  Start CodeMitra (or restart it): it now runs on Kaggle. `codemitra kaggle stop` when done.")
        elif action == "stop":
            kaggle.stop(echo=M.console.print)
        else:
            from app import backend
            use = backend.kaggle_use()
            M.console.print(f"Setting: {use or 'not decided yet'} ({backend.USE_TEXT.get(use, 'asked at the next start')})")
            kaggle.status(echo=M.console.print)
    except kaggle.KaggleError as exc:
        M.console.print(f"✗ {exc}")
        raise typer.Exit(1)


M.cli.command("kaggle")(cmd_kaggle)


M.cli.command("solve")(cmd_solve)


def cmd_harness(
    action: str = typer.Argument("show", help="show | revert"),
    version: int = typer.Argument(0, help="With revert: the version to go back to."),
) -> None:
    """Show what CodeMitra has learned (rules, tool texts, limits) and its history; revert to an earlier version."""
    from app.core import harness as H

    active = H.active_path()
    history = sorted((active.parent / "harness" / "history").glob("*-v*.toml"))
    if action == "revert":
        match = [p for p in history if p.stem.endswith(f"-v{version}")]
        if not match and version != 0:
            M.console.print(f"[m.err]No saved version {version}. `codemitra harness` lists them.[/m.err]")
            raise typer.Exit(1)
        # E-210: v0 (nothing learned) is never written to history, but it is the undo after the first kept rule
        old = H.load(match[-1]) if match else H.Harness()
        current = H.load()
        old.version = current.version  # save() makes it the next version number
        H.save(old, f"revert to v{version}")
        from app.core import signal_review as SR
        back = SR.reopen_after(version)  # D-098: their evidence can teach a better rule
        M.console.print(f"Reverted to the rules of v{version} (saved as v{current.version + 1})."
                      + (f" {counted(back, 'signal')} the removed rules learned from are learnable again." if back else ""))
        return
    h = H.load()
    M.console.print(M.Text(f"Harness v{h.version} · {h.source}", style="m.tool"))
    if h.note:
        M.console.print(M.Text(f"  why: {h.note}", style="m.dim"))
    M.console.print(M.Text("  rules:" + ("" if h.rules else " none yet"), style="m.dim"))
    from app.core import improve_chat as IC
    stats = IC.rule_stats()
    for r in h.rules:
        s = stats.get(r)
        counts = f"  (helped {s.get('helpful', 0)} · hurt {s.get('harmful', 0)})" if s else ""
        M.console.print(M.Text(f"    - {r}{counts}", style="m.text"))
    for name, desc in h.tools.items():
        M.console.print(M.Text(f"  tool {name}: {desc}", style="m.text"))
    M.console.print(M.Text("  limits: " + ", ".join(f"{k}={v}" for k, v in h.limits.items()), style="m.dim"))
    if history:
        M.console.print(M.Text("  history:", style="m.dim"))
        for p in history[-10:]:
            note = H.load(p).note
            M.console.print(M.Text(f"    {p.stem}  {note}", style="m.faint"))


M.cli.command("harness")(cmd_harness)


def cmd_report(
    html_page: bool = typer.Option(False, "--html", help="Also write the dashboard page and print its path."),
    as_json: bool = typer.Option(False, "--json", help="Print the report as JSON."),
    export_training: str = typer.Option("", "--export-training",
                                        help="Write the usable turns (tests passed, all CodeMitra) to this JSONL file."),
) -> None:
    """What goes wrong in recorded runs (patterns with counts), and a local dashboard page with --html."""
    from app.core import analyze as A
    from app.core import dashboard as D

    if export_training:
        from app.core import insights as I
        n = I.export_training(D.run_files(), pathlib.Path(export_training))
        M.console.print(M.Text(f"{n} usable turns written to {export_training} (local file, nothing sent)", style="m.tool"))
        return
    if html_page:
        out, rep = D.build()
    else:
        rep = A.analyze(D.run_files())
    if as_json:
        print(json.dumps(rep.to_json(), indent=2))
    else:
        M.console.print(M.Text(A.format_report(rep), style="m.text"))
    if html_page:
        M.console.print(M.Text(f"dashboard: {out}", style="m.tool"))


M.cli.command("report")(cmd_report)


def cmd_trace(
    action: str = typer.Argument("last", help="last | check | replay"),
    paths: list[str] = typer.Argument(None, help="Records or folders (default: last: this project; check: the store; "
                                                 "replay: one record file)."),
    as_json: bool = typer.Option(False, "--json", help="check: print the audit as JSON."),
    turn: int = typer.Option(0, "--turn", help="replay: which turn of the record (1 = first; default: the last)."),
    folder: str = typer.Option("", "--folder", help="replay: the folder to check against the turn's start files."),
    ctx: int = typer.Option(32768, "--ctx", help="replay: context for the model (the recorded one if smaller)."),
) -> None:
    """Stage 1: what the logs can answer. `last`: the 8 questions for the latest turn here; `check`: the audit of every
    recorded turn (how many turns each question can be answered for); `replay`: check a folder against a turn's start
    files and send its first model call again (same messages and tools, temperature 0)."""
    from app.core import store
    from app.core import trace_check as TC

    if action == "replay":
        from app.core import replay as R
        if not paths or not pathlib.Path(paths[0]).is_file():
            M.console.print(M.Text("trace replay <record file> [--turn N] [--folder F]", style="m.err"))
            raise typer.Exit(2)
        found = TC.turns(pathlib.Path(paths[0]))
        if not found or not (0 <= turn <= len(found)):
            M.console.print(M.Text(f"No turn {turn} in that record ({len(found)} turns).", style="m.err"))
            raise typer.Exit(1)
        t = found[turn - 1] if turn else found[-1]
        M.console.print(M.Text(TC.format_turn(t), style="m.text"))
        if "files" in t.start and folder:
            chk = R.start_check(t.start["files"], folder)
            M.console.print(M.Text(f"start files: {len(chk['same'])} same, {len(chk['differ'])} differ, "
                               f"{len(chk['missing'])} missing, {len(chk['extra'])} extra"
                               + (f" (differ: {', '.join(chk['differ'][:5])})" if chk["differ"] else ""), style="m.tool"))
        call = R.first_call(paths[0], t)
        if call is None:
            M.console.print(M.Text("This turn's first model call is not in the trace: it cannot be replayed.", style="m.err"))
            raise typer.Exit(1)
        from app.llm import get_local_llm
        llm = get_local_llm(str(call.get("model") or ""), temperature=0,
                            num_ctx=min(ctx, int(call.get("num_ctx") or ctx)))
        out = R.replay_first(paths[0], t, llm)
        M.console.print(M.Text(f"recorded first call: {out.get('recorded')}\nreplayed first call: {out.get('replayed')}\n"
                           f"same call: {out.get('same')} · same tool: {out.get('same_tool')}", style="m.text"))
        return
    if action == "check":
        files = TC.chat_files([pathlib.Path(p) for p in paths] if paths else [store.runs_root()])
        rep = TC.check(files)
        print(json.dumps(rep.to_json(), indent=2)) if as_json else M.console.print(M.Text(TC.format_report(rep), style="m.text"))
        return
    if action == "last":
        files = TC.chat_files([pathlib.Path(p) for p in paths] if paths else [pathlib.Path.cwd() / ".codemitra" / "runs"])
        found = [t for f in files for t in TC.turns(f)]
        if not found:
            M.console.print(M.Text("No recorded chat turn here.", style="m.err"))
            raise typer.Exit(1)
        last = max(found, key=lambda t: float(t.start.get("t") or 0))
        M.console.print(M.Text(TC.format_turn(last), style="m.text"))
        return
    M.console.print(M.Text("trace: last | check", style="m.err"))
    raise typer.Exit(2)


M.cli.command("trace")(cmd_trace)
