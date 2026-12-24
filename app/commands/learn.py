"""The measuring and learning commands: score, dashboard, improve, coach, cases, practice.

D-104 D2: moved from app/main.py without change. A name main still owns is used as `M.name`, so a patch
on `app.main` still reaches it."""
import json
import pathlib
import sys
import time
import typer
from app import config

from app import main as M
from app.plural import counted
from app import ui


def _score_model(model: str, remote: bool, ctx: int, arch: str, temperature: float | None = None):
    """The model a score run uses -> (llm, model name, num_ctx, backend). Shared by `codemitra score` and
    `codemitra improve --chat`, so the judge runs exactly as a score does."""
    from app.core import roles as roles_mod
    from app.core import score as S
    from app.llm import model_supports_thinking

    if arch not in S.ARCHITECTURES:
        M.console.print(M.Text(f"--arch is one of: {', '.join(S.ARCHITECTURES)}", style="m.err"))
        raise typer.Exit(2)
    cfg = config.load()
    model_name = model or roles_mod.chat_model(cfg)
    # config.load points everything at an active Kaggle remote; the score runs on this machine unless --remote
    # (E-082: the first "laptop" scores ran on the user's Kaggle session, at 256K)
    local = cfg.get("_local") or {}
    local_cfg = {**cfg, "num_ctx": local.get("num_ctx")} if "_local" in cfg else cfg
    base_url = (local.get("ollama_local_base_url") if "_local" in cfg else cfg.get("ollama_local_base_url")) \
        or "http://127.0.0.1:11434"
    num_ctx, backend = (ctx or roles_mod.context_for(model_name, local_cfg)), "laptop"
    if remote:
        from app import remote as remote_mod
        info = remote_mod.active()
        if not info:
            M.console.print(ui.note_line("no remote GPU in use: start one with `codemitra kaggle start`", style="m.err"))
            raise typer.Exit(1)
        base_url, num_ctx, backend = info["url"], int(info.get("num_ctx") or num_ctx), "remote"
    think = False if model_supports_thinking(model_name) else None
    kw = {} if temperature is None else {"temperature": temperature}  # the improve judge: 0 (must-have 7)
    llm = M.get_local_llm(model_name, base_url=base_url, num_ctx=num_ctx, reasoning=think, **kw)
    return llm, model_name, num_ctx, backend


