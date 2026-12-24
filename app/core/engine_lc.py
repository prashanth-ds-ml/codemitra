"""The solve loop on LangChain / LangGraph components (D-086, docs/MIGRATION_LANGCHAIN.md, phase 1).

Same contract as `loop.solve` (same arguments, same RunResult, same record rows), different machinery:

    the loop itself            langchain.agents.create_agent (a LangGraph graph: model node <-> tool node)
    tools                      langchain_core StructuredTool around `loop.run_tool` (same 7+ tools, same schemas)
    step limit                 ModelCallLimitMiddleware(run_limit=max_steps)
    one retry on a failed call ModelRetryMiddleware(max_retries=1)
    old tool output dropped    ContextEditingMiddleware + ClearToolUsesEdit (was loop._compact)
    a full context             SummarizationMiddleware (was the fresh round at 90% of num_ctx)

What no component does stays CodeMitra's own, as two custom middlewares:
    MitraModel   (wrap_model_call)  call timeout, old thinking not sent back (E-133), the trace, tool calls written
                                    as text (parse.py), tokens, events
    MitraControl (before_model, after_model, wrap_tool_call)  the finish gate: "done" only when the check passes,
                                    the earlier checks (E-167), the scope check (E-164), the edge-case round
                                    (E-166), missing libraries (E-152), the loop guard ladder (Stage 2.5), empty
                                    replies, fresh rounds after repeated failing test runs

The only solve loop since D-090; the baseline every result is measured from (D-091).
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from langchain.agents import create_agent
from langchain.agents.middleware import (AgentMiddleware, ClearToolUsesEdit, ContextEditingMiddleware,
                                         ModelCallLimitMiddleware, ModelFallbackMiddleware, ModelResponse,
                                         ModelRetryMiddleware,
                                         SummarizationMiddleware, hook_config)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, RemoveMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from app.agents.limits import LoopGuard, progress_snapshot
from app.core import cancel
from app.core import finish_gate as FG
from app.core import guards as G
from app.core import harness as H
from app.core import loop as L
from app.core import stream_guard as SG
from app.core import tools as T
from app.core.argfix import coerce
from app.core.parse import for_model, text_tool_calls

ENGINE = "langgraph"
PLACEHOLDER = "[old output removed to save context; call the tool again if you need it]"
SUMMARY_PROMPT = """You are handing a coding task over to yourself with a fresh, shorter context.
From the conversation below, write only facts that were shown in it (tool results, test output), no guesses:

## TASK
The task, in one or two lines.
## DONE
Each file changed and what changed in it.
## TESTS
The last test result, word for word (passed / failed counts and the first failure).
## NEXT
The one next step.

<messages>
{messages}
</messages>"""


# D-094 step 2 (E-202): stop when stuck. Gemini CLI stops a cycle at 5 repeats; Qwen Code reminds at 3, ends at 5-6.
CYCLE_WARN = 3
CYCLE_STOP = 5
NO_PROGRESS_CALLS = 8   # model calls with no better test result before a warning (Harness²'s "N calls without an
                        # artifact" plugin); the second warning ends the run
# D-102 P3 (Qwen Code coreToolScheduler 605-655): a cut-off tool call is answered with its cause. Their note: blaming
# the output cap when it was not the cause "drove the futile identical retries".
CUT_CAP_NOTE = ("[CodeMitra: your reply hit the output limit (about {cap} tokens) before the tool call was finished, so "
                "nothing ran and nothing was written. Next: write the file in parts: write_file with a short first part "
                "(about 100 lines), then append_file for the rest.]")
MALFORMED_NOTE = ("[CodeMitra: your tool call could not be read ({error}), so nothing ran. It was not cut off by the "
                  "output limit, so the same call will fail again. Next: one tool call per reply, with valid "
                  "arguments.]")
MAX_CUT_CALLS = 3       # cut-off calls answered with a note per run; after that the error ends the run


def _parse_failure(exc: BaseException) -> bool:
    """Ollama's error for a tool call it could not read ('XML syntax error', 'tool call parsing failed')."""
    text = str(exc)
    return type(exc).__name__ == "ResponseError" and ("XML syntax error" in text or "tool call" in text.lower())


def _looks_like_call(text: str) -> bool:
    return any(m in (text or "") for m in ("<function=", "<tool_call", '"name"', "<parameter="))


STEP_BACK_NOTE = ("[CodeMitra: you are not moving forward ({reason}). Step back: re-read the task and the first "
                  "failure, say in one line what you think is wrong and why, then make one different change. Do not "
                  "repeat what already failed.]")


def test_counts(summary: str) -> tuple[int | None, int | None]:
    """(passed, failed) from a pytest summary line such as \"FAILED (...): 1 failed, 13 passed in 0.28s\"."""
    import re
    passed = re.search(r"(\d+) passed", summary or "")
    failed = sum(int(n) for n in re.findall(r"(\d+) (?:failed|errors?)\b", summary or ""))
    if passed is None and not failed:
        return None, None
    return (int(passed.group(1)) if passed else 0), failed


def first_failure(output: str) -> str:
    for line in (output or "").splitlines():
        t = line.strip()
        if t.startswith(("E ", "FAILED ", "ERROR ")) or "Error:" in t:
            return t[:200]
    return ""


def stuck_report(run: "_Run", reason: str) -> str:
    """D-094 C4: where a stuck run stands: why it stopped, what it tried, what still fails."""
    tried = ", ".join(f"{n} x{c}" for n, c in sorted(run.tools_used.items(), key=lambda x: -x[1])) or "nothing"
    changed = ", ".join(sorted(run.ws.changed)) or "no files"
    tests = run.result.tests
    state = tests.summary if tests else "the tests were never run"
    first = first_failure(tests.output) if tests and not tests.passed else ""
    best = run.progress.best_passed
    return (f"Stuck: {reason}. Tried {run.result.steps} model calls ({tried}); changed {changed}. "
            f"Tests now: {state}" + (f"; first failure: {first}" if first else "")
            + (f". Best so far: {best} passed" if best is not None else "") + ".")


