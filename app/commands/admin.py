"""The install commands: share, setup, update.

D-104 D2: moved from app/main.py without change. A name main still owns is used as `M.name`, so a patch
on `app.main` still reaches it."""
import typer

from app import main as M
from app.plural import counted
from app import ui


def cmd_share(
    setup: bool = typer.Option(False, "--setup", help="Once: your name, the logs repo, whether to ask at exit."),
    do_push: bool = typer.Option(False, "--push", help="Also commit + push to the logs repo with your git login."),
    pull_all: bool = typer.Option(False, "--pull", help="(Maintainer) bring everyone's shared sessions into the store."),
    every: bool = typer.Option(False, "--all", help="All sessions not shared yet (default: the newest one)."),
    yes: bool = typer.Option(False, "--yes", "-y", help="No question after the preview."),
    repo: str = typer.Option("", "--repo", help="The logs repo (default prashanth-ds-ml/codemitra-logs)."),
    name: str = typer.Option("", "--name", help="Your name in the logs repo (a folder people/<name>/)."),
    at_exit: str = typer.Option("", "--at-exit", help="ask | always | never: share each session when you exit."),
) -> None:
    """Share your sessions so CodeMitra learns from everyone's (D-081): light and scrubbed (your messages, its
    answers, which tools ran and failed, the labels; no file contents, no tokens, no paths), previewed first."""
    from app.core import dashboard as D
    from app.core import share as SH

    if setup:
        cur = SH.settings()
        new_repo = repo or cur.get("repo") or SH.DEFAULT_REPO
        new_name = name or cur.get("name") or typer.prompt("Your name in the logs repo", default=SH.friend_name())
        mode = at_exit or cur.get("at_exit") or typer.prompt("Share each session when you exit? ask / always / never",
                                                            default="ask")
        if mode not in SH.AT_EXIT:
            M.console.print(M.Text(f"--at-exit is one of {', '.join(SH.AT_EXIT)}", style="m.err"))
            raise typer.Exit(2)
        SH.save_settings(repo=new_repo, name=new_name, at_exit=mode)
        ok, err = SH.check_access(new_repo)
        M.console.print(M.Text(f"  ✓ sharing to {new_repo} as people/{SH.friend_name()}/ · at exit: {mode}", style="m.tool")
                      if ok else M.Text(f"  ✗ cannot reach {new_repo} yet: {err}\n  Ask Prashanth to add your GitHub "
                                      "account to it, then run `gh auth login` and `gh auth setup-git`.", style="m.err"))
        return
    if pull_all:
        n, msg = SH.pull(repo or None)
        M.console.print(ui.note_line(f"  {msg}" + ("  ·  `codemitra coach` reviews them" if n else ""), style="m.tool"))
        return
    todo = SH.unshared(D.run_files())
    if not todo:
        M.console.print(M.Text("  Nothing new to share: every session is shared already.", style="m.tool"))
        return
    chosen = todo if every else todo[:1]
    files = SH.export(chosen)
    for f in files:
        M.console.print(M.Text(SH.preview(f), style="m.text"))
    M.console.print(M.Text(f"  {counted(len(files), 'session')}, light and scrubbed: messages, answers, which tools ran, labels. "
                       "No file contents, tokens or paths.", style="m.faint"))
    where = (repo or SH.settings().get("repo") or SH.DEFAULT_REPO) if do_push else str(files[0].parent)
    if not yes and not typer.confirm(f"Share {'to ' + where if do_push else 'these (written to ' + where + ')'}?",
                                     default=True):
        M.console.print(M.Text("  Not shared.", style="m.faint"))
        return
    ok, msg, _ = SH.share(chosen, do_push=do_push)
    M.console.print(M.Text(("  ✓ " if ok else "  ✗ ") + msg, style="m.tool" if ok else "m.err"))


M.cli.command("share")(cmd_share)


def cmd_setup(
    auto: bool = typer.Option(False, "--yes", "-y", help="Take every default (installs Ollama and the model)."),
    model: str = typer.Option("", "--model", help="Use this model instead of the one picked for this machine."),
    kaggle: str = typer.Option("", "--kaggle", help="yes | no: set up the free Kaggle GPU without asking."),
    share: str = typer.Option("", "--share", help="yes | no: set up sharing without asking."),
) -> None:
    """Everything after `git clone` (D-083): Ollama, the model that fits this machine, the free Kaggle GPU, your name,
    sharing. Each step checks first, so running it again only does what is still missing."""
    from app import setup_wizard as W

    def flag(v: str) -> bool | None:
        return {"yes": True, "y": True, "no": False, "n": False}.get(v.lower()) if v else None

    io = W.IO(say=lambda t: M.console.print(M.Text(t, style="m.text")),
              ask=lambda q, d="": typer.prompt(q, default=d, show_default=bool(d)) if d else
              (typer.prompt(q, default="", show_default=False) or ""))
    M.console.print(M.Text("CodeMitra setup · each step checks first; run it again any time", style="m.tool"))
    results = W.run(io, auto=auto, model=model, kaggle=flag(kaggle), share=flag(share))
    M.console.print()
    M.console.print(M.Text(W.summary(results), style="m.text"))
    raise typer.Exit(0 if all(r.ok is not False for r in results if r.step in ("Ollama", "Model")) else 1)


M.cli.command("setup")(cmd_setup)


def cmd_update(
    check: str = typer.Option("", "--check", help="daily | never: the once-a-day check for a new release."),
) -> None:
    """Get the newest CodeMitra (D-084): `git pull` in the folder it was installed from, then what changed. Your own
    edits there are never overwritten."""
    from app import update as U

    if check:
        if check not in ("daily", "never"):
            M.console.print(M.Text("--check is daily or never", style="m.err"))
            raise typer.Exit(2)
        U.save_settings(check=check)
        M.console.print(M.Text(f"  ✓ new-release check: {check}", style="m.tool"))
        return
    M.console.print(M.Text(f"  pulling the newest CodeMitra into {U.SOURCE} …", style="m.faint"))
    ok, msg = U.update()
    head, _, notes = msg.partition("\n\n")
    M.console.print(M.Text(("  ✓ " if ok else "  ✗ ") + head, style="m.tool" if ok else "m.err"))
    if notes:
        M.console.print(M.Markdown(notes))
    raise typer.Exit(0 if ok else 1)


M.cli.command("update")(cmd_update)
