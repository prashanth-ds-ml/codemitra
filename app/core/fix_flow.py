"""D-096: the fix flow. A failing test in a real project, fixed in fixed steps (the Agentless shape: localize,
repair, validate; Mingbird: small models cannot debug themselves, the harness runs the tests):

    tests (code) -> locate (code) -> fix (model) -> apply + checks (code) -> tests (code)
                         ^                                                     |
                         +------------------- at most MAX_FIXES ----------------+
    -> done (code: a fresh full run)  |  stuck (report)

- locate: the failing test's traceback and the names its test function calls lead to the functions to show; the
  model never searches, never picks files.
- fix: the model sees the failure capsule, the failing test and those functions, and writes the complete fixed
  function(s) (whole-function edits: the easiest format for a small model after whole files). The harness puts each
  one back in place of the function with the same name.
- The model never writes or edits a test, and never decides it is done: the project's own tests do.
- Each fix call gets only the task, the failure and the code (no growing history); a repeat of an earlier attempt is
  refused without a test run.
"""
from __future__ import annotations

import ast
import difflib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TypedDict

from app.core import loop as L
from app.core import solve_flow as SF
from app.core import tools as T

ENGINE = "flow"
MAX_FIXES = 4            # model calls that write a fix (the first one and 3 repairs)
MAX_SHOWN = 4            # functions shown at most
MAX_SHOWN_LINES = 220    # their lines at most
WHOLE_FILE_LINES = 150   # a project with one source file this short is shown whole
TEST_DIRS = {"tests", "test"}


# ── the project's code ────────────────────────────────────────────────────────────────────────────────────────

@dataclass
class Spot:
    """A function (or class) the model may rewrite."""
    file: str        # relative path
    name: str        # def name (methods: the method's name)
    qual: str        # Class.method or name
    start: int       # first line (decorators included), 1-based
    end: int         # last line
    indent: int      # columns
    why: str         # "traceback" | "called by the test" | "the project's only file"


def is_test_file(rel: str) -> bool:
    p = Path(rel)
    return bool(set(p.parts[:-1]) & TEST_DIRS) or p.name.startswith("test_") or p.name.endswith("_test.py") \
        or p.name == "conftest.py"


def source_files(ws: T.Workspace) -> list[str]:
    out = []
    for p in sorted(ws.root.rglob("*.py")):
        rel = p.relative_to(ws.root)
        if set(rel.parts[:-1]) & T.SKIP_DIRS or is_test_file(rel.as_posix()):
            continue
        out.append(rel.as_posix())
    return out


def _parse(ws: T.Workspace, rel: str) -> ast.Module | None:
    try:
        return ast.parse(ws.path(rel).read_text(encoding="utf-8", errors="replace"))
    except (SyntaxError, OSError, ValueError, T.ToolError):
        return None


def spots_in(ws: T.Workspace, rel: str) -> list[Spot]:
    """Every function, method and class of a file, innermost last."""
    tree = _parse(ws, rel)
    if tree is None:
        return []
    out: list[Spot] = []

    def visit(body, cls: str = ""):
        for n in body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                start = min([n.lineno] + [d.lineno for d in n.decorator_list])
                qual = f"{cls}.{n.name}" if cls else n.name
                out.append(Spot(rel, n.name, qual, start, n.end_lineno or n.lineno, n.col_offset, ""))
                if isinstance(n, ast.ClassDef):
                    visit(n.body, n.name)
    visit(tree.body)
    return out


def _rel(ws: T.Workspace, printed: str) -> str | None:
    """A traceback path (relative or absolute, either slash) as a path inside the project, or None."""
    p = Path(printed.replace("\\", "/"))
    full = p if p.is_absolute() else ws.root / p
    try:
        rel = full.resolve().relative_to(ws.root).as_posix()
    except (ValueError, OSError):
        return None
    if set(Path(rel).parts[:-1]) & T.SKIP_DIRS or not (ws.root / rel).is_file():
        return None
    return rel


def _enclosing(spots: list[Spot], line: int) -> Spot | None:
    inside = [s for s in spots if s.start <= line <= s.end]
    return min(inside, key=lambda s: s.end - s.start) if inside else None


def _def_at(tree: ast.Module | None, start: int) -> ast.AST | None:
    """The function or class whose first line (decorators included) is `start`."""
    for n in ast.walk(tree) if tree else []:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                and min([n.lineno] + [d.lineno for d in n.decorator_list]) == start:
            return n
    return None


def _called_names(fn: ast.AST) -> list[str]:
    names = []
    for n in ast.walk(fn):
        if isinstance(n, ast.Call):
            f = n.func
            name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if name and name not in names:
                names.append(name)
    return names