class _Run:
    """Per-run state (non-negotiable: a run object, not module globals); the middlewares read and write it."""

    def __init__(self, task, ws, llm, h, rec, emit, *, max_steps, max_failed_finishes, num_ctx, context,
                 call_timeout, fresh_round_after, max_rounds, rollback, plan_task, edge_cases, keep_checks, specs):
        self.task, self.ws, self.llm, self.h, self.rec, self.emit = task, ws, llm, h, rec, emit
        self.max_steps, self.max_failed_finishes, self.num_ctx = max_steps, max_failed_finishes, num_ctx
        self.context, self.call_timeout = context, call_timeout
        self.fresh_round_after, self.max_rounds, self.rollback = fresh_round_after, max_rounds, rollback
        self.plan_task, self.edge_cases, self.keep_checks = plan_task, edge_cases, keep_checks or []
        self.specs = specs
        self.known = {s["name"] for s in specs}
        self.model_name = str(getattr(llm, "model", "") or "")
        self.result = L.RunResult(status="stopped", summary="", record_path=str(rec.path or ""))
        self.final: L.RunResult | None = None
        self.t0 = time.monotonic()
        self.t_wall = time.time()  # D-104 B1: a file modified since then was changed in this task
        self.tested: tuple[int, T.TestRun] | None = None  # D-104 B2: (journal length, run) of the last test run
        self.passed_at = 0                                # D-104 B2: journal length at the last passing run
        self.guard = self._new_guard()
        self.declared = FG.declared_libraries(task + "\n" + context)
        self.failed_finishes = self.empty_replies = self.failing_runs = 0
        self.round_no = 1
        self.last_ladder = ""
        self.pending = ""
        self.parse_error = ""
        self.last_test: T.TestRun | None = None
        self.scope_asked = self.edge_asked = self.no_work_asked = False
        self.gate_asked: set[str] = set()  # D-102 P1: missing_output, broken_json, recheck (each once)
        self.checklist: list[str] = []   # D-086 #10
        self.checklist_base = 0
        self.checklist_refused = False
        self.cleared = 0          # placeholders seen in the last model request (ContextEditingMiddleware)
        self.n_messages = 0       # history length after the last model call: a drop = SummarizationMiddleware ran
        self.last_text = ""
        self.attempt = 0          # failed attempts of the current model call (ModelRetryMiddleware retries)
        self.on_fallback = False  # D-086 #8: the laptop model has taken over
        self.think_policy = think_policy()  # D-094 B4
        self.think_next = True    # B4: the first call plans; later calls think only after a failure
        self.loop_aborts = 0      # D-094 B1/B2: calls stopped by the stream guard
        self.cycles = G.ToolCycleDetector()  # D-094 C1
        self.progress = G.Progress()         # D-094 C2
        self.strikes = 0                     # D-094 C3: warnings since the tests last got better
        self.struck_at = 0                   # C2: the no-progress count the last warning fired at
        self.tools_used: dict[str, int] = {}  # C4: for the stuck report
        self.budget_told = False              # D-095: the calls-left note says why only the first time
        self.num_predict: int | None = None   # D-095: this call's fitted output cap (None = the model's own)
        self.extras = extras_on()             # D-097
        self.reviewed = False                 # D-097: the diff was shown once before done
        self.cut_calls = 0                    # D-102 P3: cut-off or unreadable tool calls answered with a note
        self.reads: dict[tuple, str] = {}     # D-097: read_key -> the tool call id of the read
        self.review_pending = False           # D-097 review: the diff note was sent and nothing changed since
        if ws.journal is None:
            ws.journal = []
        self.journal_start = len(ws.journal)

    def _new_guard(self) -> LoopGuard:
        guard = LoopGuard(max_repeats=self.h.limit("max_repeats"), max_failures=self.h.limit("max_failures"))
        guard.snapshot = lambda: progress_snapshot(sorted(self.ws.changed),  # D-102 P9
                                                   self.result.tests.summary if self.result.tests else "")
        return guard

    # ── the same rules as loop.solve's closures ─────────────────────────────────────────────────────────
    def scope_check(self) -> str:
        if self.scope_asked or not self.plan_task:
            return ""
        items = FG.outside_task(self.ws.journal[self.journal_start:], self.ws.root, self.task)
        if not items:
            return ""
        self.scope_asked = True
        self.rec.write("gate", check="outside_task", step=self.result.steps,
                       names=[f"{p}:{line} {n}" for p, n, line in items])
        self.emit(L.Event("note", {"text": "also changed " + ", ".join(n for _, n, _ in items) + ", which the task "
                                           "does not name: asked to undo it or say why", "ok": False}))
        return FG.scope_note(items)

    def before_done(self, scoped: bool = False, said: str = "") -> str:
        """`said`: the answer or finish summary that claims done (D-102 P1: files it names must exist)."""
        ws = self.ws
        if not ws.journal[self.journal_start:] and not self.no_work_asked:
            # E-195: tests that already passed before any change are not the task done
            self.no_work_asked = True
            self.rec.write("gate", check="no_work", step=self.result.steps)
            self.emit(L.Event("note", {"text": "tests pass but nothing was changed yet: sent back once", "ok": False}))
            return ("[CodeMitra: the tests pass, but you have not changed any file in this task yet. Do the task "
                    "first, then run_tests. If the code really needs no change, say exactly why in your answer.]")
        if scoped:  # E-195: a selection that passes is not done until the task's own check passes (plan or not)
            full = T.run_tests(ws)
            self.result.tests = full
            self.saw_tests(full)
            if not full.passed:
                return (f"[CodeMitra: that selection passes, but the task's check `{ws.test_command}` fails "
                        f"({full.summary}).\n\n{full.output}\n\nFix it, then run_tests.]")
        for tid, command in self.keep_checks:
            run = T.run_tests(ws, command=command)
            if not run.passed:
                self.rec.write("gate", check="earlier_check", step=self.result.steps, task=tid, command=command,
                               summary=run.summary)
                self.emit(L.Event("note", {"text": f"{tid}'s check fails now ({run.summary}): sent back", "ok": False}))
                return FG.earlier_note(tid, command, run.summary, run.output)
        note = self.scope_check() or self.output_checks(said)
        if note:
            return note
        tests = sorted({ws.rel(T.Path(e["path"])) for e in ws.journal[self.journal_start:]
                        if T.Path(e["path"]).name.startswith("test")})
        if self.edge_cases and not self.edge_asked:
            self.edge_asked = True
            if checklist_on():  # D-086 #10: a concrete checklist, and a test for each item
                self.checklist = FG.input_checklist(self.task + "\n" + self.context)
                self.checklist_base = FG.count_tests(ws.root, tests)
                self.rec.write("gate", check="edge_checklist", step=self.result.steps, tests=tests,
                               items=self.checklist, tests_before=self.checklist_base)
                self.emit(L.Event("note", {"text": f"check passes: {len(self.checklist)} tricky inputs to test "
                                                   "before done"}))
                return FG.checklist_note(self.checklist, tests)
            self.rec.write("gate", check="edge_cases", step=self.result.steps, tests=tests)
            self.emit(L.Event("note", {"text": "check passes: asked for tests of other inputs before done"}))
            return FG.edge_note(tests)
        if self.checklist and not self.checklist_refused:  # one more round when tests are missing, never a loop
            added = FG.count_tests(ws.root, tests) - self.checklist_base
            if added < len(self.checklist):
                self.checklist_refused = True
                self.rec.write("gate", check="edge_checklist_short", step=self.result.steps, added=added,
                               items=len(self.checklist))
                self.emit(L.Event("note", {"text": f"{added} of {len(self.checklist)} checklist tests added: sent "
                                                   "back once", "ok": False}))
                return FG.CHECKLIST_SHORT.format(n=len(self.checklist), added=max(added, 0))
        # D-102 P1 (Mingbird check 7): a long request read again once. Not for a plan task: its "Done when" is the
        # task's own check, already run, and every plan task has 3+ lines (an extra call on each). Behind the extras
        # switch: it adds a model call to every long passing task (every benchmark exercise), so the loop-vs-flow run
        # measures it first (ROADMAP: a solve change re-runs the benchmark before it becomes the default)
        if (self.extras and "recheck" not in self.gate_asked and not self.plan_task
                and FG.wants_recheck(self.task)):
            self.gate_asked.add("recheck")
            self.rec.write("gate", check="recheck", step=self.result.steps)
            self.emit(L.Event("note", {"text": "tests pass: showed the task again to check every requirement"}))
            return FG.recheck_note(self.task)
        if self.extras and not self.reviewed:  # D-097: SWE-agent's review on submit, once
            diff = self.change_diff()
            if diff:
                self.reviewed = self.review_pending = True
                self.rec.write("gate", check="review_diff", step=self.result.steps, chars=len(diff))
                self.emit(L.Event("note", {"text": "tests pass: showed the model its diff to review once"}))
                return REVIEW_NOTE.format(diff=diff)
        return ""

    def output_checks(self, said: str) -> str:
        """D-102 P1 (Mingbird checks 3 and 5, the chat's E-144 and broken_json): a file the answer names must exist,
        and a .json file the task wrote must parse; D-104 B1: a file the task names must exist, and a file the answer
        says it changed must have changed. Each refused once per task."""
        ws, journal = self.ws, self.ws.journal[self.journal_start:]
        gone = FG.missing_outputs(said, ws.root) if "missing_output" not in self.gate_asked else []
        if gone:
            self.gate_asked.add("missing_output")
            scripts = [T.Path(e["path"]).name for e in journal if str(e.get("path", "")).endswith(".py")]
            self.rec.write("gate", check="missing_output", step=self.result.steps, files=gone[:6])
            self.emit(L.Event("note", {"text": f"the answer names {', '.join(gone[:3])}, which does not exist: sent "
                                               "back once", "ok": False}))
            return FG.missing_note(gone, scripts)
        named = FG.named_missing(self.task, ws.root) if "task_files" not in self.gate_asked else []
        if named:  # D-104 B1 (a): "write report.md", a plan task's `- Files:`
            self.gate_asked.add("task_files")
            self.rec.write("gate", check="task_files", step=self.result.steps, files=named[:6])
            self.emit(L.Event("note", {"text": f"the task names {', '.join(named[:3])}, which does not exist: sent "
                                               "back once", "ok": False}))
            return FG.task_files_note(named)
        from app.core import deletes  # D-121: "deleted" in a build is checked on the disk too
        there = deletes.still_there(said, ws.root) if "not_deleted" not in self.gate_asked else []
        if there:
            self.gate_asked.add("not_deleted")
            self.rec.write("gate", check="not_deleted", step=self.result.steps, files=[p for _, p in there[:6]])
            self.emit(L.Event("note", {"text": f"the answer says {there[0][1]} was deleted, but it is still there: "
                                               "sent back once", "ok": False}))
            return deletes.still_there_note(there)
        claimed = (FG.named_unchanged(said, journal, ws.root, since=self.t_wall)
                   if "named_unchanged" not in self.gate_asked else [])
        if claimed:  # D-104 B1 (b): "I updated utils.py" with no change to it
            self.gate_asked.add("named_unchanged")
            self.rec.write("gate", check="named_unchanged", step=self.result.steps, files=claimed[:6])
            self.emit(L.Event("note", {"text": f"the answer says it changed {', '.join(claimed[:3])}, which this task "
                                               "did not change: sent back once", "ok": False}))
            return FG.unchanged_note(claimed)
        bad = FG.broken_json(journal, ws.root) if "broken_json" not in self.gate_asked else []
        if bad:
            self.gate_asked.add("broken_json")
            self.rec.write("gate", check="broken_json", step=self.result.steps, files=[b[0] for b in bad[:6]])
            self.emit(L.Event("note", {"text": f"{bad[0][0]} is not valid JSON: sent back once", "ok": False}))
            return FG.json_note(bad)
        return ""

    def change_diff(self, limit: int = 40) -> str:
        """The run's changes so far, file by file (from the journal: the text before the first change of each file)."""
        first: dict[str, str | None] = {}
        for e in self.ws.journal[self.journal_start:]:
            first.setdefault(e["path"], e.get("before"))
        parts = []
        for path, before in first.items():
            full = T.Path(path)
            after = full.read_text(encoding="utf-8", errors="replace") if full.is_file() else ""
            d = T.short_diff(before or "", after, self.ws.rel(full), limit=limit)
            if d:
                parts.append(d)
        return "\n\n".join(parts)

    def strike(self, reason: str) -> bool:
        """D-094 C3: the first warning is a step-back note before the next call; the second ends the run as stuck
        (C4). Progress on the tests clears the count. True when the run ended."""
        self.strikes += 1
        self.rec.write("stuck_check", step=self.result.steps, reason=reason, strike=self.strikes)
        if self.strikes >= 2:
            self.finish_with("stuck", stuck_report(self, reason))
            return True
        self.think_next = True
        self.pending = (self.pending + "\n\n" if self.pending else "") + STEP_BACK_NOTE.format(reason=reason)
        self.emit(L.Event("note", {"text": f"not moving forward: {reason}", "ok": False}))
        return False

    def finish_with(self, status: str, summary: str) -> L.RunResult:
        if self.final is not None:
            return self.final
        ws, result = self.ws, self.result
        result.verified, result.not_verified = self.honest_lines()  # before a rollback empties the journal
        if status not in ("passed", "needs_env") and self.rollback:
            undone = T.rollback(ws.journal[self.journal_start:])
            del ws.journal[self.journal_start:]
            if undone:
                summary += f" Rolled back {undone} file change(s)."
                self.rec.write("rollback", files=undone)
        result.status, result.summary = status, summary
        result.seconds = time.monotonic() - self.t0
        result.changed = sorted(ws.changed)
        if status == "passed" and self.plan_task:
            result.outside = FG.outside_task(ws.journal[self.journal_start:], ws.root, self.task)
        self.rec.write("end", **result.to_json())
        self.emit(L.Event("done", result.to_json()))
        self.final = result
        return result

    def saw_tests(self, test: T.TestRun | None) -> None:
        """D-104 B2: the task's own test run, with how far the journal was then."""
        if test is not None:
            self.tested = (len(self.ws.journal), test)
            if test.passed:
                self.passed_at = len(self.ws.journal)

    def honest_lines(self) -> tuple[str, str]:
        """D-104 B2: Verified / Not verified for the end report, from the journal and the test runs."""
        from app.core import grounding
        entries = self.ws.journal
        start = self.journal_start
        last = None
        if self.tested is not None:
            at, run = self.tested
            last = (run.passed, run.summary, len(entries) > at)
        since = max(self.passed_at, start)
        files: list[str] = []
        for e in entries[since:]:
            try:
                rel = self.ws.rel(T.Path(e["path"]))
            except (ValueError, KeyError):
                continue
            if rel not in files:
                files.append(rel)
        return grounding.honest_report(last, files)

    def fresh_round_note(self, reason: str) -> str:
        self.round_no += 1
        self.think_next = True  # B4: a fresh round plans again
        note = L.handoff_note(self.task, self.ws, self.result.tests, self.round_no, reason)
        if self.last_ladder:
            note += "\n\nFrom the last round:" + self.last_ladder
            self.last_ladder = ""
        edits = dict(self.guard.edits)
        self.guard = self._new_guard()
        self.guard.edits = edits
        self.failing_runs = 0
        self.rec.write("fresh_round", round=self.round_no, reason=reason)
        self.emit(L.Event("note", {"text": f"fresh round {self.round_no}: {reason}"}))
        return note