def cmd_score(
    quick: bool = typer.Option(False, "--quick", help="Only sorting, writing, explain and ideas (a few minutes)."),
    only: str = typer.Option("", "--only", help="Categories (sorting,writing,explain,ideas,small,medium) and/or "
                             "case ids (W1_team_mail,T01,...), comma-separated."),
    model: str = typer.Option("", "--model", help="Model (default: your chat model)."),
    remote: bool = typer.Option(False, "--remote", help="Run on the remote GPU in use (Kaggle) instead of the laptop."),
    ctx: int = typer.Option(0, "--ctx", help="Context size for this run (0 = your setting). Both sides of an A/B "
                            "use the same; 32768 is the fastest on an 8 GB GPU."),
    arch: str = typer.Option("phased", "--arch", help="How CodeMitra handles a message: router (today's paths) or one "
                             "(one conversational loop, D-071)."),
    check: bool = typer.Option(False, "--validate", help="Only check the set: every reference passes, every start "
                               "state fails. No model."),
    show: bool = typer.Option(False, "--history", help="Show the last scores."),
    as_json: bool = typer.Option(False, "--json", help="Print the score row as JSON."),
) -> None:
    """The measuring set (D-068 step 3): run it and get one score; every run is kept in results/scores.jsonl."""
    from app.core import score as S

    if show:
        for row in S.history():
            M.console.print(M.Text(f"{row['date']}  v{row['mitra_version']} · harness {row['harness_version']} · "
                               f"{row['model'] or '-'} · {row['backend'] or '-'}   {S.summary(row['score'])}",
                               style="m.text"))
        return
    if check:
        problems = S.validate()
        for p in problems:
            M.console.print(M.Text("  ✗ " + p, style="m.err"))
        M.console.print(M.Text("the set is sound: every reference passes, every start state fails" if not problems
                           else f"{counted(len(problems), 'problem')}", style="m.tool" if not problems else "m.err"))
        raise typer.Exit(1 if problems else 0)
    parts = [x.strip() for x in only.split(",") if x.strip()]
    cats = tuple(c for c in S.CATEGORIES if c in parts) or (S.QUICK if quick else S.CATEGORIES)
    ids = {x for x in parts if x not in S.CATEGORIES} or None
    if ids and not [c for c in parts if c in S.CATEGORIES]:
        cats = S.CATEGORIES  # only case ids: look for them everywhere
    runner, model_name = None, ""
    if [c for c in cats if c != "sorting"]:
        from app.core import harness as harness_mod
        from app.core import store as store_mod

        llm, model_name, num_ctx, backend = _score_model(model, remote, ctx, arch)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        runner = S.Runner(llm=llm, harness=harness_mod.load(), num_ctx=num_ctx, backend=backend,
                          records=store_mod.root() / "score-runs" / stamp, arch=arch)
        M.console.print(M.Text(f"  scoring {', '.join(cats)} · {model_name} · {backend} · {num_ctx // 1024}K · {arch}",
                           style="m.tool"))

    def line(c) -> None:
        if as_json:
            return
        mark = "✓" if c.passed else "✗"
        detail = f"{c.seconds:.0f}s · {c.steps} steps" if c.category != "sorting" else ""
        if c.category == "sorting" and c.passed:
            return  # 40 green lines say nothing
        M.console.print(M.Text(f"  {mark} {c.category:8} {c.id:16} {detail}  {c.why}",
                           style="m.tool" if c.passed else "m.err"))

    before = [r for r in S.history(last=50) if r.get("categories") == list(cats) and r.get("model") == model_name
              and not r.get("only") and r.get("arch", "router") == arch]
    row = S.run(cats, runner=runner, model=model_name, cwd=pathlib.Path.cwd(), only=ids, on_case=line)
    if as_json:
        print(json.dumps(row, indent=2, ensure_ascii=False))
        return
    M.console.print(M.Text(f"\n  score: {S.summary(row['score'])}  ({row['seconds'] / 60:.1f} min)", style="m.accent.b"))
    if before and not ids:
        M.console.print(M.Text(f"  before ({before[-1]['date']}, v{before[-1]['mitra_version']}): "
                           f"{S.summary(before[-1]['score'])}", style="m.faint"))
    M.console.print(M.Text(f"  kept in {S.RESULTS}" + (f" · records: {row['records']}" if row["records"] else ""),
                       style="m.faint"))


M.cli.command("score")(cmd_score)


def cmd_dashboard(
    port: int = typer.Option(8765, "--port", help="Port on 127.0.0.1."),
    no_open: bool = typer.Option(False, "--no-open", help="Do not open the browser."),
) -> None:
    """The dashboard on localhost (127.0.0.1 only, read-only): sessions, tools, improvement, training data."""
    from app.core import server as S

    if S.running(port):
        M.console.print(M.Text(f"Already running: http://127.0.0.1:{port}/", style="m.tool"))
        if not no_open:
            import webbrowser
            webbrowser.open(f"http://127.0.0.1:{port}/")
        return
    try:
        srv = S.make_server(port)
    except OSError as exc:
        M.console.print(f"[m.err]Port {port} is in use ({exc}). Try --port 8766.[/m.err]")
        raise typer.Exit(1)
    M.console.print(M.Text("Building the page from the store ...", style="m.dim"))
    srv.pages.get()
    url = f"http://127.0.0.1:{port}/"
    M.console.print(M.Text(f"✻ CodeMitra dashboard: {url}  (Refresh button on the page · ctrl+c stops)", style="m.tool"))
    if not no_open:
        import webbrowser
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        M.console.print(M.Text("dashboard stopped", style="m.dim"))


M.cli.command("dashboard")(cmd_dashboard)


