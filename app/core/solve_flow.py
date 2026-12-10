"""D-094 step 3: `solve` as fixed LangGraph flows. `solve()` picks one (D-096): a failing test goes to the fix flow
(fix_flow.py); a task on one source file goes to the build flow below (D1-D6, E1-E5, F1-F3).

The first Polyglot run (HARNESS_RESEARCH.md) showed the free tool loop failing a 9B model three ways: ~35 calls per
exercise, own tests that were wrong in 12 of 14 sets (it guessed the interface, then bent correct code to its guesses),
and "done" on those wrong tests (false done 7 of 9). Agentless, Aider, AlphaCodium and the LangGraph code assistant
(references/mistral-cookbook-langgraph-code-assistant) use fixed steps instead; the model only writes text and the
harness does every check:

    interface (code)  ->  anchors (model)  ->  code (model)  ->  check (code)  ->  test (code)
                                                   ^                                   |
                                                   +-------- repair (model) <----------+   at most MAX_REPAIRS
    -> done (code: fresh run, file reopened)  |  stuck (report)

- D2/D4: the starter file's names and arguments are read with `ast` and every new version is checked against them.
- E1/E2/E3: the tests are written once, from the task alone, before any code; a test counts only when its comment
  quotes the task's own words (an "anchor"); the harness writes the file and the model never edits it.
- E5: what the task does not say is written down as an assumption, never tested as fact.
- D3/D5/D6: the model writes the whole file; the harness runs the tests; each step gets only the task, the code and
  the last error, not a growing history.
- F1-F3: done only after a fresh test run with the file read back from disk; the summary says what was verified,
  what was assumed and what no test covers.
"""
from __future__ import annotations

import ast
import re
import time
from dataclasses import dataclass, field
from typing import Callable, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage

from app.core import cancel
from app.core import loop as L
from app.core import stream_guard as SG
from app.core import tools as T

ENGINE = "flow"
MAX_REPAIRS = 3
ANCHOR_FILE = "tests/test_task_anchors.py"
MIN_QUOTE = 8  # characters: a shorter "quote" proves nothing


# ── D2 / D4: the interface ────────────────────────────────────────────────────────────────────────────────────

@dataclass
class Interface:
    path: str
    functions: dict[str, list[str]] = field(default_factory=dict)        # name -> argument names
    classes: dict[str, dict[str, list[str]]] = field(default_factory=dict)  # class -> method -> argument names

    def names(self) -> list[str]:
        out = list(self.functions)
        for c, methods in self.classes.items():
            out.append(c)
            out += [f"{c}.{m}" for m in methods]
        return out

    def describe(self) -> str:
        lines = [f"def {n}({', '.join(a)})" for n, a in self.functions.items()]
        for c, methods in self.classes.items():
            lines.append(f"class {c}:")
            lines += [f"    def {m}({', '.join(a)})" for m, a in methods.items()]
        return "\n".join(lines) or "(no functions or classes yet)"


def _args(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    a = fn.args
    return [x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs]] + ([f"*{a.vararg.arg}"] if a.vararg else []) \
        + ([f"**{a.kwarg.arg}"] if a.kwarg else [])


def read_interface(path: str, source: str) -> Interface:
    """D2: the top-level functions and classes (with their methods) of a Python file. A file that does not parse
    gives an empty interface."""
    iface = Interface(path)
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return iface
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            iface.functions[node.name] = _args(node)
        elif isinstance(node, ast.ClassDef):
            iface.classes[node.name] = {m.name: _args(m) for m in node.body
                                        if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))}
    return iface


def check_interface(want: Interface, source: str) -> list[str]:
    """D4: problems with a new version of the file: it does not parse, or a name or argument of the starter file is
    missing or renamed. Extra functions and extra arguments with defaults are fine."""
    try:
        ast.parse(source)
    except SyntaxError as exc:
        return [f"the file does not parse: line {exc.lineno}: {exc.msg}"]
    have = read_interface(want.path, source)
    problems = []
    for name, args in want.functions.items():
        if name not in have.functions:
            problems.append(f"function `{name}` is missing")
        elif have.functions[name][:len(args)] != args:
            problems.append(f"`{name}` must take ({', '.join(args)}), not ({', '.join(have.functions[name])})")
    for cls, methods in want.classes.items():
        if cls not in have.classes:
            problems.append(f"class `{cls}` is missing")
            continue
        for m, args in methods.items():
            got = have.classes[cls].get(m)
            if got is None:
                problems.append(f"method `{cls}.{m}` is missing")
            elif got[:len(args)] != args:
                problems.append(f"`{cls}.{m}` must take ({', '.join(args)}), not ({', '.join(got)})")
    return problems


