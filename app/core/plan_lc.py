"""The plan runner as a LangGraph graph with checkpoints (D-086 #4 + #6, docs/MIGRATION_LANGCHAIN.md).

Same contract as `loop.run_plan` (same arguments, same report), plus `resume`:

    start ──> task ──(more tasks)──> task ... ──> final ──> END

* `start`  the git branch (once; a resumed run keeps the branch it started on)
* `task`   one plan task: skip when a needed task did not pass, the fail-first check, `solve`, the commit, the
           needs-help brief; earlier tasks' checks are kept (E-167)
* `final`  the full tests and the report (report.json, needs-help.md)

LangGraph saves the state after every node in `<project>/.codemitra/checkpoints.sqlite` (SqliteSaver), one thread per
plan text. When a run stops in the middle (the laptop sleeps, Kaggle ends, ctrl+c), `codemitra solve --plan <file>
--resume` continues from the next task not finished: the done tasks and their commits are not redone. A task that
was cut off in the middle runs again from its start; a fresh run (no --resume) starts the plan over.
"""
from __future__ import annotations

import hashlib
import json
import operator
import sqlite3
import time
from pathlib import Path
from typing import Annotated, Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from app.core import change as CH
from app.core import loop as L
from app.core import tools as T
from app.plural import counted


MIN_RUN_RAM_GB = 3.0  # D-040: below this the laptop thrashes; a run on this machine pauses (PLAN 16 RAM guard)


class PlanPaused(Exception):
    """A task did not start: the plan stops at its last checkpoint, to go on with --resume."""


class PlanState(TypedDict, total=False):
    idx: int                      # the next task to run
    results: dict                 # task id -> RunResult.to_json() + "status"
    kept: list                    # [task id, check] of passed tasks (E-167)
    helps: Annotated[list, operator.add]
    commits: dict
    branch: str
    t0: float
    before: dict                  # the project's tests before the first task: {passed, summary}
    report: dict


def checkpoint_path(ws: T.Workspace) -> Path:
    return ws.root / ".codemitra" / "checkpoints.sqlite"


def thread_of(plan_text: str) -> str:
    return "plan-" + hashlib.sha1(plan_text.encode("utf-8")).hexdigest()[:16]


def _result(d: dict) -> L.RunResult:
    """A task's result from its saved form (enough for the report and the needs check)."""
    return L.RunResult(status=d.get("status", ""), summary=d.get("summary", ""), steps=d.get("steps", 0),
                       tokens_in=d.get("tokens_in", 0), tokens_out=d.get("tokens_out", 0),
                       seconds=d.get("seconds", 0.0), changed=list(d.get("changed") or []),
                       record_path=d.get("record", ""), needs=d.get("needs", ""))