def cmd_improve(
    action: str = typer.Argument("", help="summary: the top problems counted from the run logs · rounds: every "
                                 "improvement round, kept or dropped (also writes results/improvement.csv)."),
    model: str = typer.Option("", "--model", help="Builder model for the benchmark (default: the last one used)."),
    proposer: str = typer.Option("", "--proposer", help="Model that proposes the change (default: the 9B if installed)."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Only show the proposal; no benchmark, nothing saved."),
    tasks: str = typer.Option("", "--tasks", help="Comma-separated tune task ids (default: the whole tune half)."),
    max_steps: int = typer.Option(30, "--max-steps", help="Model calls per benchmark task."),
    force: bool = typer.Option(False, "--force", help="Run even if the free-RAM check fails."),
    chat: bool = typer.Option(False, "--chat", help="Learn a conversation rule from failed score cases and your "
                              "/bad and rephrase signals; `codemitra score` (behaviour, writing, explain, ideas) decides."),
    rounds: int = typer.Option(1, "--rounds", help="With --chat: rounds in a row (~20 min each on the laptop)."),
    min_gain: int = typer.Option(0, "--min-gain", help="With --chat: targeted cases the rule must fix reliably (0 = the default, 1)."),
    arch: str = typer.Option("phased", "--arch", help="With --chat: the architecture scored (as `codemitra score`)."),
    remote: bool = typer.Option(False, "--remote", help="With --chat: run on the remote GPU in use (Kaggle)."),
    ctx: int = typer.Option(0, "--ctx", help="With --chat: context size (0 = your setting)."),
    review: bool = typer.Option(False, "--review", help="With --chat: only review the new signals (learn / bug / "
                                "skip); no model, no round (D-098)."),
) -> None:
    """Self-improve: a local model proposes one settings change; the benchmark (or with --chat, the score) decides."""
    if action == "summary":
        _show_summary()
        return
    if action == "rounds":
        _show_rounds()
        return
    if action:
        raise typer.BadParameter("action: summary or rounds (or none)")
    if sys.stdin.isatty() and not review:  # W8: the lessons waiting first, then the summary when one is due
        _review_lessons()
        _offer_summary()
    if chat:
        if review:
            _review_signals()
            return
        _improve_chat(model, arch, remote, ctx, rounds, min_gain, dry_run)
        return
    import json as _json
    import urllib.request

    import psutil

    from app import config as cfg_mod
    from app.core import analyze as A
    from app.core import dashboard as D
    from app.core import harness as H
    from app.core import improve as I
    from app.llm import get_local_llm, thinking_setting

    cfg = cfg_mod.load()
    builder_name = model or cfg.get("local_model") or cfg_mod.load_last_model() or "qwen3.5:4b"
    inventory = {m.name: (m.size_gib or 0.0) for m in cfg_mod.get_local_model_inventory()}
    proposer_name = proposer or next((m for m in ("qwen3.5:9b", "qwen3.5:latest") if m in inventory), builder_name)
    try:
        with urllib.request.urlopen("http://localhost:11434/api/ps", timeout=10) as r:
            loaded = [m.get("name", "") for m in _json.loads(r.read()).get("models", [])]
    except (OSError, ValueError):
        loaded = []
    problems = I.machine_problems([proposer_name] if dry_run else [proposer_name, builder_name], sizes=inventory,
                                  loaded=loaded, free_gb=psutil.virtual_memory().available / 2**30)
    if problems and not force:
        for p in problems:
            M.console.print(f"[m.err]✗ {p}[/m.err]")
        M.console.print(M.Text("Nothing was run. --force runs anyway.", style="m.dim"))
        raise typer.Exit(1)
    files = D.run_files()
    version = H.load().version
    rep = A.analyze(files, harness_version=version)  # problems left with the current settings
    if not rep.files:
        M.console.print(M.Text(f"No records made with harness v{version} yet: using all {len(files)} record files.",
                           style="m.dim"))
        rep = A.analyze(files)
    num_ctx = int(cfg.get("num_ctx") or 0) or cfg_mod.context_for_model(builder_name)
    proposer_llm = get_local_llm(proposer_name, num_ctx=32768, reasoning=False)
    builder_llm = get_local_llm(builder_name, num_ctx=num_ctx, reasoning=thinking_setting(cfg.get("thinking")))
    bench = I.load_bench()
    chosen = None
    if tasks:
        wanted = {t.strip().upper() for t in tasks.split(",") if t.strip()}
        chosen = [t for t in bench.load_tasks() if t.split == "tune" and t.id.upper() in wanted]
        if not chosen:
            M.console.print("[m.err]None of those are tune tasks (`python bench/benchlib.py list`).[/m.err]")
            raise typer.Exit(1)
    entry = I.improve(rep, proposer=proposer_llm, builder=builder_llm, builder_name=builder_name,
                      proposer_name=proposer_name, dry_run=dry_run, tasks=chosen, bench=bench, num_ctx=num_ctx,
                      max_steps=max_steps, say=lambda t: M.console.print(M.Text(t, style="m.text")))
    if entry.get("result") in ("kept", "dropped"):
        from app.core import improve_rounds as R
        try:
            R.write_csv()  # W8: results/improvement.csv
        except OSError:
            pass
    raise typer.Exit(0 if entry.get("result") in ("kept", "dropped", "dry_run", "skipped") else 1)


def _review_signals(files=None, ask=None) -> dict:
    """D-098: you mark each new signal learn / bug / skip before CodeMitra may learn from it. Only "learn" becomes
    evidence; "bug" is CodeMitra's code (fixed in code, never learned from); quit leaves the rest for next time.
    Returns how many got each answer. `ask(prompt, default)` is for tests; default: typer.prompt."""
    from app.core import dashboard as D
    from app.core import signal_review as SR

    files = D.run_files() if files is None else files
    ask = ask or (lambda q, d: typer.prompt(q, default=d))
    new = SR.unreviewed(files)
    done = {"learn": 0, "bug": 0, "skip": 0, "left": 0}
    if not new:
        M.console.print(M.Text("  no new signals to review", style="m.faint"))
        return done
    M.console.print(M.Text(f"  {counted(len(new), 'new signal')} to review, newest first. learn = a manner a rule can fix · "
                       "bug = CodeMitra's code (fixed in code, never learned from) · skip = not a real problem · "
                       "quit = the rest wait", style="m.tool"))
    words = {"l": "learn", "b": "bug", "s": "skip", "q": "quit"}
    for i, c in enumerate(new, 1):
        M.console.print(M.Text(f"\n── {i}/{len(new)} " + SR.describe(c), style="m.text"))
        while True:
            said = str(ask("learn / bug / skip / quit", SR.suggest(c)) or "").strip().lower()[:1]
            if said in words:
                break
        if words[said] == "quit":
            done["left"] = len(new) - i + 1
            break
        SR.mark([c["key"]], words[said], signal=c["signal"], you=c["you"][:120])
        done[words[said]] += 1
    M.console.print(M.Text(f"\n  reviewed: {done['learn']} learn · {done['bug']} bug · {done['skip']} skip"
                       + (f" · {done['left']} left for next time" if done["left"] else ""), style="m.tool"))
    if done["bug"]:
        M.console.print(ui.note_line("  the bug ones are work for a code fix (a Claude Code session or `codemitra coach`), "
                           f"never for a rule: {SR.state_path()}", style="m.faint"))
    return done


def _review_lessons(ask=None) -> dict:
    """W8 (D-098): each CodeMitra lesson waiting (fix_memory.pending_lessons) shown one by one: approve / reject /
    skip / quit. Approved lessons go into the prompt (harness.apply_prompt, the newest 2). `ask` is for tests."""
    from app.core import fix_memory as FM

    ask = ask or (lambda q, d: typer.prompt(q, default=d))
    pending = FM.pending_lessons()
    done = {"approved": 0, "rejected": 0, "skipped": 0}
    if not pending:
        return done
    M.console.print(M.Text(f"  {counted(len(pending), 'lesson')} to review. approve = the model sees it in every "
                       "chat · reject = never · skip = later · quit = the rest wait", style="m.tool"))
    index = 0  # review_lesson counts among the pending ones: an approved or rejected one leaves the list
    for i, row in enumerate(pending, 1):
        M.console.print(M.Text(f"\n── {i}/{len(pending)} {row.get('lesson', '')}", style="m.text"))
        if row.get("evidence"):
            M.console.print(M.Text(f"  evidence: {row['evidence']}" + (f" ({row['project']})" if row.get("project")
                                                                        else ""), style="m.faint"))
        while True:
            said = str(ask("approve / reject / skip / quit", "skip") or "").strip().lower()[:1]
            if said in ("a", "r", "s", "q"):
                break
        if said == "q":
            break
        if said == "s":
            done["skipped"] += 1
            index += 1
            continue
        FM.review_lesson(index, "approved" if said == "a" else "rejected")
        done["approved" if said == "a" else "rejected"] += 1
    M.console.print(M.Text(f"  lessons: {done['approved']} approved · {done['rejected']} rejected · "
                       f"{done['skipped']} skipped", style="m.tool"))
    return done


def _show_summary(files=None) -> list:
    """`codemitra improve summary`: the top problems counted from the run logs (improve_summary); marks it shown."""
    from app.core import improve_summary as IS

    summ = IS.summarize(files)
    M.console.print(M.Text(f"  top problems in the run logs ({summ.rows} rows):", style="m.accent.b"))
    for ln in summ.lines():
        M.console.print(M.Text("  " + ln, style="m.text"))
    IS.mark_shown()
    return summ.problems


def _offer_summary(files=None) -> None:
    from app.core import improve_summary as IS

    try:
        why = IS.due(files)
    except Exception:  # noqa: BLE001 - an offer never blocks the round
        return
    if why:
        M.console.print(M.Text(f"  a summary is due ({why}):", style="m.tool"))
        _show_summary(files)


def _pick_problem(files=None, ask=None) -> str:
    """W8 step 3: you pick one problem from the summary for this round, or none (Enter)."""
    from app.core import improve_summary as IS

    ask = ask or (lambda q, d: typer.prompt(q, default=d))
    probs = IS.summarize(files).problems
    if not probs:
        return ""
    M.console.print(M.Text("  problems to work on:", style="m.tool"))
    for i, pr in enumerate(probs, 1):
        M.console.print(M.Text(f"  {i}. {pr.text}: {pr.count}", style="m.text"))
    said = str(ask("pick one (number) or Enter for none", "") or "").strip()
    return probs[int(said) - 1].text if said.isdigit() and 1 <= int(said) <= len(probs) else ""


def _show_rounds(csv_path=None) -> None:
    """`codemitra improve rounds`: every round, kept or dropped, and results/improvement.csv for the README chart."""
    from app.core import improve_rounds as R

    for ln in R.lines():
        M.console.print(M.Text("  " + ln, style="m.text"))
    if R.rounds():
        M.console.print(M.Text(f"  chart data: {R.write_csv(csv_path)}", style="m.faint"))


def _improve_chat(model: str, arch: str, remote: bool, ctx: int, rounds: int, min_gain: int, dry_run: bool) -> None:
    """`codemitra improve --chat`: review the new signals (D-098), then rounds of propose a rule -> score both ->
    keep or drop (improve_chat.py). It learns only from the signals you marked learn."""
    problem = ""
    if sys.stdin.isatty():
        _review_signals()
        problem = _pick_problem()
    from app.core import dashboard as D
    from app.core import harness as H
    from app.core import improve_chat as IC
    from app.core import score as S
    from app.core.chat import CHAT_PROMPT, ONE_PROMPT, PHASED_PROMPT

    llm, model_name, num_ctx, backend = _score_model(model, remote, ctx, arch)  # the proposer
    judge = _score_model(model, remote, ctx, arch, temperature=IC.JUDGE_TEMPERATURE)[0]
    M.console.print(M.Text(f"  improve --chat · {model_name} · {backend} · {num_ctx // 1024}K · {arch} · "
                       f"{counted(rounds, 'round')}", style="m.tool"))

    def make_runner(h, records):
        return S.Runner(llm=judge, harness=h, num_ctx=num_ctx, backend=backend, records=records, arch=arch)

    def instructions(h):
        return H.apply_prompt({"one": ONE_PROMPT, "phased": PHASED_PROMPT}.get(arch, CHAT_PROMPT), h)

    row = IC.last_score_row(S.history(last=200), model=model_name, arch=arch)
    if row and row.get("harness_version") != H.load().version:
        row = None  # failures under other rules say little about these
    files = D.run_files()
    say = lambda t: M.console.print(M.Text(t, style="m.text"))  # noqa: E731
    results = []
    for n in range(1, max(1, rounds) + 1):
        if rounds > 1:
            M.console.print(M.Text(f"\n── round {n} of {rounds}", style="m.accent.b"))
        entry = IC.improve_chat(proposer=llm, make_runner=make_runner, model=model_name, arch=arch, score_row=row,
                                files=files, instructions=instructions, min_gain=min_gain or IC.MIN_GAIN,
                                dry_run=dry_run, cwd=pathlib.Path.cwd(), say=say, problem=problem)
        results.append(entry.get("result"))
        if entry.get("result") not in ("kept", "dropped"):
            break
        row = entry.get("next_row")
    kept = results.count("kept")
    M.console.print(M.Text(f"\n  {counted(kept, 'rule')} kept of {counted(len(results), 'round')} · `codemitra harness` shows the rules"
                       " · `codemitra improve rounds` lists every round", style="m.accent.b"))
    if any(r in ("kept", "dropped") for r in results):
        from app.core import improve_rounds as R
        try:
            R.write_csv()  # W8: results/improvement.csv, the README chart's data
        except OSError:
            pass
    raise typer.Exit(0 if all(r in ("kept", "dropped", "dry_run", "skipped") for r in results) else 1)


M.cli.command("improve")(cmd_improve)


def cmd_coach(
    dry_run: bool = typer.Option(False, "--dry-run", help="Only write the digest (no Claude call)."),
    shared: bool = typer.Option(False, "--shared", help="First bring in everyone's shared sessions (D-081)."),
) -> None:
    """Layer 2 (D-075): Claude reviews CodeMitra's recorded conversations since the last review and writes a coach
    report with guidance (D-082): CodeMitra's next `codemitra improve --chat` writes its own rule from it, and the
    score decides. The chat suggests it when learning is stuck (the last 3 rounds kept nothing)."""
    from app.core import coach as coach_mod
    from app.core import dashboard as D
    from app.core import improve_chat as IC
    from app.core import score as S

    if shared:
        from app.core import share as SH
        _n, _msg = SH.pull()
        M.console.print(M.Text(f"  {_msg}", style="m.tool"))
    files = D.run_files()
    if dry_run:
        turns = coach_mod.turns_since(files, coach_mod.last_review_t())
        text = coach_mod.digest(turns)
        out = coach_mod.home() / "digest-dry-run.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        M.console.print(M.Text(f"{len(turns)} turns ({sum(1 for t in turns if t['flags'])} flagged), "
                           f"{len(text):,} characters · {out}", style="m.tool"))
        return
    row = IC.last_score_row(S.history(last=200), model=config.load_last_model() or "", arch="phased")
    res = coach_mod.coach(files, score_row=row, say=lambda t: M.console.print(M.Text(t, style="m.text")))
    raise typer.Exit(0 if res["result"] in ("done", "skipped") else 1)