def target_file(ws: T.Workspace) -> str | None:
    """The one source file a flow task works on: the only non-test .py file at the top of the project. None when
    there are several (the free loop handles those)."""
    found = [p for p in sorted(ws.root.glob("*.py"))
             if not p.name.startswith("test_") and not p.name.endswith("_test.py") and p.name != "conftest.py"]
    return ws.rel(found[0]) if len(found) == 1 else None


# ── E1 / E2 / E5: anchors from the task ───────────────────────────────────────────────────────────────────────

_QUOTE = re.compile(r'#\s*"([^"]{%d,})"' % MIN_QUOTE)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def anchored_tests(test_source: str, task: str) -> tuple[str, list[str], list[str]]:
    """E1: keep the test functions whose comments quote the task's own words; drop the rest. Returns (the kept
    module source, kept test names, dropped test names). A module that does not parse keeps nothing."""
    try:
        tree = ast.parse(test_source)
    except SyntaxError:
        return "", [], []
    lines = test_source.splitlines()
    said = _norm(task)
    keep_nodes, kept, dropped = [], [], []

    def is_test(n) -> bool:
        return isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")

    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            body = []
            for m in node.body:
                if not is_test(m):
                    body.append(m)
                elif _quotes_task(lines, m, said):
                    body.append(m)
                    kept.append(f"{node.name}.{m.name}")
                else:
                    dropped.append(f"{node.name}.{m.name}")
            if any(is_test(m) for m in body):
                node.body = body
                keep_nodes.append(node)
        elif is_test(node):
            if _quotes_task(lines, node, said):
                keep_nodes.append(node)
                kept.append(node.name)
            else:
                dropped.append(node.name)
        else:
            keep_nodes.append(node)  # imports, helpers, constants
    if not kept:
        return "", [], dropped
    tree.body = keep_nodes
    return ast.unparse(tree) + "\n", kept, dropped


def _quotes_task(lines: list[str], node: ast.AST, said: str) -> bool:
    start = max(0, node.lineno - 3)  # a quote may sit just above the def
    body = "\n".join(lines[start:node.end_lineno or node.lineno])
    return any(_norm(q) in said for q in _QUOTE.findall(body))


def assumptions(text: str) -> list[str]:
    return [m.strip() for m in re.findall(r"^\s*(?:#\s*)?ASSUMPTION:\s*(.+)$", text or "", flags=re.M)][:10]


def code_block(text: str) -> str:
    """The last ```python block of a reply (the whole file), or "" when there is none."""
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", text or "", flags=re.S)
    return blocks[-1].rstrip() + "\n" if blocks else ""


# ── prompts (short: each step gets only what it needs, D6) ───────────────────────────────────────────────────────

SYSTEM = ("You are CodeMitra, a careful Python programmer. Follow the instructions exactly. Answer with the code "
          "block asked for and nothing else unless asked.")

ANCHORS_PROMPT = """Task:
{task}

The code to test is `{module}` with this interface (keep these names and arguments):
{interface}

Write a pytest file that checks ONLY what the task text states: its examples and its explicit rules.
- Above each assert, a comment quoting the task's exact words it checks, in double quotes: # "exact words from the task"
- Use only the names in the interface. Import them with: from {module_name} import ...
- Do not test what the task does not say (return type details, exact error messages, extra behaviour).
After the code block, list each thing you had to assume that the task does not say, one per line:
ASSUMPTION: ...

Reply with one ```python block (the whole test file), then the ASSUMPTION lines."""

CODE_PROMPT = """Task:
{task}

File to write: `{path}`. Keep every name and argument of this interface:
{interface}

Current content of `{path}`:
```python
{current}
```
{tests}
Write the complete new content of `{path}`. Reply with one ```python block containing the whole file."""