class _Timed(BaseChatModel):
    """The summary model for SummarizationMiddleware: the same chat model with CodeMitra's call timeout and a trace
    row (purpose "compact", as the chat's compaction calls are), since every model call has a timeout and a trace."""
    inner: Any
    run: Any

    @property
    def _llm_type(self) -> str:
        return "codemitra-timed"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        from langchain_core.outputs import ChatGeneration, ChatResult
        run = self.run
        t0 = time.monotonic()
        try:
            reply = cancel.call(self.inner.invoke, list(messages), timeout=run.call_timeout,
                                what="the summary call")  # E-193
        except Exception as exc:
            run.rec.trace(list(messages), None, model=run.model_name, num_ctx=run.num_ctx, purpose="compact",
                          error=str(exc)[:500], engine=ENGINE)
            raise
        run.rec.trace(list(messages), reply, model=run.model_name, num_ctx=run.num_ctx,
                      seconds=time.monotonic() - t0, purpose="compact", engine=ENGINE)
        t_in, t_out = L._tokens(reply)  # a summary is part of the run's cost
        run.result.tokens_in += t_in
        run.result.tokens_out += t_out
        return ChatResult(generations=[ChatGeneration(message=reply)])


MIN_FALLBACK_RAM_GB = 11.0  # CLAUDE.md: free RAM >= 11-12 GB before a local model runs