M.cli.command("coach")(cmd_coach)


def cmd_cases(
    action: str = typer.Argument("draft", help="draft (new /bad turns), review (keep / edit / drop) or list."),
    no_coach: bool = typer.Option(False, "--no-coach", help="Draft from the template only (no Claude call)."),
) -> None:
    """Your /bad turns become score cases (D-078 step 6): drafted by the coach (or a template), kept only when you
    approve, scored in the private, held-out "real" category of `codemitra score`."""
    from app.core import cases as cases_mod
    from app.core import coach as coach_mod
    from app.core import dashboard as D

    say = lambda t: M.console.print(M.Text(t, style="m.text"))  # noqa: E731
    if action == "draft":
        new = cases_mod.new_bad_turns(D.run_files())
        if not new:
            say("No new /bad turns to draft. Mark an answer /bad <what was wrong> in the chat first.")
            return
        run = None if no_coach or not coach_mod.claude_path() else coach_mod.run_claude
        say(f"Drafting {counted(len(new), 'case')} from your /bad turns" + (" with the coach…" if run else " (template)…"))
        paths = cases_mod.write_drafts(D.run_files(), run_claude=run, say=say)
        say(f"{counted(len(paths), 'draft')} in {cases_mod.home() / 'drafts'} · next: `codemitra cases review`")
    elif action == "review":
        drafts = cases_mod.drafts()
        if not drafts:
            say("No drafts. `codemitra cases` drafts your new /bad turns.")
            return
        for p in drafts:
            M.console.print(M.Text(f"\n── {p.name}", style="m.tool"))
            M.console.print(M.Text(p.read_text(encoding="utf-8").rstrip(), style="m.dim"))
            choice = typer.prompt("keep / edit / drop / skip", default="keep").strip().lower()
            if choice.startswith("e"):
                typer.edit(filename=str(p))
                choice = typer.prompt("keep / drop / skip", default="keep").strip().lower()
            try:
                if choice.startswith("k"):
                    c = cases_mod.keep(p)
                    say(f"  kept {c['id']} (expect {c['expect']}) in {cases_mod.real_path()}")
                elif choice.startswith("d"):
                    cases_mod.drop(p)
                    say("  dropped")
            except ValueError as exc:
                say(f"  not kept: {exc}. Edit {p} and review again.")
    elif action == "list":
        ids = sorted(cases_mod.kept_ids())
        say(f"{counted(len(ids), 'real case')} kept: {', '.join(ids) or 'none'} · {counted(len(cases_mod.drafts()), 'draft')} waiting")
    else:
        raise typer.BadParameter("action: draft, review or list")


