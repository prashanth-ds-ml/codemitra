"""Workflow 3: Fix (D-111 W3, WORKFLOWS.md). One way to fix every bug: a pasted error, "X is broken", a failing test,
a crash from Run, `/fix <command>`.

    1 facts (code: the report, its error signature, the fix memory)   2 you approve the plan (Enter = go)
    3 a fix branch                                                       4-7 the debug flow: a failing test or a
      reproduction test, the evidence step when the cause is unclear, the fix (only the functions the evidence points
      to, never a test), retries while they help (max 5, stop after 2 with no progress), all tests pass
    8 clean up (`# codemitra-debug` lines removed)                       9 remember (fix memory; the test stays)
    10 back in Chat with the handoff note

The fixing itself is `debug_flow` + `fix_flow` (unchanged rules: code decides done). This module adds the steps
around it so every fix starts, is recorded and ends the same way.
"""
from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Callable

from app.core import fix_memory as FM
from app.core import handoff_note as HN
from app.core import loop as L
from app.core import runlog
from app.core import tools as T
from app.core import workbranch as WB

DEBUG_MARK = "# codemitra-debug"


@dataclasses.dataclass
class Outcome:
    handled: bool                       # False: the flow does not fit; the chat runs a normal turn
    note: HN.Note | None = None
    result: L.RunResult | None = None
    test: str = ""
    why: str = ""
    end: str = ""                       # what happened to the fix branch ("dropped …"), for the chat's reply


def run_command(command: str, root: Path, timeout: float = 300) -> str | None:
    """`/fix <command>`: run it once; None when it passes, else the bug report (the command and its output)."""
    from app.core import proc as P
    from app.core.scrub import child_env
    try:
        args = T.split_command(command)
        r = P.run(args, cwd=str(root), capture_output=True, text=True, encoding="utf-8", errors="replace",
                  timeout=timeout, env=child_env(PYTHONIOENCODING="utf-8"))
    except Exception as exc:  # noqa: BLE001 - the report says what happened
        return f"Running `{command}` failed to start: {exc}"
    if r.returncode == 0:
        return None
    out = (r.stdout + r.stderr).strip()
    return f"Running `{command}` fails (exit {r.returncode}):\n" + "\n".join(out.splitlines()[-60:])


def plan_text(report: str, sig: FM.Signature | None, past: list[dict]) -> str:
    """The plan you approve. A quick, obvious error still shows its plan: one line."""
    what = f"{sig.error} in {sig.function}" if sig and sig.function else (sig.error if sig else "the reported bug")
    line = f"Fix plan: reproduce {what} with a test, find the cause, fix it, run all tests (a fix branch)."
    if past:
        line += f" {len(past)} past fix(es) of a similar error will be shown to the model."
    return line


def _rows(path: Path | None) -> list[dict]:
    if not path:
        return []
    try:
        return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        return []


def clean_debug_lines(ws: T.Workspace, files: list[str]) -> list[str]:
    """Step 8: remove the temporary `# codemitra-debug` lines from the files the fix touched."""
    cleaned = []
    for rel in files:
        p = ws.path(rel)
        try:
            text = p.read_text(encoding="utf-8")
        except OSError:
            continue
        if DEBUG_MARK not in text:
            continue
        kept = [x for x in text.splitlines(keepends=True) if DEBUG_MARK not in x]
        p.write_text("".join(kept), encoding="utf-8")
        cleaned.append(rel)
    return cleaned


def _offer_git(root: Path, ask, unattended: bool) -> None:
    """Fit rule 8: no git → offer `git init` once per project; the answer is remembered."""
    if WB.is_repo(root):
        return
    flag = root / ".codemitra" / "git_offer.json"
    if flag.exists() or unattended:
        return
    choice = ask("This folder has no git, so the fix cannot go on its own branch. Start git here? y/n", "n",
                 [("y", "Yes: git init and a first commit"), ("n", "No: work without a branch")])
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text(json.dumps({"answer": choice}), encoding="utf-8")
    if str(choice).lower().startswith("y"):
        WB.init(root)