def failing_tests(ws: T.Workspace, fails: list[T.Failure]) -> list[tuple[str, Spot]]:
    """(file, the test function) for each failure whose traceback passes through a test file."""
    out = []
    for f in fails:
        for printed, line, _ in f.frames:
            rel = _rel(ws, printed)
            if rel and is_test_file(rel):
                spot = _enclosing(spots_in(ws, rel), line)
                if spot and (rel, spot) not in out:
                    out.append((rel, spot))
                break
    return out


def locate(ws: T.Workspace, fails: list[T.Failure]) -> list[Spot]:
    """The functions to show: the project code the traceback went through (deepest first), then the project's
    functions the failing test calls. A project with one short source file is shown whole."""
    found: list[Spot] = []

    def add(s: Spot | None, why: str):
        if s and not any(x.file == s.file and x.start == s.start for x in found):
            s.why = why
            found.append(s)

    for f in fails[:3]:
        for printed, line, _ in reversed(f.frames):
            rel = _rel(ws, printed)
            if rel and not is_test_file(rel):
                add(_enclosing(spots_in(ws, rel), line), "traceback")
    defs = [s for rel in source_files(ws) for s in spots_in(ws, rel)]
    for rel, test in failing_tests(ws, fails[:3]):
        node = _def_at(_parse(ws, rel), test.start)
        for name in _called_names(node) if node else []:
            for s in defs:
                if s.name == name:
                    add(s, "called by the test")
    srcs = source_files(ws)
    if len(srcs) == 1:
        n = len(ws.path(srcs[0]).read_text(encoding="utf-8", errors="replace").splitlines())
        if n <= WHOLE_FILE_LINES:
            return [Spot(srcs[0], "", "", 1, n, 0, "the project's only file")]
    # a method inside a shown class is shown with the class
    found = [s for s in found if not any(o is not s and o.file == s.file and o.start <= s.start and s.end <= o.end
                                         for o in found)]
    shown, lines = [], 0
    for s in found:
        size = s.end - s.start + 1
        if len(shown) >= MAX_SHOWN or (shown and lines + size > MAX_SHOWN_LINES):
            break
        shown.append(s)
        lines += size
    return shown


def show(ws: T.Workspace, s: Spot) -> str:
    lines = ws.path(s.file).read_text(encoding="utf-8", errors="replace").splitlines()
    what = "the whole file" if not s.name else f"`{s.qual}`, lines {s.start}-{s.end}, {s.why}"
    return f"# {s.file}: {what}\n```python\n" + "\n".join(lines[s.start - 1:s.end]) + "\n```"


# ── putting the model's code back ─────────────────────────────────────────────────────────────────────────────

def _dedent(src: str) -> str:
    import textwrap
    return textwrap.dedent(src).strip("\n") + "\n"


def apply_fix(ws: T.Workspace, spots: list[Spot], code: str) -> tuple[dict[str, str], str]:
    """({file: new text}, "") or ({}, the problem). Whole-file mode: the block is the file. Function mode: each
    top-level def/class in the block replaces the shown one with the same name, at its indentation."""
    if not code.strip():
        return {}, "Your reply had no ```python code block."
    if spots and not spots[0].name:  # the whole file
        return {spots[0].file: code}, ""
    try:
        tree = ast.parse(_dedent(code))
    except SyntaxError as exc:
        return {}, f"Your code does not parse: line {exc.lineno}: {exc.msg}."
    src_lines = _dedent(code).splitlines()
    by_name = {s.name: s for s in spots}
    for s in spots:  # a method of a shown class may come back on its own
        for m in spots_in(ws, s.file):
            if m.name not in by_name and s.start < m.start and m.end <= s.end and m.qual.count(".") == 1:
                by_name[m.name] = m
    news = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    if not news:
        return {}, "Your reply had no complete function. Write each fixed function whole, starting with `def`."
    unknown = [n.name for n in news if n.name not in by_name]
    if unknown:
        return {}, (f"Only the functions shown can change; {', '.join(unknown)} " + ("is" if len(unknown) == 1 else
                    "are") + f" not one of them ({', '.join(by_name)}). Fix the bug inside the functions shown.")
    edits: dict[str, list[tuple[Spot, list[str]]]] = {}
    for n in news:
        s = by_name[n.name]
        start = min([n.lineno] + [d.lineno for d in n.decorator_list])
        body = src_lines[start - 1:n.end_lineno]
        pad = " " * s.indent
        edits.setdefault(s.file, []).append((s, [pad + ln if ln.strip() else "" for ln in body]))
    out = {}
    for rel, items in edits.items():
        text = ws.path(rel).read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        for s, new in sorted(items, key=lambda x: -x[0].start):  # bottom up: earlier line numbers stay right
            lines[s.start - 1:s.end] = new
        out[rel] = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
    return out, ""