M.cli.command("cases")(cmd_cases)


def cmd_practice(
    download: bool = typer.Option(False, "--download", help="Download the sets once (MBPP+, HumanEval+, Spider, about "
                                  "200 MB) and build the tasks in ~/.codemitra/practice."),
    n: int = typer.Option(20, "--n", help="How many tasks (the same ones every time, spread over the set)."),
    kind: str = typer.Option("", "--kind", help="python or sql (default: both)."),
    split: str = typer.Option("", "--split", help="learn or held_out (default: both)."),
    model: str = typer.Option("", "--model", help="Model (default: your chat model)."),
    remote: bool = typer.Option(False, "--remote", help="Run on the remote GPU in use (Kaggle) instead of the laptop."),
    ctx: int = typer.Option(0, "--ctx", help="Context size for this run (0 = your setting)."),
    arch: str = typer.Option("phased", "--arch", help="How CodeMitra handles a message (as `codemitra score`)."),
    repeats: int = typer.Option(1, "--repeats", help="Run every task this many times (3: pass^3 and the tasks that "
                                "flip; one run moves a few tasks by noise)."),
    skill: str = typer.Option("", "--skill", help="A built-in skill: run its tasks without it, then with it, and "
                              "compare (v0.9.0: a skill is kept only when it helps)."),
    arms: str = typer.Option("both", "--arms", help="With --skill: both | with | without (a skill ladder reruns only "
                             "'with' against one baseline)."),
) -> None:
    """Coding practice (D-078 step 5): CodeMitra solves small Python and SQL tasks in a fresh folder, writes its own
    tests, and a hidden check decides; results in results/practice.jsonl."""
    from app.core import harness as harness_mod
    from app.core import practice as P
    from app.core import score as S
    from app.core import store as store_mod

    say = lambda t, style="m.text": M.console.print(M.Text(t, style=style))  # noqa: E731
    if download:
        try:
            P.build(say=say)
        except Exception as exc:  # noqa: BLE001 - offline, a bad download: said plainly
            say(f"could not build the practice set: {exc}", "m.err")
            raise typer.Exit(1)
        return
    if skill:
        _practice_skill(skill, model, remote, ctx, arch, repeats, say, arms)
        return
    if kind not in ("", "python", "sql") or split not in ("", "learn", "held_out"):
        raise typer.BadParameter("--kind python|sql, --split learn|held_out")
    tasks = P.order(P.load(kind=kind, split=split))[:max(1, n)]
    if not tasks:
        say("No practice tasks yet: run `codemitra practice --download` once (needs the internet).", "m.err")
        raise typer.Exit(1)
    llm, model_name, num_ctx, backend = _score_model(model, remote, ctx, arch)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    runner = S.Runner(llm=llm, harness=harness_mod.load(), num_ctx=num_ctx, backend=backend,
                      records=store_mod.root() / "practice-runs" / stamp, arch=arch)
    say(f"  practice: {counted(len(tasks), 'task')} · {model_name} · {backend} · {num_ctx // 1024}K · {arch}", "m.tool")

    def line(r) -> None:
        mark = "✓" if r.passed else "✗"
        why = "" if r.passed else ("  misread: its own tests passed · " if r.misread else "  ") + r.detail.splitlines()[-1][:90] \
            if r.detail else ""
        run_no = f"run {r.run} " if repeats > 1 else ""
        say(f"  {mark} {run_no}{r.kind:6} {r.split:8} {r.id:28} {r.seconds:.0f}s · {r.steps} steps{why}",
            "m.tool" if r.passed else "m.err")

    prev = P.last_row(model_name)
    row = P.run(tasks, runner, model=model_name, on_task=line, repeats=max(1, repeats))
    M.console.print()
    for ln in P.report(row).splitlines():
        say("  " + ln, "m.tool")
    vs = P.compare(prev, row)
    if vs:
        say("  " + vs, "m.tool")
    say(f"  kept in {P.results_path()} · records: {runner.records}", "m.faint")