class _LaptopFallback(BaseChatModel):
    """D-086 #8: the laptop model for ModelFallbackMiddleware when the remote (Kaggle) stops answering. It refuses,
    so the run fails loudly instead of running on a wrong context, when the history does not fit the laptop's
    context (Ollama would cut the start silently, L-001) or the laptop has less than MIN_FALLBACK_RAM_GB free."""
    inner: Any
    num_ctx: int
    run: Any = None

    @property
    def _llm_type(self) -> str:
        return "codemitra-laptop-fallback"

    @property
    def model(self) -> str:  # the name the records show
        return str(getattr(self.inner, "model", "") or "laptop")

    def bind_tools(self, tools, **kwargs):
        return _LaptopFallback(inner=self.inner.bind_tools(tools, **kwargs), num_ctx=self.num_ctx, run=self.run)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        from langchain_core.messages.utils import count_tokens_approximately
        from langchain_core.outputs import ChatGeneration, ChatResult
        from app.core import runinfo
        need = count_tokens_approximately(list(messages))
        if need > self.num_ctx * 0.9:
            raise RuntimeError(f"the laptop fallback cannot take this history: about {need:,} tokens, the laptop's "
                               f"context is {self.num_ctx:,}")
        free = runinfo.ram_free_gb()
        if free is not None and free < MIN_FALLBACK_RAM_GB:
            raise RuntimeError(f"the laptop fallback needs {MIN_FALLBACK_RAM_GB:.0f} GB free RAM; {free} GB is free")
        return ChatResult(generations=[ChatGeneration(message=self.inner.invoke(list(messages)))])


def checklist_on() -> bool:
    """D-086 #10: the tricky-inputs checklist instead of the generic edge round. Off until the spec benchmark measures
    it on its own (CODEMITRA_CHECKLIST=1 turns it on), so the engine comparison stays clean."""
    import os
    return (os.environ.get("CODEMITRA_CHECKLIST") or "").strip().lower() in ("1", "true", "on", "yes")


def extras_on() -> bool:
    """The model's self-checks before "done", off by default (CODEMITRA_LOOP_EXTRAS=1 turns them on):
    - the model sees its own diff once and confirms it (SWE-agent's review on submit, D-097);
    - a long request is shown again once (Mingbird check 7, D-102 P1).
    D-103: kept off on published evidence, not a run of ours: a small model checking its own work adds a call and
    little else (self-repair is limited by the model's own feedback, arXiv 2306.09896; our 7 of 9 false "done" on
    Polyglot); the finish gate's real test run is the check. The three other D-097 extras are always on now (D-103):
    the last KEEP_OBS outputs, the repeat-read note and the failure capsule."""
    import os
    return (os.environ.get("CODEMITRA_LOOP_EXTRAS") or "").strip().lower() in ("1", "true", "on", "yes")


KEEP_OBS = 5  # D-097, always on since D-103: tool outputs kept in full (SWE-agent last 5: +3.0; JetBrains 2508.21433:
#               hiding old outputs halves cost at the same solve rate)

REREAD_NOTE = ("[CodeMitra: '{path}' has not changed since you read it {ago} tool result(s) ago; that output is "
               "still above. Use it instead of reading again.]")

REVIEW_NOTE = ("[CodeMitra: the tests pass. Before this is done, review your change:\n\n{diff}\n\nIs every changed "
               "line needed for the task, and nothing else changed? If yes, call finish. If not, fix it, then "
               "run_tests.]")


def results_since(state, call_id: str | None) -> int | None:
    """How many tool results came after the one with `call_id` in the agent's history; None when it is not there any
    more (a fresh round removed everything, a summary replaced it) or there is none."""
    if not call_id:
        return None
    messages = (state or {}).get("messages", []) if isinstance(state, dict) else getattr(state, "messages", [])
    ids = [m.tool_call_id for m in messages if isinstance(m, ToolMessage)]
    return len(ids) - 1 - ids.index(call_id) if call_id in ids else None


def read_key(ws: T.Workspace, args: dict) -> tuple | None:
    """What makes two read_file calls the same: the file, its range and its modification time."""
    try:
        full = ws.path(str(args.get("path") or ""))
        return (ws.rel(full), int(args.get("start") or 1), int(args.get("end") or 0), full.stat().st_mtime)
    except (T.ToolError, OSError, ValueError, TypeError):
        return None


def is_remote(llm) -> bool:
    """The model answers from another machine (a Kaggle tunnel, a server), not this one."""
    from urllib.parse import urlparse
    url = str(getattr(llm, "base_url", "") or "")
    host = (urlparse(url).hostname or "").lower() if url else ""
    return bool(host) and host not in ("localhost", "127.0.0.1", "::1", "0.0.0.0")


def secret_guard():
    """D-086 #9: LangChain's PIIMiddleware with CodeMitra's secret patterns as its detector (scrub.secret_spans):
    before a remote model call, a key or token in your message or a tool result (a .env file read) becomes
    [REDACTED_SECRET], so it never leaves this machine. Local runs see everything, as before."""
    from langchain.agents.middleware import PIIMiddleware
    from app.core.scrub import secret_spans
    return PIIMiddleware("secret", detector=secret_spans, strategy="redact", apply_to_input=True,
                         apply_to_tool_results=True)


class _Plain:
    """A model that is not a LangChain chat model (the scripted test models): create_agent passes extra
    bind_tools arguments (tool_choice, ...) that it does not take."""

    def __init__(self, llm, specs: list[dict]):
        self.llm, self.specs = llm, specs
        self.model = getattr(llm, "model", "")

    def bind_tools(self, tools, **_kw):
        return self.llm.bind_tools(self.specs)  # CodeMitra's own spec dicts, as the classic loop binds them

    def invoke(self, messages, *a, **kw):
        return self.llm.invoke(messages)

    def __getattr__(self, name):
        return getattr(self.llm, name)


