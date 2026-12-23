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
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TypedDict

from app.core import debug_journal as DJ
from app.core import loop as L
from app.core import solve_flow as SF
from app.core import tools as T

ENGINE = "flow"
MAX_FIXES = 5            # model calls that write a fix, at most (D-111 W3: retries follow progress)
NO_PROGRESS_STOP = 2     # D-111: stop after this many tries in a row that did not make fewer tests fail
EVIDENCE_LINES = 40      # D-111: runtime values the model sees (the full output stays in .codemitra/output)
MAX_SHOWN = 4            # functions shown at most
MAX_SHOWN_LINES = 220    # their lines at most
WHOLE_FILE_LINES = 150   # a project with one source file this short is shown whole
TEST_DIRS = {"tests", "test"}
NOT_PROJECT = T.SKIP_DIRS | {"env", ".tox", ".nox", "site-packages", "dist-packages"}  # a venv's code is not ours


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
    for p in sorted(f for f in T.walk_files(ws.root, NOT_PROJECT) if f.suffix == ".py"):
        rel = p.relative_to(ws.root)
        if is_test_file(rel.as_posix()):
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
    if set(Path(rel).parts[:-1]) & NOT_PROJECT or not (ws.root / rel).is_file():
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
            if why != "traceback" and any(x.name == s.name for x in found):
                return  # one function per name: a fix finds its place by name (the traceback's one wins)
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
    def inside(s, o):
        return o is not s and o.file == s.file and o.start <= s.start and s.end <= o.end

    # a method inside a shown class is shown with the class, unless the traceback found the method: then the method
    # alone (the class may be far longer than the bug)
    found = [s for s in found
             if not any(inside(s, o) for o in found if not (s.why == "traceback" and o.why != "traceback"))
             and not any(inside(i, s) and i.why == "traceback" and s.why != "traceback" for i in found)]
    shown, lines = [], 0
    for s in found:
        size = s.end - s.start + 1
        if len(shown) >= MAX_SHOWN:
            break
        if lines + size > MAX_SHOWN_LINES and (shown or s.why != "traceback"):
            continue  # too long next to the rest; a smaller one may still fit
        shown.append(s)
        lines += size
    return shown or found[:1]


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
        dropped = sorted(_top_names(ws.path(spots[0].file).read_text(encoding="utf-8", errors="replace"))
                         - _top_names(code))
        if dropped:
            return {}, (f"Your file leaves out {', '.join(dropped[:6])}. Reply with the WHOLE file, every function "
                        "kept, with the bug fixed.")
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
    targets = [by_name[n.name] for n in news]
    for i, a in enumerate(targets):  # two defs onto one place (or a class and its own method) would corrupt the file
        for b in targets[i + 1:]:
            if a.file == b.file and a.start <= b.end and b.start <= a.end:
                return {}, (f"Your reply changes `{a.qual}` and `{b.qual}`, which overlap. Write each changed "
                            "function once: a method alone, or its class whole, not both.")
    imports = [ast.get_source_segment(_dedent(code), n) for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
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
        out[rel] = _add_imports("\n".join(lines) + ("\n" if text.endswith("\n") else ""), imports)
    return out, ""


def _top_names(text: str) -> set[str]:
    """The names of a file's top-level functions and classes (empty when it does not parse)."""
    try:
        return {n.name for n in ast.parse(text).body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    except SyntaxError:
        return set()


def _add_imports(text: str, imports: list[str]) -> str:
    """The reply's import lines the file does not have yet, put after the file's last top-level import (or its
    docstring): a fix that needs `import math` must not lose it."""
    have = {ln.strip() for ln in text.splitlines()}
    new = [i for i in imports if i and i.strip() not in have]
    if not new:
        return text
    try:
        body = ast.parse(text).body
    except SyntaxError:
        return text
    at = 0
    for n in body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            at = n.end_lineno
        elif at == 0 and isinstance(n, ast.Expr) and isinstance(getattr(n, "value", None), ast.Constant) \
                and n is body[0]:
            at = n.end_lineno  # after the module docstring
    lines = text.splitlines()
    lines[at:at] = new
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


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
{evidence}{hints}{tried}
Find the bug in this code and fix it. The test is right: do not change what it expects, and do not edit tests.
Change only what the bug needs; keep every name and argument.
{reply}"""

# D-109 C2 (Q16): every reply names its hypothesis first, for the debug journal
CAUSE_LINE = "Start with one line `Cause: <what is wrong and why>`. Then "
REPLY_FUNCTIONS = (CAUSE_LINE + "reply with one ```python block containing the complete fixed function(s), each whole from its "
                   "`def` line, with the same names. Do not include functions you did not change.")
REPLY_FILE = CAUSE_LINE + "reply with one ```python block containing the whole fixed file."


# ── the flow ──────────────────────────────────────────────────────────────────────────────────────────────────

class FixState(TypedDict, total=False):
    run: object       # the last T.TestRun
    problem: str      # why the last reply was not applied
    fixes: int
    outcome: str


class _Fix(SF.FlowRun):
    system = SYSTEM

    def __init__(self, task, ws, llm, rec, emit, *, num_ctx, call_timeout, first: T.TestRun, hints: str = ""):
        super().__init__(task, ws, llm, rec, emit, num_ctx=num_ctx, call_timeout=call_timeout)
        self.first = first
        self.hints = hints                # D-111 W3: past fixes of a similar error (fix memory)
        self.evidence = ""                # D-111 W3: runtime values at the failing lines, once the cause is unclear
        self.no_progress = 0              # tries in a row that did not make fewer tests fail
        self.first_failing = [f.test_id or f.name for f in T.failures(first.raw)]
        self.tried: list[str] = []       # short diffs of earlier attempts
        self.journal = DJ.Journal(ws.root, task)  # D-109 C2: hypothesis / change / result of each failed attempt
        self.cause = ""                  # the last reply's `Cause:` line
        self.attempts: set[str] = set()  # the files' texts after each applied attempt
        self.spots: list[Spot] = []
        self.base = first                # the test run of the code now on disk that is kept
        self.undo: dict[str, str] = {}   # the last attempt's files as they were before it

    def fix(self, state: FixState) -> FixState:
        run: T.TestRun = self.base  # the kept code and its failure (an attempt that did not help was taken back)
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
        tried = self.journal.for_prompt().replace(
            "\nThe debug journal (.codemitra/debug.md), attempts that did not fix it:",
            "\nEarlier attempts that did not fix it (do not repeat them), from the debug journal (.codemitra/debug.md):")
        if state.get("problem"):
            tried += f"\nYour last reply was not used: {state['problem']}\n"
        prompt = FIX_PROMPT.format(task=self.task, failure=T.capsule(run.raw) or run.output[-2000:], tests=tests,
                                   code="\n\n".join(show(self.ws, s) for s in self.spots), tried=tried,
                                   evidence=self.evidence, hints=("\n" + self.hints + "\n") if self.hints else "",
                                   reply=REPLY_FILE if not self.spots[0].name else REPLY_FUNCTIONS)
        reply = self.ask(prompt, thinking=True, purpose="fix")
        self.cause = DJ.hypothesis(reply)
        fixes = state.get("fixes", 0) + 1
        new, problem = apply_fix(self.ws, self.spots, SF.code_block(reply))
        if not problem:
            problem = self._check(new)
        if problem:
            self.rec.write("fix_refused", problem=problem)
            self._no_progress()
            self.journal.add(self.cause, "(not applied)", f"not applied: {problem}")
            self.emit(L.Event("note", {"text": f"fix not applied: {problem[:120]}", "ok": False}))
            return {"problem": problem, "fixes": fixes}
        diffs, self.undo = [], {}
        for rel, text in new.items():
            self.undo[rel] = self.ws.path(rel).read_text(encoding="utf-8", errors="replace")
            diffs.append(T.short_diff(self.undo[rel], text, rel))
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
        if run.passed:
            return {"outcome": "passed"}
        gave = " | ".join((T.capsule(run.raw).splitlines() or [run.summary])[:3])[:300]
        if progress(self.base, run):
            self.no_progress = 0
            self.base = run  # fewer tests fail and no new one: keep it and go on from here
            self.journal.add(self.cause, self.tried[-1] if self.tried else "", f"kept (fewer tests fail): {gave}")
        else:  # no better: take it back, so the next attempt and a stuck end start from the kept code
            for rel, text in self.undo.items():
                self.write(rel, text)
            self.rec.write("fix_undone", summary=run.summary)
            self.journal.add(self.cause, self.tried[-1] if self.tried else "", f"taken back, it gave: {gave}")
            self.tried[-1] += "\n(taken back; it gave: " + gave + ")"
            self._no_progress()
        return {"run": run}

    def _no_progress(self) -> None:
        """D-111 W3: one more try without progress; the first one means the cause is unclear, so collect evidence."""
        self.no_progress += 1
        self.rec.write("tried", cause=self.cause[:300], change=(self.tried[-1] if self.tried else "")[:300])
        if not self.evidence:
            self.evidence = evidence(self.ws, self.base)
            if self.evidence:
                self.rec.write("evidence", lines=self.evidence.count("\n"), source="tool")
                self.emit(L.Event("note", {"text": "cause unclear: collecting the values at the failing lines"}))

    def route(self, state: FixState) -> str:
        if state.get("outcome"):
            return "end"
        if self.no_progress >= NO_PROGRESS_STOP:
            self.rec.write("no_progress_stop", tries=state.get("fixes", 0))
            return "end"
        return "fix" if state.get("fixes", 0) < MAX_FIXES else "end"

    def done(self) -> L.RunResult:
        """A fresh full run decides; the files are read back from disk by the tests themselves."""
        run = T.run_tests(self.ws)
        self.result.tests = run
        self.honest(run)
        if not run.passed:
            return self.finish("failed", f"The final run failed: {run.summary}.")
        where = ", ".join(f"{s.file}:{s.qual}" if s.name else s.file for s in self.spots)
        self.rec.write("fixed_cause", cause=self.cause[:300], where=where)  # D-111 W3: for the fix memory
        return self.finish("passed", f"Fixed in {where}. Verified: {run.summary} (the test that failed first: "
                                     f"{', '.join(self.first_failing[:3])}). Changed: "
                                     f"{', '.join(self.really_changed())}.")  # audit B3 #7: not taken-back ones

    def stuck(self, state: FixState) -> L.RunResult:
        self.honest(self.base)  # the code on disk: the original, or the attempts that helped
        if state.get("outcome") == "lost":
            return self.finish("stuck", "Stuck: the traceback and the failing test lead to no function of the project "
                                        "(the failure may be in a test, a fixture or the setup). "
                                        + (T.capsule((state.get("run") or self.first).raw)[:600]))
        run = self.base  # the code on disk: the original, or the attempts that helped
        last = state.get("problem") or (T.capsule(run.raw).splitlines() or [run.summary])[0]
        return self.finish("stuck", f"Stuck: {state.get('fixes', 0)} fix attempts did not pass. Last: {last[:300]}. "
                                    f"Tests now: {run.summary}. Kept only changes that made fewer tests fail: "
                                    f"{', '.join(self.really_changed()) or 'nothing'}.")


_LOCAL = re.compile(r"^(\w+)\s+= (.+)$")


def evidence(ws: T.Workspace, run: T.TestRun) -> str:
    """D-111 W3 evidence step: the failing tests again with pytest's `-l` (the local values in every frame), in code.
    The model sees a short slice (the values, the failing lines); the full output is kept in the run's output file."""
    ids = [f.test_id for f in T.failures(run.raw) if f.test_id][:2]
    if not ids or "pytest" not in (ws.test_command or ""):
        return ""
    try:
        out = T.run_tests(ws, extra=["-l", "--tb=long", "-p", "no:cacheprovider", *ids])
    except Exception:  # noqa: BLE001 - evidence helps; its absence must not stop the fix
        return ""
    keep = []
    for line in out.raw.splitlines() if hasattr(out, "raw") else []:
        s = line.rstrip()
        if _LOCAL.match(s.strip()) or s.lstrip().startswith((">", "E ")) or re.match(r"^\S+\.py:\d+:", s):
            keep.append(s[:200])
    if not keep:
        return ""
    return ("Runtime values at the failing lines (pytest -l; facts from running the code):\n"
            + "\n".join(keep[-EVIDENCE_LINES:]) + "\n")


def progress(before: T.TestRun, after: T.TestRun) -> bool:
    """`after` fails fewer tests than `before` and none that passed before (a collection error is no progress)."""
    was = {f.test_id or f.name for f in T.failures(before.raw)}
    now = {f.test_id or f.name for f in T.failures(after.raw)}
    return bool(now) and now < was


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
        call_timeout: float = L.CALL_TIMEOUT_S, hints: str = "") -> L.RunResult:
    """Run the fix flow. `first`: the test run that showed the failure (run again when not given)."""
    emit = on_event or (lambda e: None)
    rec = L.Recorder(record_path)
    from app.core import runinfo
    first = first or T.run_tests(ws)
    rec.write("start", task=task, test_command=ws.test_command, workspace=str(ws.root), engine=ENGINE, flow="fix",
              code_version=runinfo.code_version(), model=str(getattr(llm, "model", "") or ""), num_ctx=num_ctx,
              first=first.summary)
    flow = _Fix(task, ws, llm, rec, emit, num_ctx=num_ctx, call_timeout=call_timeout, first=first, hints=hints)
    if first.passed or not T.failures(first.raw):
        return flow.finish("error", "The fix flow starts from a failing test, and no test fails"
                                    + ("." if first.passed else f" in a way it can read ({first.summary})."))
    try:
        state = build_graph(flow).invoke({"fixes": 0}, config={"recursion_limit": 4 * (MAX_FIXES + 2)})
    except Exception as exc:  # noqa: BLE001 - a failed run is reported, never a crash
        return flow.finish("error", f"The fix flow failed ({type(exc).__name__}: {exc}).{SF.crash_hint(exc, rec)}")
    if state.get("outcome") == "passed":
        return flow.done()
    return flow.stuck(state)
