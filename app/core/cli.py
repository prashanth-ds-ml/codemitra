"""`codemitra solve`: run the core loop on one task or a whole plan, headless (M1).

    codemitra solve "add a score counter" --test "python -m pytest -q"
    codemitra solve --plan plan.md --test "python -m pytest -q tests"      # one plan task at a time
    add --json for a machine-readable result; exit code 0 = tests pass, 1 = not
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.text import Text

from app import config, ui
from app.core.loop import Event, run_plan, solve
from app.core.tools import Workspace
from app.llm import get_local_llm, thinking_setting


class EventPrinter:
    """Shows the loop in the CodeMitra style: one line per tool, results under it."""

    def __init__(self, console: Console):
        self.c = console
        self.reads = ui.Reads(console)  # files read one after another: one line (D-113)
        self.step = ""  # the plan's step that runs now, "T1"
        self.held: dict | None = None  # its last test run, shown only when work follows a failure

    def __call__(self, e: Event) -> None:
        self._live(e)
        if e.kind == "result" and e.data["name"] == "read_file" and e.data["ok"]:
            self.reads.add(_tool_name(e.data["name"]), e.data["args"], e.data["output"])
            return
        if e.kind not in ("tool", "task_end"):
            self.reads.flush()
        if e.kind in ("result", "say") and self.held is not None:
            held, self.held = self.held, None
            if not held["passed"]:
                self._tests(held)
        self._print(e)

    def _live(self, e: Event) -> None:
        """The live part, when the chat shows one: what runs now, and the plan's steps."""
        w, d = ui.work.Working.active, e.data
        if w is None:
            return
        if e.kind == "tool":
            w.say(ui.work.label_for(d["name"], d.get("args")))
        elif e.kind in ("result", "tests", "task"):
            w.say("Thinking")
        if w.steps is not None and e.kind == "task":
            w.steps.start(d["id"])
        elif w.steps is not None and e.kind == "task_end":
            w.steps.end(d["id"], {"passed": "done", "skipped": "skipped"}.get(d["status"], "failed"))

    def _print(self, e: Event) -> None:
        d = e.data
        if e.kind == "task":
            self.step, self.held = d["id"], None
            self.c.print()
            self.c.print(Text(f"━━ {ui.words.steps(d['id'] + ': ' + d['title'])}", style="m.accent.b"))
        elif e.kind == "think":
            self.c.print(Text(f"✻ thought · {d['tokens']} tokens", style="m.faint"))
        elif e.kind == "say":
            self.c.print(Markdown(d["text"][:1500]))
        elif e.kind == "result":
            if d["name"] != "run_tests":  # test runs are shown by the "tests" event
                self.c.print(ui.step_line(_tool_name(d["name"]), d["args"], d["output"], d["ok"]))
        elif e.kind == "tests":
            if d.get("final") or not self.step:
                self._tests(d)
            else:
                self.held = d  # the step's last run is in its closing line
        elif e.kind == "note":
            if not d.get("expected"):  # the check of a step fails before its work: that is how it should be
                self.c.print(Text("  · " + ui.words.steps(ui.words.plain(d["text"])),
                                  style="m.dim" if d.get("ok", True) else "m.err"))
        elif e.kind == "done":
            self._done(d)
            self.step = ""

    def _tests(self, d: dict) -> None:
        said = ui.words.plain(d["summary"])
        word = "" if re.search(r"passed|failed|could not|no tests|timed out", said) else \
            "passed · " if d["passed"] else "failed · "
        self.c.print(ui.tool_line("Tests of the project" if d.get("final") else "Tests", ok=d["passed"], detail=word + said))

    def _done(self, d: dict) -> None:
        """How it ended, in one line (D-118): "✓ Step 1 · 3 tests passed · 38s". A failure says why under it."""
        ok, took = d["status"] == "passed", ui.render._took(d["seconds"])
        proof, open_ = ui.words.plain(d.get("verified") or ""), ui.words.plain(d.get("not_verified") or "")
        name = ui.words.steps(self.step) or ("Done" if ok else "Not done")
        if ok:
            line = ui.tool_line(name, ok=True)
            line.append(f" · {proof or 'not tested'} · {took}", style="m.dim")
            self.c.print(line)
            if open_:
                self.c.print(Text(f"  Not checked: {open_}", style="m.info"))
            return
        line = ui.tool_line(name + (" not done" if self.step else ""), ok=False)
        line.append(f" · {took}", style="m.dim")
        self.c.print(line)
        why = [d["summary"][:160], *([open_] if open_ and open_ not in d["summary"] else [])]
        self.c.print(Text("  ⎿  " + " · ".join(w for w in why if w), style="m.err"))
        if proof:
            self.c.print(Text(f"  Checked: {proof}", style="m.dim"))


_NAMES = {"list_files": "list_directory", "write_file": "create_file", "search": "search_text"}


def _tool_name(name: str) -> str:
    return _NAMES.get(name, name)


def _laptop_fallback(cfg: dict, model: str):
    """D-086 #8: while a remote GPU is the backend (`_local` keeps the laptop's settings, E-082), the laptop model
    as the fallback for ModelFallbackMiddleware; (None, 0) when the laptop itself is the backend."""
    local = cfg.get("_local")
    if not local:
        return None, 0
    ctx = int(local.get("num_ctx") or 32768)
    llm = get_local_llm(model, num_ctx=ctx, reasoning=thinking_setting(cfg.get("thinking")),
                        base_url=local.get("ollama_local_base_url") or "http://localhost:11434")
    return llm, ctx