def _tools(run: _Run) -> list[StructuredTool]:
    """The workspace tools as LangChain tools; the schemas and descriptions are CodeMitra's (with the harness's)."""
    def make(spec: dict) -> StructuredTool:
        name = spec["name"]

        def fn(**kwargs: Any) -> str:
            output, test = L.run_tool(run.ws, name, kwargs)
            run.last_test = test
            return output

        schema = spec.get("parameters") or {"type": "object", "properties": {}}
        return StructuredTool.from_function(func=fn, name=name, description=spec.get("description", ""),
                                            args_schema=schema)
    return [make(s) for s in run.specs]


class MitraModel(AgentMiddleware):
    """Innermost around every model call: what the model gets, what it said, and the record of it."""

    def __init__(self, run: _Run):
        super().__init__()
        self.run = run

    def wrap_model_call(self, request, handler: Callable):
        run = self.run
        msgs = for_model(list(request.messages))  # E-133: old thinking is not sent back
        cleared = sum(1 for m in msgs if isinstance(m, ToolMessage) and str(m.content) == PLACEHOLDER)
        if cleared > run.cleared:
            run.rec.write("compact", dropped=cleared - run.cleared, tokens_in=0, by="ContextEditingMiddleware")
        run.cleared = cleared  # D-103: old output is cleared on every call (last KEEP_OBS kept), so no screen note
        model = request.model
        if isinstance(model, _LaptopFallback) and not run.on_fallback:  # D-086 #8: said once, recorded
            run.on_fallback = True
            run.rec.write("fallback", step=run.result.steps, model=model.model, by="ModelFallbackMiddleware")
            run.emit(L.Event("note", {"text": f"the remote stopped answering: this run goes on with the laptop "
                                              f"model {model.model}", "ok": False}))
        # D-094 B1/B2/B4: the call streams through a guard (repetition, thinking budget); thinking per step
        thinking = None
        if getattr(model, "reasoning", None) is True and run.think_policy == "plan_and_failures":
            thinking = run.think_next
        guard = SG.StreamGuard()
        sent = ([request.system_message] if request.system_message is not None else []) + msgs
        run.num_predict = self._fit(model, sent)
        req = request.override(messages=msgs, model=SG.with_guard(model, guard, thinking=thinking,
                                                                  num_predict=run.num_predict))
        t_call = time.monotonic()
        try:
            # LangChain keeps the run's config (callbacks, the graph's context) in contextvars: cancel.call carries
            # them over, and a call that times out stops at its next token instead of running on (E-193)
            try:
                response = cancel.call(handler, req, timeout=run.call_timeout, what="the model")
            except SG.LoopAbort as stop:
                response = self._answer_now(request, handler, msgs, model, stop, guard, sent)
        except Exception as exc:  # recorded per attempt; ModelRetryMiddleware (outside) decides on a retry
            if _parse_failure(exc) and run.cut_calls < MAX_CUT_CALLS:
                return self._cut_off(sent, str(exc), guard.tokens, t_call)
            run.rec.write("model_error", error=str(exc), attempt=run.attempt)
            run.attempt += 1
            run.rec.trace(sent, None, tools=run.specs, model=run.model_name, num_ctx=run.num_ctx,
                          step=run.result.steps, purpose="failed", error=str(exc)[:500],
                          harness_version=run.h.version, engine=ENGINE)
            run.emit(L.Event("note", {"text": f"model call failed: {exc}", "ok": False}))
            raise
        results = list(response.result)
        idx = next((i for i, m in enumerate(results) if isinstance(m, AIMessage)), None)
        if idx is None:
            return response
        reply = results[idx]
        run.attempt = 0
        run.think_next = False  # B4: think again only after a failure
        run.progress.note_call()  # C2
        run.result.steps += 1
        step = run.result.steps
        run.rec.trace(sent, reply, tools=run.specs, model=run.model_name, num_ctx=run.num_ctx,
                      seconds=time.monotonic() - t_call, step=step, harness_version=run.h.version, engine=ENGINE)
        t_in, t_out = L._tokens(reply)
        run.result.tokens_in += t_in
        run.result.tokens_out += t_out
        thinking = (getattr(reply, "additional_kwargs", None) or {}).get("reasoning_content", "")
        text = L._strip_think(reply.content if isinstance(reply.content, str) else "")
        if "<think>" in text and "</think>" not in text:  # D-102 P8 (Mingbird _semantically_empty): an unclosed
            text, _, rest = text.partition("<think>")       # <think> is thinking, not an answer
            thinking, text = thinking or rest, text.strip()
            run.rec.write("unclosed_think", step=step, chars=len(rest))
        run.parse_error = ""
        if not reply.tool_calls and (text or thinking):
            calls, run.parse_error = text_tool_calls(text, run.known) if text else ([], "")
            if not calls and not run.parse_error and thinking:
                calls, _ = text_tool_calls(thinking, run.known)
            if calls:  # the model wrote the call as text: it runs as a real call
                reply = AIMessage(content=reply.content, tool_calls=calls, id=reply.id,
                                  additional_kwargs=dict(getattr(reply, "additional_kwargs", None) or {}),
                                  usage_metadata=getattr(reply, "usage_metadata", None))
                results[idx] = reply
                run.rec.write("text_tool_calls", calls=calls)
        if not reply.tool_calls and run.cut_calls < MAX_CUT_CALLS and not run.parse_error:
            meta = getattr(reply, "response_metadata", None) or {}
            invalid = getattr(reply, "invalid_tool_calls", None) or []
            at_cap = str(meta.get("done_reason") or meta.get("finish_reason") or "") == "length"
            if invalid or (at_cap and _looks_like_call(text)):
                run.cut_calls += 1
                error = str((invalid[0] or {}).get("error") or "invalid arguments")[:160] if invalid else ""
                run.parse_error = (CUT_CAP_NOTE.format(cap=run.num_predict or "the")
                                   if at_cap else MALFORMED_NOTE.format(error=error))
                run.rec.write("cut_call", step=step, at_cap=at_cap, error=error)
        run.last_text = text
        run.rec.write("model", step=step, text=text, thinking=thinking[:4000], tool_calls=reply.tool_calls,
                      tokens_in=t_in, tokens_out=t_out)
        if thinking:
            run.emit(L.Event("think", {"tokens": len(thinking) // 4}))
        if text:
            run.emit(L.Event("say", {"text": text}))
        return ModelResponse(result=results, structured_response=getattr(response, "structured_response", None))

    def _cut_off(self, sent, error: str, tokens: int, t_call: float) -> ModelResponse:
        """D-102 P3: Ollama could not read the tool call. At the output cap: "write it in parts"; otherwise: "the same
        call fails again". The answer is an empty reply carrying the note (after_model sends it), never a pass."""
        run = self.run
        run.cut_calls += 1
        run.attempt = 0
        run.result.steps += 1
        run.result.tokens_out += tokens
        at_cap = bool(run.num_predict) and tokens >= int(run.num_predict * 0.95)
        run.parse_error = (CUT_CAP_NOTE.format(cap=run.num_predict) if at_cap
                           else MALFORMED_NOTE.format(error=error[:160]))
        run.rec.write("cut_call", step=run.result.steps, at_cap=at_cap, error=error[:300], tokens=tokens)
        run.rec.trace(sent, None, tools=run.specs, model=run.model_name, num_ctx=run.num_ctx, step=run.result.steps,
                      purpose="failed", error=error[:500], seconds=time.monotonic() - t_call,
                      harness_version=run.h.version, engine=ENGINE)
        run.emit(L.Event("note", {"text": "tool call cut off" if at_cap else "tool call could not be read",
                                  "ok": False}))
        return ModelResponse(result=[AIMessage(content="")], structured_response=None)

    def _fit(self, model, sent) -> int | None:
        """D-095: the output cap for this call (None = the model's own), recorded when it was lowered."""
        from langchain_core.messages.utils import count_tokens_approximately
        run = self.run
        cap = getattr(model, "num_predict", None)
        if not isinstance(cap, int):
            return None
        prompt = count_tokens_approximately(list(sent)) + len(json.dumps(run.specs)) // 4
        fitted = SG.fitted_output(prompt, run.num_ctx, cap)
        if fitted is not None:
            run.rec.write("output_cap", step=run.result.steps + 1, prompt_tokens=prompt, num_ctx=run.num_ctx,
                          cap=cap, fitted=fitted)
        return fitted

    def _answer_now(self, request, handler, msgs, model, stop: "SG.LoopAbort", guard: "SG.StreamGuard", sent):
        """B3: the stream guard stopped the call. Record it, then ask once more with thinking off and a note to act
        now. If that answer loops too, an empty reply goes back (the empty-answer rule handles it, never a pass)."""
        run = self.run
        run.loop_aborts += 1
        step = run.result.steps + 1
        run.result.tokens_out += guard.tokens  # what it generated before the stop is part of the cost
        run.rec.write("loop_abort", step=step, why=stop.why, part=stop.part, tokens=stop.tokens,
                      detail=stop.detail[:200], retry=False)
        run.rec.trace(sent, None, tools=run.specs, model=run.model_name, num_ctx=run.num_ctx, step=step,
                      purpose="loop_abort", error=str(stop)[:500], harness_version=run.h.version, engine=ENGINE)
        run.emit(L.Event("note", {"text": f"stopped a model call: its {stop.part} {stop.why} "
                                          f"({stop.tokens} tokens); asking again without thinking", "ok": False}))
        again = SG.StreamGuard(budget=None)
        retry = request.override(messages=msgs + stop.retry_messages(),  # D-095: a budget stop carries the thinking
                                 model=SG.with_guard(model, again, thinking=False, num_predict=run.num_predict))
        try:
            return cancel.call(handler, retry, timeout=run.call_timeout, what="the model")
        except SG.LoopAbort as second:
            run.loop_aborts += 1
            run.result.tokens_out += again.tokens
            run.rec.write("loop_abort", step=step, why=second.why, part=second.part, tokens=second.tokens,
                          detail=second.detail[:200], retry=True)
            return ModelResponse(result=[AIMessage(content="")], structured_response=None)


BUDGET_FIRST = (" Use them to land a working change: this is not a reason to stop early, and never call work done "
                "when it is not.")


def budget_note(run: "_Run") -> str:
    """D-095 (Qoder harness in Qwen Code 1.0): the model sees how many model calls it has left after every tool
    result; the first time with why. Before this the 20-call budget was only mentioned once it was spent."""
    left = max(run.max_steps - run.result.steps, 0)
    first = not run.budget_told
    run.budget_told = True
    return f"\n[CodeMitra: {left} model call{'s' if left != 1 else ''} left.{BUDGET_FIRST if first else ''}]"


def think_policy() -> str:
    """D-094 B4: "plan_and_failures" (default): a thinking model thinks on the first call and on the call after a
    failed test run or a refused finish, and answers without thinking otherwise (Aider ran Qwen3 with thinking off);
    "always": every call thinks (the behaviour before D-094). CODEMITRA_THINK_POLICY picks one, for A/B runs."""
    import os
    value = (os.environ.get("CODEMITRA_THINK_POLICY") or "plan_and_failures").strip().lower()
    return value if value in ("always", "plan_and_failures") else "plan_and_failures"


class MitraEnd(AgentMiddleware):
    """First before every model call: a task the gate has ended stops here, before SummarizationMiddleware could
    spend a model call on a summary nobody needs."""

    def __init__(self, run: _Run):
        super().__init__()
        self.run = run

    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime) -> dict | None:
        return {"jump_to": "end"} if self.run.final is not None else None


class MitraControl(AgentMiddleware):
    """CodeMitra's finish gate and loop rules around LangGraph's model and tool nodes."""

    def __init__(self, run: _Run):
        super().__init__()
        self.run = run

    @hook_config(can_jump_to=["end"])
    def before_model(self, state, runtime) -> dict | None:
        run = self.run
        if run.final is not None:
            return {"jump_to": "end"}
        messages = state["messages"]
        if run.n_messages and len(messages) < run.n_messages:  # SummarizationMiddleware replaced the history
            run.rec.write("summarize", before=run.n_messages, after=len(messages), by="SummarizationMiddleware")
            run.emit(L.Event("note", {"text": "context full: the older history was summarized"}))
            run.n_messages = len(messages)
            facts = L.handoff_note(run.task, run.ws, run.result.tests, run.round_no, "the context was full")
            return {"messages": [L.HumanMessage(content="[CodeMitra: facts from the records]\n" + facts)]}
        if run.failing_runs >= run.fresh_round_after:
            if run.round_no >= run.max_rounds:
                run.finish_with("failed", f"Tests still fail after {run.round_no} rounds "
                                          f"({run.result.tests.summary if run.result.tests else 'no test run'}).")
                return {"jump_to": "end"}
            note = run.fresh_round_note(f"the tests failed {run.failing_runs} times in a row")
            if run.pending:  # D-094 C3: a step-back warning given at the same moment is kept, not dropped
                note += "\n\n" + run.pending
            run.pending = ""
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), L.HumanMessage(content=note)]}
        stalled = run.progress.calls_since_progress
        if stalled >= NO_PROGRESS_CALLS and stalled >= run.struck_at + NO_PROGRESS_CALLS:  # C2
            run.struck_at = stalled
            if run.strike(f"{stalled} model calls without the tests getting better"):
                return {"jump_to": "end"}
        if run.pending:
            note, run.pending = run.pending, ""
            return {"messages": [L.HumanMessage(content=note)]}
        return None

    @hook_config(can_jump_to=["model", "end"])
    def after_model(self, state, runtime) -> dict | None:
        run = self.run
        run.n_messages = len(state["messages"])
        if run.final is not None:
            return {"jump_to": "end"}
        last = state["messages"][-1] if state["messages"] else None
        if not isinstance(last, AIMessage) or last.tool_calls:
            run.empty_replies = 0 if isinstance(last, AIMessage) else run.empty_replies
            return None
        if run.parse_error:
            note, run.parse_error = run.parse_error, ""
            return {"messages": [L.HumanMessage(content=note)], "jump_to": "model"}
        if run.review_pending:  # D-097: an answer in words to the review is a yes; the tests passed and nothing changed
            run.finish_with("passed", run.last_text or "Tests pass; the change was reviewed.")
            return {"jump_to": "end"}
        run.empty_replies += 1
        if run.empty_replies >= 3:
            run.finish_with("stopped", "The model stopped using tools before the tests passed.")
            return {"jump_to": "end"}
        if run.empty_replies == 2 and run.round_no < run.max_rounds:
            # D-102 P8 (Mingbird: a reminder, then a context reset): a model that keeps answering without tools has
            # often lost the thread in a long history; a fresh round with the facts is its way back
            run.rec.write("empty_reset", step=run.result.steps)
            note = run.fresh_round_note("the model answered twice without using a tool")
            return {"messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), L.HumanMessage(content=note)],
                    "jump_to": "model"}
        return {"messages": [L.HumanMessage(content=(
            "Use the tools to continue: change the code, then run_tests. Call finish only when the tests pass."))],
            "jump_to": "model"}

    def wrap_tool_call(self, request, handler: Callable):
        run, ws = self.run, self.run.ws
        tc = request.tool_call
        name, args, tid = tc["name"], tc.get("args") or {}, tc["id"]
        schema = next((s.get("parameters") for s in run.specs if s["name"] == name), None)
        fixed, notes = coerce(args, schema or {})
        if notes:  # D-104 B3: "5" for an integer and the like, fixed before the call runs
            args = fixed
            request = request.override(tool_call={**tc, "args": fixed})
            run.rec.write("arg_fix", step=run.result.steps, tool=name, notes=notes)
        if run.final is not None:  # an earlier call in the same reply ended the task
            return L.ToolMessage(content="(not run: the task already ended)", tool_call_id=tid, name=name)
        if name == "finish":
            return self._finish(args, tid)
        run.emit(L.Event("tool", {"name": name, "args": args}))
        refused = run.guard.before(name, args)
        key = read_key(ws, args) if name == "read_file" else None  # D-103: always on
        ago = results_since(request.state, run.reads.get(key)) if key else None
        if not refused and ago is not None and ago + 1 < KEEP_OBS:  # D-097: still in full view at the next call
            refused = REREAD_NOTE.format(path=key[0], ago=ago + 1)
            run.rec.write("reread_note", step=run.result.steps, path=key[0])
        if name != "run_tests":  # D-097 review: anything but a test run after the review note needs a new check
            run.review_pending = False
        t_tool = time.monotonic()
        test = None
        if refused:
            output = refused
        elif request.tool is None or name not in run.known:
            output, test = L.run_tool(ws, name, args)  # the unknown-tool note names the real tools
        else:
            run.last_test = None
            msg = handler(request)
            output = msg.content if isinstance(msg.content, str) else str(msg.content)
            test = run.last_test
        tool_s = round(time.monotonic() - t_tool, 3)
        run.saw_tests(test)
        run.tools_used[name] = run.tools_used.get(name, 0) + 1
        if key and not refused and not output.startswith("✗"):
            run.reads[key] = tid
        shown = output  # what the model gets; the record and the environment check keep the whole output
        if test is not None and not test.passed:  # D-097, always on since D-103: the capsule first, then the tail
            cap = T.capsule(test.raw)
            if cap:
                shown = f"Failing, in short:\n{cap}\n\nThe end of the output:\n{output[-1500:]}"
        if test is not None and run.progress.note_tests(*test_counts(test.summary)):
            run.strikes, run.struck_at = 0, 0  # C3: the tests got better, the warnings start again
        ok = test.passed if test is not None else not output.startswith("✗")
        run.emit(L.Event("result", {"name": name, "args": args, "ok": ok, "output": output}))
        run.rec.write("tool", step=run.result.steps, name=name, args=args, ok=ok, output=output[:4000],
                      output_chars=len(output), seconds=tool_s)
        if len(output) > 4000:
            run.rec.tool_output(output, step=run.result.steps, name=name)
        module = FG.missing_module(output, ws.root, declared=run.declared) if name == "run_tests" and not ok else ""
        if module:
            run.rec.write("gate", check="environment", step=run.result.steps, module=module)
            run.result.needs = module
            run.result.tests = test
            run.finish_with("needs_env", f"`{module}` is not installed for the project's Python: install it, "
                                         f"then run this task again.")
            return L.ToolMessage(content=output, tool_call_id=tid, name=name)
        ladder = run.guard.hint(name, args, output, ok)
        run.last_ladder = ladder or run.last_ladder
        if ladder:
            run.rec.write("loop_guard", step=run.result.steps, check=run.guard.last, tool=name,
                          path=str(args.get("path", ""))[:200])
        elif refused and run.guard.last:
            run.rec.write("loop_guard", step=run.result.steps, check=run.guard.last, tool=name)
        reply = L.ToolMessage(content=shown + ladder + budget_note(run), tool_call_id=tid, name=name)
        repeats = run.cycles.add(name, args)  # C1
        if repeats >= CYCLE_STOP or (repeats == CYCLE_WARN and not (test is not None and test.passed)):
            if run.strike(run.cycles.detail) or repeats >= CYCLE_STOP:
                if run.final is None:
                    run.finish_with("stuck", stuck_report(run, run.cycles.detail))
                return reply
        if test is not None:
            run.result.tests = test
            run.emit(L.Event("tests", {"passed": test.passed, "summary": test.summary}))
            if test.passed:
                run.pending = run.before_done(scoped=bool(args.get("path") or args.get("keyword")
                                                          or args.get("folder")), said=run.last_text)
                if not run.pending:
                    if run.result.tests is not test:
                        run.emit(L.Event("tests", {"passed": True, "summary": run.result.tests.summary}))
                    run.finish_with("passed", run.last_text or f"Tests pass: {test.summary}")
                return reply
            if test_counts(test.summary) == (None, None):  # E-279: the filter selected no test ("1 deselected")
                return L.ToolMessage(content=str(reply.content) + "\n\n[CodeMitra: no test ran: that path or keyword "
                                     "selects nothing. Check the test file and the test names, then run_tests again.]",
                                     tool_call_id=tid, name=name)
            run.failing_runs += 1
            run.think_next = True  # B4
        stop = run.guard.after(name, output, ok)
        if stop:
            run.finish_with("stopped", stop)
        return reply

    def _finish(self, args: dict, tid: str) -> ToolMessage:
        run, ws = self.run, self.run.ws
        test = T.run_tests(ws)
        run.result.tests = test
        run.saw_tests(test)
        run.emit(L.Event("tests", {"passed": test.passed, "summary": test.summary}))
        run.rec.write("tests", passed=test.passed, summary=test.summary, full=test.full_path)
        if test.passed:
            note = run.before_done(said=str(args.get("summary") or "") + "\n" + run.last_text)
            if note:  # E-164 scope, E-167 earlier checks, E-166 edge cases: before "done"
                run.think_next = True  # B4
                return L.ToolMessage(content=note, tool_call_id=tid, name="finish")
            run.finish_with("passed", str(args.get("summary") or run.last_text or "Tests pass."))
            return L.ToolMessage(content="Tests pass. Done.", tool_call_id=tid, name="finish")
        module = FG.missing_module(test.output, ws.root, declared=run.declared)
        if module:
            run.rec.write("gate", check="environment", step=run.result.steps, module=module)
            run.result.needs = module
            run.finish_with("needs_env", f"`{module}` is not installed for the project's Python: install it, then "
                                         f"run this task again ({test.summary}).")
            return L.ToolMessage(content=test.output, tool_call_id=tid, name="finish")
        run.failed_finishes += 1
        run.think_next = True  # B4
        if run.failed_finishes >= run.max_failed_finishes:
            run.finish_with("failed", f"Called finish {run.failed_finishes} times with failing tests ({test.summary}).")
        return L.ToolMessage(content=(f"✗ Not done: the tests still fail ({test.summary}).\n\n{test.output}\n\n"
                                    "Fix the code and run_tests."), tool_call_id=tid, name="finish")


