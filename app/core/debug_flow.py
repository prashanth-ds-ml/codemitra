"""D-100: the debug flow. A bug you report in the chat is reproduced, fixed and checked in fixed steps:

    tests (code) --a test fails--> fix flow (D-096)
         |
         +--all pass--> reproduce (model writes ONE test from your report; code runs it: it must fail the way you
                        said) --> fix flow on that test --> done only on a fresh full run

Why (live 2026-12-05, mitra-try): GUI errors pasted 4 times after "fixed" changes, and the pi / degrees bugs fixed one
at a time; no step ran your input before saying it worked. The fix flow already fixes from a failing test, but a
reported bug usually has none, so it had nothing to start from.

The one exception to D-096's "the model never writes tests": the reproduction test, written before any fix, accepted
only when it fails for the reported reason (your error's name in its failure; a wrong-result bug fails on an assert).
It stays as the regression test. Then the fix flow takes over unchanged: the model never edits that test, and code,
not the model, says when it is done. Python projects with pytest only; anything else goes to the normal turn.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Callable

from app.core import fix_flow as FF
from app.core import loop as L
from app.core import solve_flow as SF
from app.core import tools as T

MAX_REPRO = 2  # model calls to write the reproduction test
TRACEBACK = re.compile(r"Traceback \(most recent call last\)|\bFile \"[^\"]+\", line \d+|^\s*[A-Z]\w*(Error|Exception)\b:",
                       re.M)
BUG = re.compile(r"\b(fail(s|ing|ed)?|broken|not working|doesn'?t work|does not work|crash(es|ed|ing)?|exception|"
                 r"bug|bugs|wrong (answer|result|output|value|number)s?|(is|are|was|looks|gives|shows) wrong|"
                 r"incorrect(ly)?)\b", re.I)
_FRAME = re.compile(r"File \"([^\"]+)\", line (\d+)")
_ERROR = re.compile(r"\b([A-Z]\w*(?:Error|Exception))\b")

SYSTEM = """You write one pytest test that reproduces a bug a user reported, before anyone fixes it.
The test calls the project's code the way the user's report shows (their exact input) and asserts the correct
behaviour, so it fails now and passes once the bug is fixed. No GUI: call the function behind the button or screen.
Reply with one ```python block: the whole test file, nothing else."""

PROMPT = """The user's report:
{report}

The project's code (files and their functions):
{outline}
{code}
How the existing tests import the project:
{imports}
{again}
Write `{path}`: one or two `test_` functions that reproduce exactly what the user reported."""


def wants(text: str, kind: str) -> bool:
    """A change request ("small") that reports a bug: a pasted traceback or error, or bug words."""
    return kind == "small" and bool(TRACEBACK.search(text or "") or BUG.search(text or ""))


def is_python_project(ws: T.Workspace) -> bool:
    return "pytest" in (ws.test_command or "") and bool(FF.source_files(ws))


def reported_error(report: str) -> str:
    """The exception name the user pasted ("ValueError"), or "" for a wrong-result report."""
    names = _ERROR.findall(report or "")
    return names[-1] if names else ""


def _outline(ws: T.Workspace, limit: int = 3000) -> str:
    lines = []
    for rel in FF.source_files(ws)[:30]:
        tree = FF._parse(ws, rel)
        defs = [f"def {n.name}({', '.join(a.arg for a in n.args.args)})" if not isinstance(n, ast.ClassDef)
                else f"class {n.name}" for n in (tree.body if tree else [])
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        lines.append(f"- {rel}: {'; '.join(defs) or '(no functions)'}")
    text = "\n".join(lines)
    return text if len(text) <= limit else text[:limit] + "\n…"


def _traceback_code(ws: T.Workspace, report: str, limit: int = 6000) -> str:
    """The functions the pasted traceback went through, innermost last."""
    shown, parts = set(), []
    for printed, line in _FRAME.findall(report or ""):
        rel = FF._rel(ws, printed)
        if not rel or FF.is_test_file(rel):
            continue
        spot = FF._enclosing(FF.spots_in(ws, rel), int(line))
        if spot and (spot.file, spot.qual) not in shown:
            shown.add((spot.file, spot.qual))
            parts.append(FF.show(ws, spot))
    text = "\n\n".join(parts[-4:])
    return ("\nThe code your traceback went through:\n" + text[-limit:] + "\n") if text else ""


def _imports(ws: T.Workspace) -> str:
    seen: list[str] = []
    for p in sorted(ws.root.rglob("test_*.py"))[:20]:
        if set(p.relative_to(ws.root).parts[:-1]) & FF.NOT_PROJECT:
            continue
        for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
            if ln.startswith(("import ", "from ")) and ln not in seen and "pytest" not in ln:
                seen.append(ln)
    return "\n".join(seen[:10]) or "(no tests yet: import the module by its path from the project folder)"


def test_path(ws: T.Workspace) -> str:
    folder = "tests/" if (ws.root / "tests").is_dir() else ""
    n = 1
    while (ws.root / f"{folder}test_repro_{n}.py").exists():
        n += 1
    return f"{folder}test_repro_{n}.py"


def check(run: T.TestRun, error: str) -> str:
    """"" when the run reproduces the report, else why not (what the model is told)."""
    if run.passed:
        return "your test passes on the current code, so it does not reproduce the bug"
    fails = T.failures(run.raw)
    if not fails:
        return f"your test did not run: {run.summary or run.output[-400:]}"
    said = " ".join(" ".join(f.errors) for f in fails) + " " + run.raw[-3000:]
    if error and error not in said:
        return f"your test fails, but not with the reported {error}:\n{T.capsule(run.raw)[:1200]}"
    if not error and not re.search(r"AssertionError|\bassert\b", said):
        return f"a wrong-result bug should fail on an assert; yours failed differently:\n{T.capsule(run.raw)[:1200]}"
    return ""


class _Repro(SF.FlowRun):
    system = SYSTEM


def reproduce(report: str, ws: T.Workspace, llm, rec: L.Recorder, emit, *, num_ctx: int,
              call_timeout: float) -> tuple[str, str]:
    """(test path, "") when a test now fails the way the user said; ("", why) otherwise (nothing left behind)."""
    flow = _Repro(report, ws, llm, rec, emit, num_ctx=num_ctx, call_timeout=call_timeout)
    path, error, again = test_path(ws), reported_error(report), ""
    for attempt in range(1, MAX_REPRO + 1):
        emit(L.Event("note", {"text": f"reproducing the bug as a test ({path})"}))
        reply = flow.ask(PROMPT.format(report=report[-4000:], outline=_outline(ws), code=_traceback_code(ws, report),
                                       imports=_imports(ws), again=again, path=path),
                         thinking=True, purpose="reproduce")
        code = SF.code_block(reply)
        try:
            tree = ast.parse(code)
            problem = "" if any(isinstance(n, ast.FunctionDef) and n.name.startswith("test_") for n in tree.body) \
                else "the file has no test_ function"
        except SyntaxError as exc:
            problem = f"the file does not parse: {exc}"
        if not problem:
            flow.write(path, code)
            run = T.run_tests(ws, extra=[path])
            problem = check(run, error)
            rec.write("reproduce", attempt=attempt, path=path, ok=not problem, problem=problem[:600],
                      summary=run.summary)
            if not problem:
                emit(L.Event("note", {"text": f"reproduced: {path} fails ({run.summary})", "ok": True}))
                return path, ""
            _remove(ws, path)
        else:
            rec.write("reproduce", attempt=attempt, path=path, ok=False, problem=problem[:600])
        emit(L.Event("note", {"text": f"not a reproduction yet: {problem.splitlines()[0][:120]}", "ok": False}))
        again = f"\nYour last test was not used: {problem}\n"
    return "", problem


def _remove(ws: T.Workspace, rel: str) -> None:
    full = ws.path(rel)
    full.unlink(missing_ok=True)
    ws.changed.discard(rel)
    if ws.journal is not None:
        ws.journal[:] = [e for e in ws.journal if Path(e.get("path", "")) != full]


def debug(report: str, ws: T.Workspace, llm, *, num_ctx: int = 32768,
          on_event: Callable[[L.Event], None] | None = None, record_path=None,
          call_timeout: float = L.CALL_TIMEOUT_S) -> tuple[L.RunResult | None, str, str]:
    """(result, reproduction test, why not) . result None = the flow does not fit (the caller runs a normal turn)."""
    emit = on_event or (lambda e: None)
    first = T.run_tests(ws)
    if not first.passed and T.failures(first.raw) and not FF.locate(ws, T.failures(first.raw)):
        return None, "", f"the failing tests lead to no code of the project ({first.summary})"
    if not first.passed and T.failures(first.raw):
        emit(L.Event("note", {"text": f"a test already fails ({first.summary}): fixing from it"}))
        return FF.fix(report, ws, llm, first=first, num_ctx=num_ctx, on_event=on_event, record_path=record_path,
                      call_timeout=call_timeout), "", ""
    if not first.passed:
        return None, "", f"the tests do not run ({first.summary or 'no result'})"
    rec = L.Recorder(record_path)
    rec.write("start", task=report[:2000], workspace=str(ws.root), engine=FF.ENGINE, flow="debug",
              first=first.summary)
    test, why = reproduce(report, ws, llm, rec, emit, num_ctx=num_ctx, call_timeout=call_timeout)
    if not test:
        rec.write("end", status="not_reproduced", summary=why[:600])
        return None, "", f"could not reproduce it as a test ({why.splitlines()[0][:200] if why else 'no reply'})"
    result = FF.fix(f"{report}\n\n(Reproduced by {test}; do not change it.)", ws, llm, first=T.run_tests(ws),
                    num_ctx=num_ctx, on_event=on_event, record_path=record_path, call_timeout=call_timeout)
    return result, test, ""