def short_diff(before: str, after: str, rel: str, limit: int = 12) -> str:
    rows = [ln for ln in difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=0)
            if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    more = f"\n… {len(rows) - limit} more changed lines" if len(rows) > limit else ""
    return f"{rel}:\n" + "\n".join(rows[:limit]) + more if rows else ""


# ── prompts ───────────────────────────────────────────────────────────────────────────────────────────────────

SYSTEM = ("You are CodeMitra, a careful Python programmer fixing a bug. The tests are correct. Answer with the code "
          "block asked for and nothing else.")

FIX_PROMPT = """Task:
{task}

A test fails:
{failure}
{tests}
The code it runs:
{code}
{tried}
Find the bug in this code and fix it. The test is right: do not change what it expects, and do not edit tests.
Change only what the bug needs; keep every name and argument.
{reply}"""

REPLY_FUNCTIONS = ("Reply with one ```python block containing the complete fixed function(s), each whole from its "
                   "`def` line, with the same names. Do not include functions you did not change.")
REPLY_FILE = "Reply with one ```python block containing the whole fixed file."


# ── the flow ──────────────────────────────────────────────────────────────────────────────────────────────────

class FixState(TypedDict, total=False):
    run: object       # the last T.TestRun
    problem: str      # why the last reply was not applied
    fixes: int
    outcome: str


class _Fix(SF.FlowRun):
    system = SYSTEM

    def __init__(self, task, ws, llm, rec, emit, *, num_ctx, call_timeout, first: T.TestRun):
        super().__init__(task, ws, llm, rec, emit, num_ctx=num_ctx, call_timeout=call_timeout)
        self.first = first
        self.first_failing = [f.test_id or f.name for f in T.failures(first.raw)]
        self.tried: list[str] = []       # short diffs of earlier attempts
        self.attempts: set[str] = set()  # the files' texts after each applied attempt
        self.spots: list[Spot] = []

    def fix(self, state: FixState) -> FixState:
        run: T.TestRun = state.get("run") or self.first
        fails = T.failures(run.raw)
        self.spots = locate(self.ws, fails)
        self.rec.write("locate", spots=[f"{s.file}:{s.qual or '(file)'}:{s.start}-{s.end} ({s.why})"
                                        for s in self.spots])
        if not self.spots:
            return {"outcome": "lost", "fixes": state.get("fixes", 0)}
        tests = "".join(f"\nThe failing test ({rel}):\n```python\n"
                        + "\n".join(self.ws.path(rel).read_text(encoding="utf-8", errors="replace")
                                    .splitlines()[t.start - 1:t.end]) + "\n```\n"
                        for rel, t in failing_tests(self.ws, fails)[:2])
        tried = ("\nEarlier attempts that did not fix it (do not repeat them):\n" + "\n\n".join(self.tried[-3:]) + "\n"
                 if self.tried else "")
        if state.get("problem"):
            tried += f"\nYour last reply was not used: {state['problem']}\n"
        prompt = FIX_PROMPT.format(task=self.task, failure=T.capsule(run.raw) or run.output[-2000:], tests=tests,
                                   code="\n\n".join(show(self.ws, s) for s in self.spots), tried=tried,
                                   reply=REPLY_FILE if not self.spots[0].name else REPLY_FUNCTIONS)
        reply = self.ask(prompt, thinking=True, purpose="fix")
        fixes = state.get("fixes", 0) + 1
        new, problem = apply_fix(self.ws, self.spots, SF.code_block(reply))
        if not problem:
            problem = self._check(new)
        if problem:
            self.rec.write("fix_refused", problem=problem)
            self.emit(L.Event("note", {"text": f"fix not applied: {problem[:120]}", "ok": False}))
            return {"problem": problem, "fixes": fixes}
        diffs = []
        for rel, text in new.items():
            diffs.append(short_diff(self.ws.path(rel).read_text(encoding="utf-8", errors="replace"), text, rel))
            self.write(rel, text)
        self.tried.append("\n".join(d for d in diffs if d))
        self.attempts.add(self._key(new))
        return {"problem": "", "fixes": fixes}

    def _key(self, new: dict[str, str]) -> str:
        return "\0".join(f"{k}\0{v}" for k, v in sorted(new.items()))

    def _check(self, new: dict[str, str]) -> str:
        """Refuse before any test run: a write outside the shown files or into tests, no change, a repeat, a file
        that stops parsing."""
        for rel, text in new.items():
            if is_test_file(rel):
                return "Tests cannot change."
            before = self.ws.path(rel).read_text(encoding="utf-8", errors="replace")
            broken = T.new_syntax_error(rel, before, text)
            if broken:
                return broken
        if all(self.ws.path(rel).read_text(encoding="utf-8", errors="replace") == text for rel, text in new.items()):
            return "Your code is the same as the current code, so the bug is still there. Find the line that is wrong."
        if self._key(new) in self.attempts:
            return "This is the same change as an earlier attempt, which did not fix it. Try a different cause."
        return ""

    def test(self, state: FixState) -> FixState:
        if state.get("problem") or state.get("outcome"):
            return {}
        run = T.run_tests(self.ws)  # the harness runs the tests, the model never asks for it
        self.result.tests = run
        self.rec.write("tests", passed=run.passed, summary=run.summary, full=run.full_path)
        self.emit(L.Event("tests", {"passed": run.passed, "summary": run.summary}))
        return {"outcome": "passed"} if run.passed else {"run": run}

    def route(self, state: FixState) -> str:
        if state.get("outcome"):
            return "end"
        return "fix" if state.get("fixes", 0) < MAX_FIXES else "end"

    def done(self) -> L.RunResult:
        """A fresh full run decides; the files are read back from disk by the tests themselves."""
        run = T.run_tests(self.ws)
        self.result.tests = run
        if not run.passed:
            return self.finish("failed", f"The final run failed: {run.summary}.")
        where = ", ".join(f"{s.file}:{s.qual}" if s.name else s.file for s in self.spots)
        return self.finish("passed", f"Fixed in {where}. Verified: {run.summary} (the test that failed first: "
                                     f"{', '.join(self.first_failing[:3])}). Changed: "
                                     f"{', '.join(sorted(self.ws.changed))}.")

    def stuck(self, state: FixState) -> L.RunResult:
        if state.get("outcome") == "lost":
            return self.finish("stuck", "Stuck: the traceback and the failing test lead to no function of the project "
                                        "(the failure may be in a test, a fixture or the setup). "
                                        + (T.capsule((state.get("run") or self.first).raw)[:600]))
        run = state.get("run") or self.first
        last = state.get("problem") or (T.capsule(run.raw).splitlines() or [run.summary])[0]
        return self.finish("stuck", f"Stuck: {state.get('fixes', 0)} fix attempts did not pass. Last: {last[:300]}. "
                                    f"Tests now: {run.summary}. Changed: {', '.join(sorted(self.ws.changed)) or 'nothing'}.")