def cmd_solve(task: str = "", *, test: str = "python -m pytest -q", plan: str = "", workspace: str = ".",
              model: str = "", max_steps: int | None = None, as_json: bool = False, write_tests: bool = False,
              resume: bool = False, flow: bool = False, loop: bool = False) -> int:
    console = ui.apply(Console())
    cfg = config.load()
    from app import remote
    remote.check_alive(cfg, echo=lambda s: console.print(s))  # a dead Kaggle address: build on this machine (E-067)
    from app.core import roles
    model = model or roles.resolve("builder", cfg)[0]  # codemitra solve = the builder role (D-051)
    num_ctx = roles.context_for(model, cfg)              # its maximum context for now (D-052)
    # tests/ is read-only so the builder cannot cheat; a tests-first plan has CodeMitra write its own tests (night run)
    if plan and not write_tests:
        from app.core import specs as specs_mod
        # E-162: a spec's tasks write their criteria's tests first (fail-first), so its tests/ cannot be read-only
        write_tests = bool(specs_mod.parse(Path(plan).read_text(encoding="utf-8")).criteria)
    ws = Workspace(Path(workspace), test_command=test, **({"read_only": ()} if write_tests else {}))
    from app.core import store
    store.note_project(ws.root)  # the dashboard reads every folder CodeMitra ran in (D-041)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    runs = ws.root / ".codemitra" / "runs" / stamp
    ws.spill_dir = runs / "output"
    llm = get_local_llm(model, num_ctx=num_ctx, reasoning=thinking_setting(cfg.get("thinking")),
                        base_url=cfg.get("ollama_local_base_url"))  # codemitra.toml or a remote (D-060); was always local
    fallback, fallback_ctx = _laptop_fallback(cfg, model)  # D-086 #8: Kaggle stops answering: the laptop goes on
    printer = None if as_json else EventPrinter(console)
    if not as_json:
        console.print(Text(f"✻ CodeMitra solve · {model} · {num_ctx // 1024}K context · {ws.root}", style="m.dim"))

    if plan:
        plan_text = Path(plan).read_text(encoding="utf-8")
        from app.core import specs as specs_mod
        from app.core import spec_status as ss_mod
        fid = ss_mod.feature_of(plan)
        spec = specs_mod.parse(plan_text, fid)  # Stage 2.3: a spec (it has criteria) runs fail-first, unattended too
        ctx = {"plan": Path(plan).name, **({"spec": Path(plan).name, "feature": fid} if fid else {})}
        if test == "python -m pytest -q":  # E-334: the default: this plan's project only
            from app.core.planner import full_tests
            test = full_tests(plan_text, ws.root)
        out = run_plan(plan_text, ws, llm, full_test_command=test, max_steps=max_steps, on_event=printer,
                       record_dir=runs, num_ctx=num_ctx, fail_first=bool(spec.criteria), record_ctx=ctx,
                       resume=resume, fallback_llm=fallback, fallback_ctx=fallback_ctx)
        if spec.criteria:
            out["criteria"] = specs_mod.verify(spec, ws)
            out["criteria_line"] = specs_mod.verdict_line(out["criteria"])
            if fid:  # Stage 2.7: an unattended build counts in `codemitra status` like a chat build
                ss_mod.record_criteria(ws.root, Path(plan).name, fid, out["criteria"], source="solve --plan")
                built = all(r["status"] in ("passed", "you") for r in out["criteria"])
                specs_mod.set_status(Path(plan), f"{'built' if built else 'in progress'}: {out['criteria_line']}")
            if not as_json:
                console.print(Text(f"  Done when: {ui.words.steps(out['criteria_line'])}", style="m.tool"))
        runs.mkdir(parents=True, exist_ok=True)
        (runs / "result.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")
        ok = out["final_tests_passed"] and all(r["status"] in ("passed", "you") for r in out.get("criteria") or [])
        if as_json:
            print(json.dumps(out, indent=2))
        else:
            console.print()
            console.print(ui.tool_line("Plan", ok=ok, detail=f"{out['passed_tasks']}/{out['total_tasks']} tasks · "
                                                               f"all tests: {out['final_tests']}"))
            console.print(Text(f"  record: {runs}", style="m.faint"))
        return 0 if ok else 1

    if not task:
        console.print("[m.err]Give a task, or --plan <file>.[/m.err]")
        return 2
    from app.core import solve_flow
    first = None if (flow or loop) else solve_flow.fix_fits(task, ws)  # D-103: a fix task with a failing test
    if flow:  # D-096: the fix flow or the build flow, on request
        res = solve_flow.solve(task, ws, llm, on_event=printer, record_path=runs / "run.jsonl", num_ctx=num_ctx)
    elif first is not None:  # D-103: the fix flow by default (published evidence, DECISIONS D-103); --loop skips it
        from app.core import fix_flow
        console.print(Text("  a test fails: the fix flow (--loop for the tool loop)", style="m.faint"))
        res = fix_flow.fix(task, ws, llm, first=first, num_ctx=num_ctx, on_event=printer,
                           record_path=runs / "run.jsonl")
        if res.status != "passed":
            console.print(Text("  the fix flow did not pass: `codemitra solve --loop` tries the tool loop",
                               style="m.faint"))
    else:
        res = solve(task, ws, llm, max_steps=max_steps, on_event=printer, record_path=runs / "run.jsonl",
                    num_ctx=num_ctx, fallback_llm=fallback, fallback_ctx=fallback_ctx)
    if as_json:
        print(json.dumps(res.to_json(), indent=2))
    else:
        console.print(Text(f"  record: {res.record_path}", style="m.faint"))
    return 0 if res.status == "passed" else 1