def run(report: str, ws: T.Workspace, llm, *, ask: Callable[..., str], say: Callable[[str], None],
        num_ctx: int = 32768, on_event=None, record_path: Path | None = None, unattended: bool = False,
        auto: bool = False, debug_fn=None) -> Outcome:
    """Run the Fix workflow. `ask(question, default) -> answer`; `say(text)` shows a line. `auto`: auto mode (the
    plan is approved automatically); `unattended`: no person (every question gets its default, recorded)."""
    from app.core import debug_flow as DF
    debug_fn = debug_fn or DF.debug
    root = ws.root
    rec = L.Recorder(record_path, traces=False) if record_path else None

    def answer(q: str, default: str, options: list[tuple[str, str]] | None = None) -> str:
        """`ask(question, default, options)`: options are (value, label) pairs for a menu."""
        a = default if unattended else (ask(q, default, options or []) or default)
        if rec:
            runlog.answer(rec, q, a, default=default, unattended=unattended)
        return a

    # 1 facts
    sig = FM.signature(report)
    past = FM.match(root, sig)
    if rec:
        runlog.begin(rec, "fix", report=report[:2000], signature=dataclasses.asdict(sig) if sig else None,
                     past=len(past))
    # 2 the plan
    plan = plan_text(report, sig, past)
    if auto or unattended:
        say(plan)
        if rec:
            runlog.answer(rec, plan, "go", default="go", unattended=unattended, auto=auto)
    else:
        go = answer(plan + "  Enter = go, n = cancel", "go", [("go", "Go: fix it"), ("n", "Cancel")])
        if str(go).strip().lower() in ("n", "no", "cancel"):
            if rec:
                runlog.end(rec, "stopped", why="cancelled at the plan")
            note = HN.save(root, HN.Note("fix", "stopped", "fix cancelled at the plan", next="tell me more, or /fix again"), rec)
            return Outcome(True, note=note)
    # 3 a fix branch
    _offer_git(root, answer, unattended)
    wb = WB.start(root, "fix", (sig.error if sig else "") + " " + (sig.function if sig else "bug"))
    if wb and wb.base != wb.name:
        say(f"Working on the branch {wb.name} (your {wb.base} stays as it is).")
    # 4-7 the debug flow
    try:
        result, test, why = debug_fn(report, ws, llm, num_ctx=num_ctx, on_event=on_event, record_path=record_path,
                                     hints=FM.hint(past))
    except KeyboardInterrupt:
        result, test, why = None, "", "stopped by you"
    except BaseException:
        WB.finish(root, wb, "drop")  # E-287: never left on the fix branch; the changes stay on disk
        raise
    if result is None:
        changed_any = bool(ws.journal)
        WB.finish(root, wb, "drop")  # E-287: no commit yet: back on your branch, changes stay on disk for /undo
        if rec:
            runlog.end(rec, "stopped" if why == "stopped by you" else "not_checked", why=why)
        if why and why != "stopped by you" and not changed_any:
            return Outcome(False, why=why)
        note = HN.save(root, HN.Note("fix", "stopped", f"fix stopped: {why or 'no result'}",
                                     next="/undo takes back what changed" if changed_any else "tell me more"), rec)
        return Outcome(True, note=note, why=why)
    # 8 clean up
    files = list(dict.fromkeys([*result.changed, *([test] if test else [])]))
    clean_debug_lines(ws, files)
    # 9 remember
    rows = _rows(record_path)
    cause = next((r.get("cause", "") for r in reversed(rows) if r.get("kind") == "fixed_cause"), "")
    where = next((r.get("where", "") for r in reversed(rows) if r.get("kind") == "fixed_cause"), "")
    tried = [r for r in rows if r.get("kind") == "tried"]
    passed = result.status == "passed"
    if sig:
        if passed:
            FM.remember(root, sig, cause=cause, fix=f"changed {where or ', '.join(result.changed)}", guard=test,
                        files=list(result.changed))
        for t in tried[-2:]:
            FM.remember(root, sig, cause=t.get("cause", ""), fix=t.get("change", ""), worked=False)
        FM.mark_shown(root, past, used=passed and any(p.get("function") and p.get("function") in where for p in past))
    sha = WB.commit(root, wb, files, f"Fix: {(sig.error + ' in ' + sig.function) if sig else report.splitlines()[0][:60]}"
                    + (f"\n\nCause: {cause}" if cause else "")) if passed else ""
    # 10 the handoff note
    tests = result.tests.summary if result.tests else ""
    if passed:
        note = HN.Note("fix", "done", f"{sig.error + ' in ' + sig.function if sig and sig.function else 'the bug'} fixed",
                       changed=[*result.changed, *([f"1 commit on {wb.name}"] if sha and wb else [])],
                       checked=[x for x in (tests and f"all tests pass ({tests})",
                                            test and f"guard test {test}") if x],
                       not_checked=[result.not_verified] if result.not_verified else [],
                       next=("keep, squash or drop the commit" if sha else "nothing"), why=cause,
                       facts={"branch": wb.name} if wb else {})
    else:
        note = HN.Note("fix", "failed", f"not fixed ({result.status})", changed=list(result.changed),
                       checked=[tests] if tests else [], not_checked=["the bug is still there"],
                       next="give a one-line hint, fix the test, or drop it; /undo takes back the changes",
                       why=cause, facts={"report": (result.summary or "")[:400]})
    HN.save(root, note, rec)
    if rec:
        runlog.end(rec, "done" if passed else "failed", status=result.status, commit=sha)
    end = ""
    if wb and wb.base != wb.name and not sha:
        WB.finish(root, wb, "drop")  # no commit was made: back on your branch, the changes stay on disk for /undo
        if passed:
            end = f"git made no commit; the fix is in your files on {wb.base}, not committed"
            say(end)
    if passed and wb and wb.base != wb.name and sha:
        both = WB.mixed(wb, files)
        choice = answer(f"Keep the fix on {wb.base}? k = keep (merge), s = squash, d = drop"
                        + (f" (the commit also holds your own unsaved edits in {', '.join(both)}; drop puts them back"
                           " as they were)" if both else ""), "k",
                        [("k", "Keep: merge the fix"), ("s", "Squash: one commit"), ("d", "Drop it")])
        pick = {"k": "keep", "s": "squash", "d": "drop"}.get(str(choice).strip().lower()[:1], "keep")
        if unattended:
            pick = "keep"
        end = WB.finish(root, wb, pick, journal=ws.journal)
        say(end)
    return Outcome(True, note=note, result=result, test=test, end=end)