def build_graph(flow: _Fix):
    from langgraph.graph import END, START, StateGraph

    g = StateGraph(FixState)
    g.add_node("fix", flow.fix)
    g.add_node("test", flow.test)
    g.add_edge(START, "fix")
    g.add_edge("fix", "test")
    g.add_conditional_edges("test", flow.route, {"fix": "fix", "end": END})
    return g.compile()


def fix(task: str, ws: T.Workspace, llm, *, first: T.TestRun | None = None, num_ctx: int = 32768,
        on_event: Callable[[L.Event], None] | None = None, record_path=None,
        call_timeout: float = L.CALL_TIMEOUT_S) -> L.RunResult:
    """Run the fix flow. `first`: the test run that showed the failure (run again when not given)."""
    emit = on_event or (lambda e: None)
    rec = L.Recorder(record_path)
    from app.core import runinfo
    first = first or T.run_tests(ws)
    rec.write("start", task=task, test_command=ws.test_command, workspace=str(ws.root), engine=ENGINE, flow="fix",
              code_version=runinfo.code_version(), model=str(getattr(llm, "model", "") or ""), num_ctx=num_ctx,
              first=first.summary)
    flow = _Fix(task, ws, llm, rec, emit, num_ctx=num_ctx, call_timeout=call_timeout, first=first)
    if first.passed or not T.failures(first.raw):
        return flow.finish("error", "The fix flow starts from a failing test, and no test fails"
                                    + ("." if first.passed else f" in a way it can read ({first.summary})."))
    try:
        state = build_graph(flow).invoke({"fixes": 0}, config={"recursion_limit": 4 * (MAX_FIXES + 2)})
    except Exception as exc:  # noqa: BLE001 - a failed run is reported, never a crash
        return flow.finish("error", f"The fix flow failed ({type(exc).__name__}: {exc}). Is Ollama running?")
    if state.get("outcome") == "passed":
        return flow.done()
    return flow.stuck(state)