REPAIR_PROMPT = """Task:
{task}

Interface to keep:
{interface}

Your current `{path}`:
```python
{current}
```

It does not work yet:
{problem}

Find the cause in the code (the checks quote the task and are correct; do not argue with them) and write the
complete fixed `{path}`. Reply with one ```python block containing the whole file."""


# ── the flow ───────────────────────────────────────────────────────────────────────────────────────────────────

class FlowState(TypedDict, total=False):
    code: str
    problem: str
    repairs: int
    outcome: str


class FlowRun:
    """What every fixed flow shares (the build flow here, the fix flow in fix_flow.py): one guarded model call, a
    recorded write, the ending. Per-run state (a run object, not module globals)."""

    system = SYSTEM

    def __init__(self, task: str, ws: T.Workspace, llm, rec: L.Recorder, emit, *, num_ctx: int,
                 call_timeout: float):
        self.task, self.ws, self.llm, self.rec, self.emit = task, ws, llm, rec, emit
        self.num_ctx, self.call_timeout = num_ctx, call_timeout
        self.result = L.RunResult(status="stopped", summary="", record_path=str(rec.path or ""))
        self.model_name = str(getattr(llm, "model", "") or "")
        self.loop_aborts = 0
        self.originals: dict[str, str | None] = {}  # D-104 B2: each written file as it was before the first write
        self.t0 = time.monotonic()

    # one model call: streamed through the loop guard (B1-B3), thinking per step (B4), recorded and timed
    def ask(self, prompt: str, *, thinking: bool | None, purpose: str) -> str:
        msgs = [SystemMessage(content=self.system), HumanMessage(content=prompt)]
        think = thinking if getattr(self.llm, "reasoning", None) is True else None
        for attempt in (1, 2):
            guard = SG.StreamGuard(budget=SG.THINK_BUDGET_TOKENS if attempt == 1 else None)
            model = SG.with_guard(self.llm, guard, thinking=think if attempt == 1 else (False if think is not None
                                                                                          else None))
            t0 = time.monotonic()
            try:
                reply = cancel.call(model.invoke, msgs, timeout=self.call_timeout, what="the model")
            except SG.LoopAbort as stop:
                self.loop_aborts += 1
                self.result.tokens_out += guard.tokens
                self.rec.write("loop_abort", step=self.result.steps + 1, why=stop.why, part=stop.part,
                               tokens=stop.tokens, detail=stop.detail[:200], retry=attempt == 2, purpose=purpose)
                self.emit(L.Event("note", {"text": f"stopped a model call: its {stop.part} {stop.why}", "ok": False}))
                if attempt == 2:
                    return ""
                msgs = msgs + [HumanMessage(content=m.content.replace("make the one tool call that moves the task "
                                                                      "forward", "write the code block now"))
                               if isinstance(m, HumanMessage) else m
                               for m in stop.retry_messages()]  # D-095: a budget stop carries the thinking
                continue
            self.result.steps += 1
            t_in, t_out = L._tokens(reply)
            self.result.tokens_in += t_in
            self.result.tokens_out += t_out
            self.rec.trace(msgs, reply, model=self.model_name, num_ctx=self.num_ctx, seconds=time.monotonic() - t0,
                           step=self.result.steps, purpose=purpose, engine=ENGINE)
            text = reply.content if isinstance(reply.content, str) else str(reply.content)
            thinking_text = (getattr(reply, "additional_kwargs", None) or {}).get("reasoning_content", "")
            self.rec.write("model", step=self.result.steps, purpose=purpose, text=text[:4000],
                           thinking=thinking_text[:4000], tokens_in=t_in, tokens_out=t_out)
            if thinking_text:
                self.emit(L.Event("think", {"tokens": len(thinking_text) // 4}))
            return text
        return ""

    def write(self, rel: str, content: str) -> None:
        full = self.ws.path(rel)
        full.parent.mkdir(parents=True, exist_ok=True)
        old = full.read_text(encoding="utf-8", errors="replace") if full.is_file() else None
        self.originals.setdefault(self.ws.rel(full), old)
        full.write_text(content, encoding="utf-8")
        self.ws.changed.add(self.ws.rel(full))
        self.ws.seen[self.ws.rel(full)] = full.stat().st_mtime
        if self.ws.journal is not None:
            self.ws.journal.append({"kind": "create_file", "path": str(full), "existed": old is not None,
                                    "before": old, "after": content})  # audit #2: /undo skips entries with no kind
        self.rec.write("write", path=rel, chars=len(content), by="flow")
        self.emit(L.Event("tool", {"name": "write_file", "args": {"path": rel}}))

    def really_changed(self) -> list[str]:
        """The files whose content now differs from before the run (an attempt taken back is no change)."""
        def now(rel: str) -> str | None:
            full = self.ws.path(rel)
            return full.read_text(encoding="utf-8", errors="replace") if full.is_file() else None
        return sorted(rel for rel, before in self.originals.items() if now(rel) != before)

    def honest(self, run: T.TestRun | None) -> None:
        """D-104 B2: Verified / Not verified for the end report, from the records. `run` must match the code on disk
        (None: no test checked it). A file counts as changed only if it differs from before the run: the fix flow
        takes back attempts that did not help, so those are no change."""
        from app.core import grounding

        changed = self.really_changed()
        last = None if run is None else (run.passed, run.summary, False)
        self.result.verified, self.result.not_verified = grounding.honest_report(
            last, [] if run is not None and run.passed else changed)

    def finish(self, status: str, summary: str) -> L.RunResult:
        r = self.result
        r.status, r.summary = status, summary
        r.seconds = time.monotonic() - self.t0
        r.changed = sorted(self.ws.changed)
        self.rec.write("end", **r.to_json(), loop_aborts=self.loop_aborts)
        self.emit(L.Event("done", r.to_json()))
        return r


class _Flow(FlowRun):
    """The build flow: a task on one source file, checked by tests that quote the task."""

    def __init__(self, task: str, ws: T.Workspace, llm, rec: L.Recorder, emit, *, path: str, num_ctx: int,
                 call_timeout: float):
        super().__init__(task, ws, llm, rec, emit, num_ctx=num_ctx, call_timeout=call_timeout)
        self.path = path
        self.full = ws.path(path)
        self.start_source = self.full.read_text(encoding="utf-8", errors="replace")
        self.iface = read_interface(path, self.start_source)
        self.module_name = self.full.stem
        self.anchor_names: list[str] = []
        self.dropped: list[str] = []
        self.assumed: list[str] = []
        self.anchor_source = ""

    # nodes ─────────────────────────────────────────────────────────────────────────────────────────────────
    def anchors(self, state: FlowState) -> FlowState:
        """E1/E2/E3/E5: tests from the task alone, before any code; only quoted ones are kept; written once."""
        reply = self.ask(ANCHORS_PROMPT.format(task=self.task, module=self.path, module_name=self.module_name,
                                               interface=self.iface.describe()), thinking=True, purpose="anchors")
        self.assumed = assumptions(reply)
        source, self.anchor_names, self.dropped = anchored_tests(code_block(reply), self.task)
        self.rec.write("anchors", kept=self.anchor_names, dropped=self.dropped, assumed=self.assumed)
        if source:
            self.anchor_source = source
            self.write(ANCHOR_FILE, source)
        return {}

    def code(self, state: FlowState) -> FlowState:
        tests = (f"\nThese checks (from the task's own words) must pass:\n```python\n{self.anchor_source}```\n"
                 if self.anchor_source else "")
        reply = self.ask(CODE_PROMPT.format(task=self.task, path=self.path, interface=self.iface.describe(),
                                            current=self.start_source.rstrip(), tests=tests),
                         thinking=True, purpose="code")
        return self._take(reply, state)

    def repair(self, state: FlowState) -> FlowState:
        reply = self.ask(REPAIR_PROMPT.format(task=self.task, path=self.path, interface=self.iface.describe(),
                                              current=(state.get("code") or self.start_source).rstrip(),
                                              problem=state.get("problem", "")[:3000]),
                         thinking=True, purpose="repair")  # B4: think after a failure
        out = self._take(reply, state)
        out["repairs"] = state.get("repairs", 0) + 1
        return out

    def _take(self, reply: str, state: FlowState) -> FlowState:
        code = code_block(reply)
        if not code:
            return {"problem": "Your reply had no ```python code block with the whole file.", "code": state.get("code", "")}
        problems = check_interface(self.iface, code)
        if problems:  # D4: not written; the model is told why
            self.rec.write("interface_check", ok=False, problems=problems)
            return {"problem": "The interface check failed:\n- " + "\n- ".join(problems), "code": code}
        self.write(self.path, code)
        return {"problem": "", "code": code}

    def test(self, state: FlowState) -> FlowState:
        if state.get("problem"):
            return {}
        run = T.run_tests(self.ws)  # D5: the harness runs the tests, the model never asks for it
        self.result.tests = run
        self.rec.write("tests", passed=run.passed, summary=run.summary, full=run.full_path)
        self.emit(L.Event("tests", {"passed": run.passed, "summary": run.summary}))
        if run.passed:
            return {"outcome": "passed"}
        if not self.anchor_names and "no tests ran" in (run.summary + run.output[-300:]).lower():
            return {"outcome": "unverified"}  # nothing could check it: never reported as passed
        return {"problem": f"The tests fail ({run.summary}):\n{run.output[-2500:]}"}

    def unverified(self) -> L.RunResult:
        self.honest(None)  # no test could check it
        return self.finish("unverified", f"Wrote `{self.path}` (it parses and keeps the interface), but nothing could "
                                         "check it: no test in the project and no check could quote the task."
                           + (f" Assumed: {'; '.join(self.assumed)}." if self.assumed else ""))

    def route(self, state: FlowState) -> str:
        if state.get("outcome") in ("passed", "unverified"):
            return "done"
        return "repair" if state.get("repairs", 0) < MAX_REPAIRS else "stuck"

    # endings ─────────────────────────────────────────────────────────────────────────────────────────────────
    def done(self) -> L.RunResult:
        """F1/F3: reopen the file, check it again, run the tests fresh; F2: the report."""
        source = self.full.read_text(encoding="utf-8", errors="replace")
        problems = check_interface(self.iface, source)
        run = T.run_tests(self.ws)
        self.result.tests = run
        self.honest(run)
        if problems or not run.passed:
            why = "; ".join(problems) or run.summary
            return self.finish("failed", f"The final check failed: {why}.")
        return self.finish("passed", self.report(run))

    def report(self, run: T.TestRun) -> str:
        """F2: verified / assumed / not tested."""
        used = self.anchor_source
        untested = [n for n in self.iface.names() if n.split(".")[-1] not in used]
        parts = [f"Verified: {run.summary}" + (f" ({len(self.anchor_names)} checks quote the task)"
                                                if self.anchor_names else " (no check could quote the task)")]
        if self.assumed:
            parts.append("Assumed (the task does not say): " + "; ".join(self.assumed))
        if untested:
            parts.append("Not tested: " + ", ".join(untested))
        return ". ".join(parts) + "."

    def stuck(self, state: FlowState) -> L.RunResult:
        tests = self.result.tests  # the last code written was tested; a reply that failed the checks is never written
        self.honest(tests)
        first = ""
        if tests is not None and not tests.passed:
            from app.core.engine_lc import first_failure
            first = first_failure(tests.output)
        why = (state.get("problem") or "").splitlines()[0] if state.get("problem") else "no passing version"
        return self.finish("stuck", f"Stuck: {MAX_REPAIRS} repairs did not pass ({why})"
                                    + (f"; first failure: {first}" if first else "")
                                    + (f". Assumed: {'; '.join(self.assumed)}" if self.assumed else "") + ".")


def build_graph(flow: _Flow):
    """D1: the fixed steps as a LangGraph StateGraph."""
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(FlowState)
    g.add_node("anchors", flow.anchors)
    g.add_node("code", flow.code)
    g.add_node("test", flow.test)
    g.add_node("repair", flow.repair)
    g.add_edge(START, "anchors")
    g.add_edge("anchors", "code")
    g.add_edge("code", "test")
    g.add_edge("repair", "test")
    g.add_conditional_edges("test", flow.route, {"done": END, "repair": "repair", "stuck": END})
    return g.compile()


def solve(task: str, ws: T.Workspace, llm, *, num_ctx: int = 32768, on_event: Callable[[L.Event], None] | None = None,
          record_path=None, call_timeout: float = L.CALL_TIMEOUT_S, path: str | None = None) -> L.RunResult:
    """D-096: pick the fixed flow for `task`. The project's tests run first: a failing test the traceback can lead
    from goes to the fix flow (fix_flow.py); otherwise a one-file task goes to the build flow; otherwise neither fits
    and the result says so (the tool loop is for those)."""
    from app.core import fix_flow
    first = T.run_tests(ws)
    if not first.passed and T.failures(first.raw) and asks_for_fix(task, first):
        return fix_flow.fix(task, ws, llm, first=first, num_ctx=num_ctx, on_event=on_event, record_path=record_path,
                            call_timeout=call_timeout)
    return build(task, ws, llm, num_ctx=num_ctx, on_event=on_event, record_path=record_path,
                 call_timeout=call_timeout, path=path)


def fix_fits(task: str, ws: T.Workspace) -> T.TestRun | None:
    """D-103: `solve` without --flow or --loop starts with the fix flow when the task asks for a fix and a test fails
    (the failing run, to hand on), else None and the tool loop runs. The tests run only for a task that says
    fix/bug/fails/..., so other tasks pay nothing. Why the flow first (published evidence, not a run of ours):
    Agentless 48% vs OpenHands 34% vs SWE-agent 28% on the same Qwen3-32B (SWE-Effi 2509.09853); small models
    cannot debug themselves (Mingbird); a fresh try with the real test output +8 points (little-coder)."""
    if not FIX_WORDS.search(task):
        return None
    first = T.run_tests(ws)
    return first if not first.passed and T.failures(first.raw) else None


FIX_WORDS = re.compile(r"\b(fix|fixes|fixing|bug|bugs|broken|break|breaks|fail|fails|failing|failure|error|errors|"
                       r"crash|crashes|wrong|repair|debug)\b", re.I)


def asks_for_fix(task: str, first: T.TestRun) -> bool:
    """The task is about the failing test: it says fix/bug/fails/... or names a failing test. Otherwise a failing
    test elsewhere must not turn "add a --csv option" into "fix that old test"."""
    if FIX_WORDS.search(task):
        return True
    names = {n for f in T.failures(first.raw) for n in ((f.test_id or f.name).split("::")[-1].split("[")[0],) if n}
    return any(n in task for n in names)


def crash_hint(exc: BaseException, rec) -> str:
    """The Ollama hint for a connection or timeout problem only; anything else is a bug here, so its traceback goes
    into the run record."""
    import traceback
    name = type(exc).__name__.lower()
    if isinstance(exc, (ConnectionError, TimeoutError)) or "connect" in name or "timeout" in name:
        return " Is Ollama running?"
    rec.write("crash", error=f"{type(exc).__name__}: {exc}",
              traceback="".join(traceback.format_exception(exc))[-4000:])
    return " This is a CodeMitra bug; the traceback is in the run record."


def build(task: str, ws: T.Workspace, llm, *, num_ctx: int = 32768, on_event: Callable[[L.Event], None] | None = None,
          record_path=None, call_timeout: float = L.CALL_TIMEOUT_S, path: str | None = None) -> L.RunResult:
    """The build flow on `task`. `path`: the source file (default: the project's only top-level .py file)."""
    emit = on_event or (lambda e: None)
    rec = L.Recorder(record_path)
    from app.core import runinfo
    target = path or target_file(ws)
    rec.write("start", task=task, test_command=ws.test_command, workspace=str(ws.root), engine=ENGINE, flow="build",
              code_version=runinfo.code_version(), model=str(getattr(llm, "model", "") or ""), num_ctx=num_ctx,
              path=target)
    if not target:
        r = L.RunResult(status="error", summary="No fixed flow fits: no test fails (the fix flow starts from a "
                                               "failing test) and the project has more than one source file (the "
                                               "build flow needs one). Use the tool loop for this task.",
                        record_path=str(rec.path or ""))
        rec.write("end", **r.to_json())
        return r
    flow = _Flow(task, ws, llm, rec, emit, path=target, num_ctx=num_ctx, call_timeout=call_timeout)
    graph = build_graph(flow)
    try:
        state = graph.invoke({"repairs": 0}, config={"recursion_limit": 4 * (MAX_REPAIRS + 3)})
    except Exception as exc:  # noqa: BLE001 - a failed run is reported, never a crash
        return flow.finish("error", f"The flow failed ({type(exc).__name__}: {exc}).{crash_hint(exc, rec)}")
    if state.get("outcome") == "passed":
        return flow.done()
    if state.get("outcome") == "unverified":
        return flow.unverified()
    return flow.stuck(state)