def _practice_skill(name: str, model: str, remote: bool, ctx: int, arch: str, repeats: int, say,
                    arms: str = "both") -> None:
    """v0.9.0 F-0: one built-in skill's tasks, without it and then with it (the same tasks, the same model)."""
    from app import skills as SK
    from app.core import harness as harness_mod
    from app.core import practice as P
    from app.core import score as S
    from app.core import skill_tasks as ST
    from app.core import store as store_mod

    found = [s for s in SK.builtin_skills() if s.name == name]
    tasks = ST.for_skill(name)
    if not found or not tasks:
        have = ", ".join(sorted(ST.TASKS)) or "none yet"
        say(f"No built-in skill '{name}' with practice tasks. Skills with tasks: {have}", "m.err")
        raise typer.Exit(1)
    llm, model_name, num_ctx, backend = _score_model(model, remote, ctx, arch)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    rows = {}
    if arms not in ("both", "with", "without"):
        raise typer.BadParameter("--arms both|with|without")
    plan = [(a, c) for a, c in (("without", None), ("with", found)) if arms in ("both", a)]
    body = (SK.builtin_dir() / name / "SKILL.md").read_text(encoding="utf-8")
    note = SK.skill_note(".", found)
    say(f"  skill `{name}`: {len(body):,} characters in SKILL.md · {len(note):,} characters loaded into a turn "
        f"(about {(len(note) + 3) // 4:,} tokens)", "m.tool")
    for arm, chosen in plan:
        runner = S.Runner(llm=llm, harness=harness_mod.load(), num_ctx=num_ctx, backend=backend,
                          records=store_mod.root() / "practice-runs" / f"{stamp}-{name}-{arm}", arch=arch,
                          skills=chosen)
        say(f"  {arm} `{name}`: {counted(len(tasks), 'task')} x {max(1, repeats)} · {model_name} · {backend}", "m.tool")

        def line(r, arm=arm) -> None:
            mark = "✓" if r.passed else "✗"
            chk = {True: "checked", False: "NOT checked after its last change", None: "changed nothing"}[r.checked_last]
            why = "" if r.passed else "  " + (r.detail.splitlines()[-1][:80] if r.detail else "")
            say(f"  {mark} {arm:7} {r.id.split('/')[-1]:20} {r.seconds:.0f}s · {r.steps} steps · {chk}{why}",
                "m.tool" if r.passed else "m.err")

        rows[arm] = P.run(tasks, runner, model=model_name, on_task=line, repeats=max(1, repeats))
    M.console.print()
    if len(rows) == 2:
        for ln in P.skill_compare(rows["without"], rows["with"]).splitlines():
            say("  " + ln, "m.tool")
    else:
        (arm, row), = rows.items()
        s = row.get("summary") or {}
        per: dict[str, list[bool]] = {}
        for r in row.get("results") or []:
            per.setdefault(r["id"].split("/")[-1], []).append(bool(r.get("passed")))
        say(f"  {arm}: passed {sum(sum(v) for v in per.values())}/{sum(len(v) for v in per.values())}", "m.tool")
        for tid, v in sorted(per.items()):
            say(f"    {tid:22} {sum(v)}/{len(v)}", "m.tool")
    say(f"  kept in {P.results_path()}", "m.faint")


M.cli.command("practice")(cmd_practice)