def run_plan(plan_text: str, ws: T.Workspace, llm, *, full_test_command: str, max_steps: int | None = None,
             on_event: Callable[[L.Event], None] | None = None, record_dir: Path | None = None,
             num_ctx: int = 65536, git: bool = True, rollback: bool = True, harness=None,
             record_ctx: dict | None = None, fail_first: bool = False, resume: bool = False,
             fallback_llm=None, fallback_ctx: int = 0, min_ram_gb: float | None = None) -> dict:
    """`min_ram_gb`: the RAM guard's floor (None = MIN_RUN_RAM_GB; 0 = you chose to go on anyway, E-214)."""
    emit = on_event or (lambda e: None)
    header, tasks = L.parse_plan(plan_text)
    if ws.journal is None:
        ws.journal = []
    chat_test_command = ws.test_command  # audit #4: put back after a pause, Ctrl+C or crash (the finally below)

    def start(state: PlanState) -> dict:
        branch = ""
        if git:
            branch, why = L.start_branch(ws)
            emit(L.Event("note", {"text": f"working on branch {branch}" if branch else f"no git branch ({why})"}))
        kept, first = [], {}
        if full_test_command and any(t.test_command and t.test_command != full_test_command for t in tasks):
            # E-280: tasks check only their own tests; the project's suite, if it passes now, must still pass
            before = T.run_tests(ws, command=full_test_command)
            emit(L.Event("note", {"text": f"project tests before the plan: {before.summary}"
                                          + ("" if before.passed else " (failing already: not kept as a check)"),
                                  "ok": before.passed}))
            first = {"passed": before.passed, "summary": before.summary}
            if before.passed:
                kept.append(("the project", full_test_command))
        return {"before": first, "idx": 0, "results": {}, "kept": kept, "commits": {}, "branch": branch, "t0": time.time()}

    def _tries(task, kind: str, start_j: int) -> tuple[L.RunResult, list[dict]]:
        """D-111 W4: retries follow progress (keep a better try, undo a worse one; stop after 2 without progress,
        max 5), then the done check (nothing changed outside the task's Files; a cosmetic task may not change
        logic). A task that still fails is undone (as before) and leaves a report."""
        tries: list[dict] = []
        best, no_prog, hint, res, best_res = None, 0, "", None, None
        document = CH.is_document(task.body)
        if document:
            hint = ("\n\n(This step writes a document. Its check only looks for a few words and may pass already: that "
                    "does not mean the step is done. Write the whole text the step asks for into the file, then finish.)")
        for n in range(CH.MAX_TRIES):
            j0 = len(ws.journal)
            res = L.solve(f"{task.id}: {task.title}\n{task.body}{hint}", ws, llm, max_steps=max_steps,
                          on_event=on_event, record_path=rec_of(task), context=f"The plan's shared notes:\n{header}",
                          num_ctx=num_ctx, rollback=False, harness=harness,
                          record_ctx={**(record_ctx or {}), "task_id": task.id, "try": n + 1},
                          edge_cases=fail_first and kind == "behaviour" and not document,
                          keep_checks=[(k, c) for k, c in kept_now(task) if c != task.test_command],
                          fallback_llm=fallback_llm, fallback_ctx=fallback_ctx)
            if document and res.status == "passed" and not set(CH.task_files(task.body)) & set(CH.touched(ws, start_j)):
                res = L.RunResult("failed", "the document was not written: no file of this step changed", tests=res.tests)
            sc = CH.score(res.tests)
            if res.status in ("passed", "needs_env"):
                tries.append({"summary": res.summary[:200], "passed": sc[0], "failed": sc[1], "best": True})
                break
            if CH.better(sc, best):
                best, no_prog, best_res = sc, 0, res
                tries.append({"summary": res.summary[:200], "passed": sc[0], "failed": sc[1], "best": True})
                for t in tries[:-1]:
                    t["best"] = False
                hint = (f"\n\n(An earlier try got this far and is kept: {(res.tests.summary if res.tests else res.status)}. "
                        "Build on it; do not start over.)")
            else:
                T.rollback(ws.journal[j0:])  # worse: undone, the best so far stays on disk
                del ws.journal[j0:]
                no_prog += 1
                tries.append({"summary": res.summary[:200], "passed": sc[0], "failed": sc[1], "best": False})
                hint = f"\n\n(The last try did not get further and was undone: {res.summary[:200]}. Try another way.)"
            emit(L.Event("note", {"text": f"{task.id} try {n + 1}: {res.tests.summary if res.tests else res.status}"
                                          f" ({'kept' if tries[-1]['best'] else 'undone'})", "ok": False}))
            if no_prog >= CH.NO_PROGRESS_STOP:
                break
        if res.status not in ("passed", "needs_env") and best_res is not None:
            res = best_res  # the task's result is its best try's (a later, worse try was undone)
        if res.status == "passed":
            res = _done_check(task, kind, start_j, res)
        if res.status not in ("passed", "needs_env"):
            changed = CH.touched(ws, start_j)
            best_diff = ""
            try:
                firsts = {}
                for e in ws.journal[start_j:]:
                    firsts.setdefault(e["path"], e.get("before") if e.get("existed") else "")
                best_diff = "\n".join(T.short_diff(old, T.Path(pth).read_text(encoding="utf-8", errors="replace")
                                                   if T.Path(pth).exists() else "", pth) or "" for pth, old in firsts.items())
            except Exception:  # noqa: BLE001 - the diff is a help, not a must
                pass
            if rollback:
                T.rollback(ws.journal[start_j:])
                del ws.journal[start_j:]
            check_rel = CH.check_file(task.test_command)
            check_text = ""
            if check_rel and ws.path(check_rel).is_file():
                check_text = ws.path(check_rel).read_text(encoding="utf-8", errors="replace")
            path = CH.report(ws, task, tries=tries, check=task.test_command or full_test_command,
                             check_text=check_text, best_diff=best_diff)
            res.needs = res.needs or str(path)
            res.changed = changed
            emit(L.Event("note", {"text": f"{task.id} stopped: report in {path.relative_to(ws.root).as_posix()}",
                                  "ok": False}))
        return res, tries

    def _done_check(task, kind: str, start_j: int, res: L.RunResult) -> L.RunResult:
        changed = CH.touched(ws, start_j)
        out = CH.outside(changed, CH.task_files(task.body))
        if out:  # D-111: nothing outside the task: those files are put back, then the check runs again
            T.rollback([e for e in ws.journal[start_j:] if CH.rel(ws, e) in out])
            emit(L.Event("note", {"text": f"{task.id} changed files outside the task, put back: {', '.join(out)}",
                                  "ok": False}))
            again = T.run_tests(ws)
            if not again.passed:
                return L.RunResult("failed", f"It passed only with changes outside the task ({', '.join(out)}); "
                                             f"without them: {again.summary}", tests=again, changed=changed)
            res.tests = again
        if kind == "cosmetic":
            firsts: dict[str, str | None] = {}
            for e in ws.journal[start_j:]:
                firsts.setdefault(e["path"], e.get("before") if e.get("existed") else None)
            for pth, old in firsts.items():
                rel = T.Path(pth).resolve().relative_to(ws.root.resolve()).as_posix()
                now = T.Path(pth).read_text(encoding="utf-8", errors="replace") if T.Path(pth).exists() else None
                if not rel.startswith("tests/") and CH.logic_changed(rel, old, now):
                    return L.RunResult("failed", f"A cosmetic task changed the logic of {rel}: it is a behaviour "
                                                 "change, so it needs a test that fails first.", tests=res.tests,
                                       changed=changed)
        return res

    def rec_of(task):
        return (record_dir / f"{task.id}.jsonl") if record_dir else None

    _kept_box: dict = {}

    def kept_now(task):
        return _kept_box.get("kept", [])

    def task_node(state: PlanState) -> dict:
        idx = state["idx"]
        task = tasks[idx]
        from app.core import engine_lc, runinfo
        free = runinfo.ram_free_gb()
        floor = MIN_RUN_RAM_GB if min_ram_gb is None else min_ram_gb
        if not engine_lc.is_remote(llm) and free is not None and free < floor:
            raise PlanPaused(f"only {free} GB RAM is free on this machine (at least {floor:.0f} GB while a "
                             f"model runs here); paused before {task.id}. `/context 128k` or closing other "
                             "programs frees memory")
        results = dict(state.get("results") or {})
        kept = [tuple(x) for x in state.get("kept") or []]
        _kept_box["kept"] = kept
        commits = dict(state.get("commits") or {})
        out: dict[str, Any] = {"idx": idx + 1}
        if any(results.get(n) is None or results[n]["status"] != "passed" for n in task.needs):
            emit(L.Event("note", {"text": f"{task.id} skipped: needs {', '.join(task.needs)}", "ok": False}))
            emit(L.Event("task_end", {"id": task.id, "status": "skipped"}))  # D-113: the chat's list of steps
            return out
        emit(L.Event("task", {"id": task.id, "title": task.title}))
        ws.test_command = task.test_command or full_test_command
        rec = (record_dir / f"{task.id}.jsonl") if record_dir else None
        kind = CH.task_kind(task.body)  # D-111 W4: test first only for behaviour changes
        if kind == "cosmetic":
            ws.test_command = full_test_command or task.test_command  # the existing tests are the check
        if fail_first and task.test_command and kind == "behaviour":
            before = T.run_tests(ws)
            emit(L.Event("note", {"text": f"{task.id} check before the work: "
                                          f"{'passes already' if before.passed else 'fails, as it should'}",
                                  "ok": not before.passed, "expected": not before.passed}))
            if before.passed and CH.is_document(task.body):
                # E-339 (live 2026-12-24): the check only looked for the headings the short version had, so the step
                # that writes the document was never built
                emit(L.Event("note", {"text": f"{task.id} writes a document: its check only finds words, so it is "
                                              "written anyway", "ok": True}))
            elif before.passed:
                res = L.RunResult(
                    "check_passes", f"Its check `{task.test_command}` passes before the work ({before.summary}), "
                    "so it does not test this task. Give it a check that fails now: a new test the task writes "
                    "first.", tests=before)
                results[task.id] = {**res.to_json(), "status": res.status}
                emit(L.Event("task_end", {"id": task.id, "status": res.status}))
                return {**out, "results": results, "helps": [
                    f"### {task.id}: {task.title}: its check passes before the work\n- Check: "
                    f"`{task.test_command}` ({before.summary})\n"]}
        start_j = len(ws.journal)
        res, tries = _tries(task, kind, start_j)
        results[task.id] = {**res.to_json(), "status": res.status, "kind": kind, "tries": len(tries)}
        emit(L.Event("task_end", {"id": task.id, "status": res.status}))
        if res.status == "passed" and task.test_command:
            kept.append((task.id, task.test_command))
        files = sorted({T.Path(e["path"]).resolve().relative_to(ws.root).as_posix() for e in ws.journal[start_j:]}
                       | set(res.changed))
        helps = []
        if res.status == "passed" and state.get("branch"):
            commits[task.id] = L.commit_task(ws, files, f"codemitra: {task.id} {task.title}")
        elif res.status == "needs_env":
            helps.append(f"### {task.id}: {task.title}: needs `{res.needs}` installed\n- {res.summary}\n"
                         f"- Its work is kept: {', '.join(files) or 'no files'}\n")
        elif res.status != "passed":
            helps.append(L.needs_help(task, res, files) + (f"- Report: {res.needs}\n" if res.needs.endswith(".md") else ""))
        return {**out, "results": results, "kept": [list(k) for k in kept], "commits": commits, "helps": helps}

    def final(state: PlanState) -> dict:
        results = {k: _result(v) for k, v in (state.get("results") or {}).items()}
        helps = list(state.get("helps") or [])
        ws.test_command = full_test_command
        last = T.run_tests(ws)
        emit(L.Event("tests", {"passed": last.passed, "summary": last.summary, "final": True}))
        report = {"tasks": dict(state.get("results") or {}),
                  "passed_tasks": sum(1 for v in results.values() if v.status == "passed"),
                  "total_tasks": len(tasks), "final_tests_passed": last.passed, "final_tests": last.summary,
                  "tests_before": state.get("before") or {},
                  "needs_help": helps, "branch": state.get("branch", ""), "commits": state.get("commits") or {},
                  "check_passes": [k for k, v in results.items() if v.status == "check_passes"],
                  "needs_env": {k: v.needs for k, v in results.items() if v.status == "needs_env"},
                  "seconds": round(time.time() - float(state.get("t0") or time.time())),
                  "tokens_in": sum(v.tokens_in for v in results.values()),
                  "tokens_out": sum(v.tokens_out for v in results.values()),
                  "engine": "langgraph", "resumed": bool(resume)}
        if record_dir:
            record_dir.mkdir(parents=True, exist_ok=True)
            (record_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            if helps:
                (record_dir / "needs-help.md").write_text("# Needs help\n\n" + "\n".join(helps), encoding="utf-8")
        return {"report": report}

    def more(state: PlanState) -> str:
        return "task" if state["idx"] < len(tasks) else "final"

    g = StateGraph(PlanState)
    g.add_node("start", start)
    g.add_node("task", task_node)
    g.add_node("final", final)
    g.add_edge(START, "start")
    g.add_conditional_edges("start", more, {"task": "task", "final": "final"})
    g.add_conditional_edges("task", more, {"task": "task", "final": "final"})
    g.add_edge("final", END)

    from langgraph.checkpoint.sqlite import SqliteSaver
    db = checkpoint_path(ws)
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db), check_same_thread=False)
    try:
        saver = SqliteSaver(conn)
        app = g.compile(checkpointer=saver)
        config = {"configurable": {"thread_id": thread_of(plan_text)}, "recursion_limit": len(tasks) * 2 + 10}
        snap = app.get_state(config)
        unfinished = bool(snap and snap.values and snap.next)
        try:
            if resume and unfinished:
                done = sorted((snap.values.get("results") or {}).keys())
                emit(L.Event("note", {"text": f"resuming the plan: {counted(len(done), 'task')} already done "
                                              f"({', '.join(done) or 'none'}), next {tasks[snap.values['idx']].id}"
                                              if snap.values.get("idx", 0) < len(tasks) else "resuming: final tests"}))
                final_state = app.invoke(None, config)
            else:
                if resume:
                    emit(L.Event("note", {"text": "nothing to resume for this plan: starting it", "ok": False}))
                saver.delete_thread(thread_of(plan_text))
                final_state = app.invoke({}, config)
            return final_state["report"]
        except PlanPaused as exc:  # PLAN 16 RAM guard: stopped at the last checkpoint, nothing half-done
            emit(L.Event("note", {"text": f"{exc}. Free some memory, then run the same command with --resume",
                                  "ok": False}))
            done = (app.get_state(config).values or {}).get("results") or {}
            return {"tasks": done, "passed_tasks": sum(1 for v in done.values() if v.get("status") == "passed"),
                    "total_tasks": len(tasks), "final_tests_passed": False, "final_tests": "", "needs_help": [],
                    "branch": "", "commits": {}, "check_passes": [], "needs_env": {}, "seconds": 0,
                    "tokens_in": 0, "tokens_out": 0, "engine": "langgraph", "resumed": bool(resume),
                    "paused": str(exc)}
    finally:
        ws.test_command = chat_test_command
        conn.close()