KEEP_TOOLS = L.KEEP_RECENT // 2  # tool results ContextEditingMiddleware keeps in full (about KEEP_RECENT messages)


def cleared_tokens(messages, keep: int = KEEP_TOOLS) -> int:
    """The history's size as the model sees it after ContextEditingMiddleware (old tool results = the placeholder).
    SummarizationMiddleware counts with this, so it runs only when clearing old output is not enough: a summary
    costs a model call, clearing costs nothing."""
    from langchain_core.messages.utils import count_tokens_approximately
    msgs = list(messages)
    tool_idx = [i for i, m in enumerate(msgs) if isinstance(m, ToolMessage)]
    old = set(tool_idx[:-keep]) if len(tool_idx) > keep else set()
    view = [ToolMessage(content=PLACEHOLDER, tool_call_id=m.tool_call_id) if i in old else m
            for i, m in enumerate(msgs)]
    return count_tokens_approximately(view)


def solve(task: str, ws: T.Workspace, llm, *, max_steps: int | None = None, max_failed_finishes: int = 3,
          num_ctx: int = 65536, on_event: Callable[[L.Event], None] | None = None, record_path: Path | None = None,
          context: str = "", call_timeout: float = L.CALL_TIMEOUT_S, fresh_round_after: int | None = None,
          max_rounds: int = 3, rollback: bool = False, harness=None, record_ctx: dict | None = None,
          edge_cases: bool = False, keep_checks: list[tuple[str, str]] | None = None,
          fallback_llm=None, fallback_ctx: int = 0) -> L.RunResult:
    """`loop.solve` on create_agent + middleware. Same arguments and result."""
    emit = on_event or (lambda e: None)
    h = harness if harness is not None else H.load()
    max_steps = max_steps or h.limit("solve_max_steps")
    fresh_round_after = fresh_round_after or h.limit("fresh_round_after")
    system_prompt = H.apply_prompt(L.SYSTEM_PROMPT, h)
    specs = H.apply_tools(T.TOOL_SPECS, h)
    rec = L.Recorder(record_path)
    rec.ctx.update(record_ctx or {})
    from app.core import runinfo
    rec.write("start", task=task, test_command=ws.test_command, workspace=str(ws.root), max_steps=max_steps,
              harness_version=h.version, code_version=runinfo.code_version(), ram_free_gb=runinfo.ram_free_gb(),
              model=str(getattr(llm, "model", "") or ""), num_ctx=num_ctx, engine=ENGINE)
    run = _Run(task, ws, llm, h, rec, emit, max_steps=max_steps, max_failed_finishes=max_failed_finishes,
               num_ctx=num_ctx, context=context, call_timeout=call_timeout, fresh_round_after=fresh_round_after,
               max_rounds=max_rounds, rollback=rollback, plan_task=bool((record_ctx or {}).get("task_id")),
               edge_cases=edge_cases, keep_checks=keep_checks, specs=specs)
    summarize = ([SummarizationMiddleware(model=_Timed(inner=llm, run=run), trigger=("tokens", int(num_ctx * L.FRESH_AT)),
                                          keep=("messages", L.KEEP_RECENT), summary_prompt=SUMMARY_PROMPT,
                                          token_counter=lambda m: cleared_tokens(m, KEEP_OBS))]
                 if isinstance(llm, BaseChatModel) else [])  # a scripted test model cannot summarize
    middleware = [
        ModelCallLimitMiddleware(run_limit=max_steps, exit_behavior="end"),
        MitraEnd(run),
        *summarize,
        MitraControl(run),
        *([secret_guard()] if is_remote(llm) else []),
        ContextEditingMiddleware(edits=[ClearToolUsesEdit(trigger=0, keep=KEEP_OBS,  # D-103: always the last 5
                                                          placeholder=PLACEHOLDER)]),
        *([ModelFallbackMiddleware(_LaptopFallback(inner=fallback_llm, num_ctx=fallback_ctx or num_ctx, run=run))]
          if fallback_llm is not None else []),
        ModelRetryMiddleware(max_retries=1, retry_on=(Exception,), on_failure="error", initial_delay=1.0,
                             jitter=False),
        MitraModel(run),
    ]
    agent = create_agent(llm if isinstance(llm, BaseChatModel) else _Plain(llm, specs), tools=_tools(run), system_prompt=SystemMessage(content=system_prompt),
                         middleware=middleware)
    files = T.list_files(ws)
    user = (f"Task:\n{task}\n\n" + (f"{context}\n\n" if context else "")
            + f"Test command: {ws.test_command}\n\nFiles in the project:\n{files}")
    try:
        agent.invoke({"messages": [L.HumanMessage(content=user)]},
                     # LangGraph's tool node runs a reply's calls in parallel threads; CodeMitra's are a sequence
                     # (write, then run_tests) and its gate state is not thread-safe: one at a time, in order
                     config={"recursion_limit": max_steps * 12 + 50, "max_concurrency": 1})
    except Exception as exc:  # noqa: BLE001 - a failed run is reported, never a crash
        if run.final is None:
            from langgraph.errors import GraphRecursionError
            if isinstance(exc, GraphRecursionError):
                return run.finish_with("stuck", stuck_report(run, f"the step limit ({max_steps}) was reached"))
            name = type(exc).__name__
            if (isinstance(exc, (ConnectionError, TimeoutError)) or "connect" in name.lower()
                    or "timeout" in name.lower() or name in ("ResponseError", "RemoteProtocolError", "ReadError")):
                return run.finish_with("error", f"The model call failed twice ({name}: {exc}). Is Ollama running?")
            import traceback  # audit B3 #12: anything else is a bug here, not the model server
            run.rec.write("crash", error=f"{name}: {exc}", traceback="".join(traceback.format_exception(exc))[-4000:])
            return run.finish_with("error", f"The run failed with {name}: {exc} (not a connection problem; the "
                                            "traceback is in the run record).")
    if run.final is None and run.review_pending and run.result.tests is not None and run.result.tests.passed:
        return run.finish_with("passed", run.last_text or "Tests pass; the review step was not reached.")  # D-097
    if run.final is None:
        if run.result.steps >= max_steps:  # C5: the call budget is spent; say where it stands
            return run.finish_with("stuck", stuck_report(run, f"the step limit ({max_steps}) was reached"))
        return run.finish_with("stopped", "The model stopped using tools before the tests passed.")
    return run.final
