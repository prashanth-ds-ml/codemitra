"""Stage 2.4 (ROADMAP): one finish gate, the checks a turn or a task must pass before "done" is accepted.

Ported from Mingbird's finish gate (Apache-2.0, references/Mingbird-agent ollama_agent.py 4804-4995, see
docs/MINGBIRD_REFERENCE.md): checks in a fixed order, each refusal at most once, every refusal names the NEXT action,
questions exempt. CodeMitra's own end-of-turn checks (E-133, E-143, E-144, E-145) are steps of the same gate.

    1 no_work          a change was asked; nothing was written or run, but the answer says done / will / cannot
    2 script_not_run   a script written for a requested file was not run after the last change (E-145)
    3 environment      the last run failed because a library is not installed: the setup, not the code (E-152)
    4 tests_failed     the last test run failed and the answer claims done / passing
    4b stale_tests     the answer claims done / passing, but a file changed after the last test run (D-102 P2)
    5 missing_output   a file the answer names does not exist (E-144)
    5b task_files      a file the task or plan step names (write report.md, `- Files:`) does not exist (D-104 B1)
    5c named_unchanged a file the answer says it changed or created was not changed in this task (D-104 B1)
    6 broken_json      a .json file the turn wrote does not parse
    7 recheck          once, for a long request: the request again, "check every requirement"

The pure helpers live here; the chat (`ChatSession._finish_gate`) and solve's engine (`engine_lc`, via `loop.solve`) call them.
"""
from __future__ import annotations

import json
import re
from itertools import islice
from pathlib import Path

from app.core import tools as T

ORDER = ("no_work", "script_not_run", "environment", "tests_failed", "stale_tests", "missing_output", "task_files",
         "named_unchanged", "broken_json", "recheck", "blocked")
MAX_REFUSALS = 3            # per turn: the gate never deadlocks (Mingbird caps each check at 2-3)
RECHECK_MIN_WORDS = 40      # a request this long, or with 3+ lines, gets the one re-read
_NO_MODULE = re.compile(r"No module named ['\"]([A-Za-z0-9_][A-Za-z0-9_.]*)['\"]")

ENV_NOTE = ("[CodeMitra: the last run failed because `{module}` is not installed for this project's Python. That is the "
            "setup, not your code: do not rewrite or retry the code for it. Next: run `python -m pip install {module}` "
            "with run_command (the user approves it), then run the tests again; or, if you should not install, tell "
            "the user plainly that `{module}` must be installed and stop.]")
TESTS_FAILED_NOTE = ("[CodeMitra: your answer says it is done or passing, but the last test run failed ({summary}). Next: "
                     "fix the cause and run the tests again; or, if you cannot, tell the user plainly what still fails. "
                     "Do not say it is done.]")
STALE_NOTE = ("[CodeMitra: your answer says it is done or passing, but you changed a file after the last test run, so "
              "that run does not show the code as it is now. Next: run_tests again, then answer from that result.]")
JSON_NOTE = ("[CodeMitra: {files} is not valid JSON ({error}). Next: write it again from a short Python script with "
             "json.dump (then run the script), not by hand, and check it loads.]")
RECHECK_NOTE = ("[CodeMitra: before you finish, here is the request again:\n\n{request}\n\nCheck every requirement in it "
                "(names, files, formats, numbers, wording). If one is missing, do it now with the tools; if all are "
                "done, give your answer.]")


# E-144 (skill practice 2026-11-18, xlsx after E-143): it wrote build_expenses.py, never ran it, and answered
# "Created `expenses.xlsx` ..." for a file that did not exist. An output file the answer names must exist
_OUTPUT_FILE = re.compile(r"(?<![\w/.\\-])((?:[\w.-]+[/\\])*[\w-][\w.-]*\.(?:xlsx|xlsm|xls|csv|pdf|docx|pptx|json|txt|"
                          r"md|html|png|jpg|jpeg|svg|sql|db|sqlite|zip))(?![\w.])", re.IGNORECASE)
MISSING_NOTE = ("[CodeMitra: your answer names {files}, but {it} does not exist in the project. {hint}Run what makes "
                "it (run_command), check that it exists and holds what was asked, then answer.]")


def missing_outputs(text: str, root: Path, scripts: list[str] | None = None) -> list[str]:
    """E-144: output files named in an answer that do not exist (anywhere in the project, by name)."""
    found, out = [], []
    for m in _OUTPUT_FILE.finditer(text or ""):
        name = m.group(1).replace("\\", "/")
        if name not in found:
            found.append(name)
    for name in found[:12]:
        if (root / name).exists():
            continue
        base = Path(name).name
        try:
            hit = any(p.name.lower() == base.lower() for p in T.walk_files(root))
        except OSError:
            hit = False
        if not hit:
            out.append(name)
    return out


def missing_note(files: list[str], scripts: list[str]) -> str:
    shown = ", ".join(f"`{f}`" for f in files[:4])
    hint = (f"You wrote {', '.join(f'`{s}`' for s in scripts[:2])} but did not run it. " if scripts else "")
    return MISSING_NOTE.format(files=shown, it="it" if len(files) == 1 else "they", hint=hint)


# D-104 B1 (Mingbird check 4, the open half of E-144): files the task names must exist, and a file the answer says it
# changed must show a change in this task. Conservative on purpose: only explicit paths with an extension, only after
# a claim verb, never in a sentence that negates, plans or asks; a refusal costs a model call, a false one costs trust.
_PATH = r"[`'\"]?((?:[\w.-]+[/\\])*[\w-][\w.-]*\.[A-Za-z][A-Za-z0-9]{0,4})(?!\w|\.\w)"
_FILLER = r"(?:\s+[^\s.,;:!?]+){0,4}?"
_TASK_NAMED = re.compile(r"\b(?:write|create|save|generate|produce|export|update|edit|modify)\b"
                         r"(?:\s+(?:it|them|the|a|an|new|file|files|output|results?|to|into|as|named|called)\b){0,4}\s+"
                         + _PATH, re.I)
_CLAIM_DIRECT = re.compile(r"\b(changed|updated|edited|modified|rewrote|fixed|created|wrote)\s+(?:the\s+)?(?:file\s+)?"
                           + _PATH, re.I)
_CLAIM_IN = re.compile(r"\b(changed|updated|edited|modified|rewrote|fixed|added|created|wrote)" + _FILLER
                       + r"\s+(?:in|to|into)\s+(?:the\s+(?:file\s+)?)?" + _PATH, re.I)
_NOT_A_CLAIM = re.compile(r"n't\b|\b(not|never|no|nothing|without|will|i'?ll|should|would|could|can|need|needs|"
                          r"if|once|let me|earlier|previously|already|before|last time)\b|\?\s*$", re.I)
_TASK_NEGATED = re.compile(r"n't\b|\b(not|never|without|unless|if)\b", re.I)
_PLAN_FILES = re.compile(r"^\s*-\s*Files:\s*(.+)$", re.M)
UNCHANGED_NOTE = ("[CodeMitra: you said you changed or created {files}, but {it} {was} not changed in this task. Next: "
                  "make the change, or correct your answer.]")
TASK_FILES_NOTE = ("[CodeMitra: the task names {files}, but {it} {does} not exist. Next: make {obj} with the tools "
                   "(write_file, or run the script that makes {obj}), check {obj}, then answer.]")


def _clauses(text: str) -> list[str]:
    plain = re.sub(r"[*_#>|]+", " ", text or "")
    return [" ".join(p.split()) for p in re.split(r"(?<=[.!?;])\s+|\n+", plain) if p.strip()]


def _exists(root: Path, name: str) -> list[Path]:
    """The files `name` may mean: root/name, or (a bare name) any file of that name in the project."""
    root = Path(root)
    if (root / name).exists():
        return [root / name]
    if "/" in name:
        return []
    try:
        return list(islice((p for p in T.walk_files(root) if p.name.lower() == name.lower()), 3))
    except OSError:
        return []


def task_files(text: str) -> list[str]:
    """The files a task asks to make or change ("write report.md", "update utils.py") and a plan task's `- Files:`
    line, in order, without placeholders such as `<module>.py`."""
    out: list[str] = []
    for line in _PLAN_FILES.findall(text or ""):
        for f in line.split(","):
            f = f.strip().strip("`'\" ").replace("\\", "/")
            if f and "." in Path(f).name and not re.search(r"[<>*{}\s]", f) and f not in out:
                out.append(f)
    for clause in _clauses(text):
        if _TASK_NEGATED.search(clause):
            continue
        for m in _TASK_NAMED.finditer(clause):
            f = m.group(1).replace("\\", "/")
            if f not in out:
                out.append(f)
    return out


def named_missing(text: str, root: Path) -> list[str]:
    """D-104 B1 (a): files the task or plan step names that do not exist in the project."""
    return [f for f in task_files(text)[:12] if not _exists(root, f)]


def task_files_note(files: list[str]) -> str:
    one = len(files) == 1
    return TASK_FILES_NOTE.format(files=", ".join(f"`{f}`" for f in files[:4]), it="it" if one else "they",
                                  does="does" if one else "do", obj="it" if one else "them")


def named_unchanged(said: str, journal: list[dict], root: Path, since: float | None = None) -> list[str]:
    """D-104 B1 (b): files the answer says it changed, edited, updated, fixed in, added to, created or wrote, that this
    task did not change: no entry in its edit journal and (with `since`, a time.time() of the task's start) not modified
    since it started (a script run with run_command changes files without a journal entry). A claimed edit of a file
    that does not exist is left to missing_output; a claimed creation of one is unchanged."""
    root = Path(root)
    touched: list[str] = []
    for e in journal or []:
        try:
            touched.append(Path(str(e.get("path", ""))).resolve().relative_to(root.resolve()).as_posix())
        except (ValueError, OSError):
            touched.append(Path(str(e.get("path", ""))).name)
    claims: list[tuple[str, str]] = []
    for clause in _clauses(said):
        if _NOT_A_CLAIM.search(clause):
            continue
        for rx in (_CLAIM_DIRECT, _CLAIM_IN):
            for m in rx.finditer(clause):
                name = m.group(2).replace("\\", "/")
                name = name[2:] if name.startswith("./") else name
                if name not in [c for c, _ in claims]:
                    claims.append((name, m.group(1).lower()))
    out = []
    for name, verb in claims[:12]:
        if any(t == name or t.endswith("/" + name) for t in touched):
            continue
        hits = _exists(root, name)
        if not hits:
            if verb in ("created", "wrote"):
                out.append(name)
            continue
        if since is not None and any(p.is_file() and p.stat().st_mtime >= since for p in hits):
            continue
        out.append(name)
    return out


def unchanged_note(files: list[str]) -> str:
    one = len(files) == 1
    return UNCHANGED_NOTE.format(files=", ".join(f"`{f}`" for f in files[:4]), it="it" if one else "they",
                                 was="was" if one else "were")


_FRAME = re.compile(r"(?:File \"([^\"]+\.py)\"|^([^\s:][^:\n]*\.py):\d+: in )", re.M)


def missing_module(output: str, root: Path | None = None, declared: str = "") -> str:
    """The library a run could not import ("No module named 'fpdf'" -> "fpdf"), or "" when it is not the setup:
    - the project's own code (trip_splitter, src/trip_splitter): a path problem, not an install;
    - code the task has not written yet (tests import `calc` before calc.py exists): the work, not the setup.
    It is the setup when the library is declared (requirements*.txt, pyproject.toml, or `declared`: the spec's
    Needs), or when the failing import is in the project's own source code rather than only in a test."""
    m = None
    for m in _NO_MODULE.finditer(output or ""):
        pass  # the last one: the import that finally failed
    if not m:
        return ""
    top = m.group(1).split(".")[0]
    if root is None:
        return top
    r = Path(root)
    local = [r / f"{top}.py", r / top, r / "src" / top, r / "src" / f"{top}.py"]
    if any(p.exists() for p in local):
        return ""
    deps = declared
    for name in ("requirements.txt", "requirements-dev.txt", "pyproject.toml", "setup.cfg"):
        try:
            deps += "\n" + (r / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
    if re.search(rf"(?<![\w-]){re.escape(top)}", deps, re.I):
        return top
    frames = [a or b for a, b in _FRAME.findall(output or "")]
    for f in frames:
        name = Path(f.replace("\\", "/")).name  # a Windows path read on Linux too
        if name.endswith(".py") and not (name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"):
            if _own_source(f, r):
                return top  # the project's own code imports it: a library to install
    return ""


def _own_source(frame: str, root: Path) -> bool:
    """E-278: a traceback frame in the project's own code, not Python's (importlib, from `..\\..\\AppData\\...`),
    a venv or site-packages. pytest prints paths relative to the project root."""
    if "site-packages" in frame.replace("\\", "/"):
        return False
    try:
        p = Path(frame.replace("\\", "/"))
        p = (p if p.is_absolute() else root / p).resolve()
        rel = p.relative_to(root.resolve())
    except (ValueError, OSError):
        return False
    return not (rel.parts and rel.parts[0].lower() in (".venv", "venv", "env", ".tox"))


_LIB_PHRASE = re.compile(r"\b([A-Za-z][\w.-]*)\s+(?:library|package|module)\b|\b(?:pip install|install)\s+([A-Za-z][\w.-]*)",
                         re.I)
_NEEDS = re.compile(r"^##\s*Needs\s*\n(.*?)(?=^##\s|^###\s|\Z)", re.I | re.M | re.S)


def declared_libraries(text: str) -> str:
    """The libraries a request or task names as libraries ("with the fpdf library", "pip install x") and a spec's
    `## Needs` list, as one line: what missing_module may treat as declared. Not every word of the text."""
    names = [a or b for a, b in _LIB_PHRASE.findall(text or "")]
    for block in _NEEDS.findall(text or ""):
        names += [re.split(r"[\s(:,]", line.strip().lstrip("-* ").strip("`"), maxsplit=1)[0]
                  for line in block.splitlines() if line.strip().lstrip("-* ")]
    return " ".join(n for n in names if n and n.lower() not in ("the", "a", "this", "that", "python", "none", "-"))


def broken_json(journal: list[dict], root: Path) -> list[tuple[str, str]]:
    """(relative path, error) for each .json file the turn wrote that does not parse (its last content)."""
    last: dict[str, str] = {}
    for e in journal or []:
        p = str(e.get("path", ""))
        if p.lower().endswith(".json") and e.get("after") is not None:
            last[p] = e["after"]
    out = []
    for p, text in last.items():
        try:
            json.loads(text)
        except ValueError as exc:
            try:
                rel = Path(p).resolve().relative_to(Path(root).resolve()).as_posix()
            except (ValueError, OSError):
                rel = Path(p).name
            out.append((rel, str(exc)[:120]))
    return out


def wants_recheck(request: str) -> bool:
    words = len((request or "").split())
    lines = sum(1 for line in (request or "").splitlines() if line.strip())
    return words >= RECHECK_MIN_WORDS or lines >= 3


def env_note(module: str) -> str:
    return ENV_NOTE.format(module=module)


def tests_failed_note(summary: str) -> str:
    return TESTS_FAILED_NOTE.format(summary=(summary or "failed")[:160])


def json_note(bad: list[tuple[str, str]]) -> str:
    return JSON_NOTE.format(files=", ".join(f"`{p}`" for p, _ in bad[:3]), error=bad[0][1] if bad else "")


def recheck_note(request: str) -> str:
    return RECHECK_NOTE.format(request=(request or "").strip()[:2000])


# ── 8 outside_task (step runner): an existing function the task does not name was changed (E-164) ─────────────
# Live 2026-11-21: T3 (a CLI command) also "fixed" optimize_settlements, which it did not name; every check stayed
# green and the settlements came out wrong (C paid 15 of the 10 it owed). Refused once per task; then it is listed.

SCOPE_NOTE = ("[CodeMitra: the tests pass, but you also changed {names}, which your task does not name. Changing "
              "existing code outside the task can break what worked, and no test of this task checks it. Next: undo "
              "those changes with edit_file unless the task really needs them; if it does, say why in one line, then "
              "run_tests again.]")


def _functions(source: str) -> dict[str, tuple[str, int]]:
    """qualified name -> (its source, its first line) for every function and method of a Python file."""
    import ast
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return {}
    out: dict[str, tuple[str, int]] = {}

    def walk(node, prefix=""):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{child.name}"
                if not isinstance(child, ast.ClassDef):
                    out[name] = (ast.get_source_segment(source, child) or "", child.lineno)
                walk(child, name + ".")
    walk(tree)
    return out


def outside_task(journal: list[dict], root: Path, task_text: str) -> list[tuple[str, str, int]]:
    """(path, function, line) of every function that existed before the task and changed, unless the task names it
    and its file is in the task's `- Files:` line (when it has one). Only the task's own text counts, not the plan's
    shared notes (they name everything). Test files are the task's own; new functions are fine."""
    files_line = re.search(r"^\s*-\s*Files:\s*(.+)$", task_text or "", re.M)
    listed = {f.strip().strip("`").replace("\\", "/") for f in files_line.group(1).split(",")} if files_line else set()
    first: dict[str, str | None] = {}
    last: dict[str, str] = {}
    for e in journal or []:
        p = str(e.get("path") or "")
        if not p.endswith(".py") or e.get("kind") != "create_file":
            continue
        first.setdefault(p, e.get("before") if e.get("existed") else None)
        last[p] = e.get("after") or ""
    out = []
    for p, before in first.items():
        try:
            rel = Path(p).resolve().relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            rel = Path(p).name
        if before is None or rel.startswith("tests/") or Path(rel).name.startswith("test_"):
            continue
        old, new = _functions(before), _functions(last[p])
        for name, (src, _) in old.items():
            if name not in new or " ".join(new[name][0].split()) == " ".join(src.split()):
                continue
            if (not listed or rel in listed) and \
                    re.search(rf"\b{re.escape(name.split('.')[-1])}\b", task_text or ""):
                continue  # live T3 said "using optimize_settlements": named, but not its file, so still outside
            out.append((rel, name, new[name][1]))
    return out


def scope_note(items: list[tuple[str, str, int]]) -> str:
    names = ", ".join(f"`{n}` ({p}:{line})" for p, n, line in items[:4])
    return SCOPE_NOTE.format(names=names)


# E-166 (Stage 3 baseline): 12 of 37 "done" claims were false. The task's own test tried only the example in the
# request ('Feb 28 -> Mar 1') and the run ended the moment it passed, so the rule itself was never tested (a whole
# leap year, 'INR 2,50,000.25', amounts kept as text). One round, once per task, before "done".
EDGE_NOTE = ("[CodeMitra: the check passes, but one step is left before done. A test that tries only the example in "
             "the task can pass while the rule is still wrong for other inputs. Next: list 3-5 inputs the task's rule "
             "must also handle that no test tries yet (other formats and prefixes, boundaries, a longer range, empty "
             "or zero, the exact values and types the output must have), add a test for each to {where}, and "
             "run_tests. If one fails, fix the code, not the test. Keep the existing tests. If every such case is "
             "already tested, call finish.]")

# E-167 (Stage 3 baseline, brick-stats): T2/T3 passed, but T1's criterion was false at the end: a later task broke an
# earlier one and nothing ran the earlier check again.
EARLIER_NOTE = ("[CodeMitra: not done yet. This task's check passes, but {task}'s check `{command}` passed before "
                "and fails now ({summary}): this task's change broke it.\n\n{output}\n\nNext: fix the code so both "
                "checks pass (do not change {task}'s test), then run_tests.]")


def edge_note(test_files: list[str]) -> str:
    where = ", ".join(f"`{p}`" for p in test_files[:3]) if test_files else "the task's test file"
    return EDGE_NOTE.format(where=where)


# D-086 #10 (Stage 3 rerun: false done 14/53, the edge round alone did not find the hidden cases): a checklist of the
# tricky inputs the task's own words point to, and a test for each before done. Built by code, not by the model.
CHECKLIST_RULES = [
    (r"price|amount|money|currency|cost|total|₹|\brs\b|inr|rupee",
     "amounts written other ways: a currency sign or word before them (₹, Rs., INR), thousands separators "
     "(1,250.50 and Indian 1,00,000), spaces around"),
    (r"date|day|month|year|leap",
     "dates across a month end, a leap year (2024, 2000), a century that is not a leap year (1900), a whole year"),
    (r"xlsx|excel|sheet|workbook|csv|row|column|spreadsheet",
     "the file's layout kept: the header row, a Total row that stays last with a formula over every item row, and "
     "numbers stored as numbers, not text"),
    (r"delete|remove|drop|filter",
     "several matching rows next to each other, and the first and the last row"),
    (r"average|mean|median|sum|count|list|items|empty",
     "an empty input and a single item"),
    (r"percent|discount|limit|range|between|boundary|minimum|maximum|\bmin\b|\bmax\b|at least|at most|valid",
     "both edges of every allowed range, and a value just outside it (it must be refused)"),
    (r"\bpars|\bstrings?\b|\btext\b|\bslug|\bnames?\b|\bformat",
     "leading and trailing spaces, upper and lower case, punctuation"),
]
CHECKLIST_NOTE = ("[CodeMitra: the check passes, but one step is left before done: test the inputs this kind of task "
                  "usually gets wrong. Add at least one test for each item to {where}, then run_tests:\n{items}\n"
                  "If a new test fails, fix the code, not the test. Keep the existing tests.]")
CHECKLIST_SHORT = ("[CodeMitra: not done yet: the checklist has {n} items, and {added} new test(s) were added. Add a "
                   "test for each item that has none, then run_tests.]")


def input_checklist(text: str) -> list[str]:
    """The checklist for a task, from its own words (and its spec's): every matching rule, then one input the task
    does not show (so a task no rule matches still gets one item)."""
    low = (text or "").lower()
    items = [item for pattern, item in CHECKLIST_RULES if re.search(pattern, low)]
    return items[:4] + ["one input the task does not show at all, chosen by you"]


def checklist_note(items: list[str], test_files: list[str]) -> str:
    where = ", ".join(f"`{p}`" for p in test_files[:3]) if test_files else "the task's test file"
    return CHECKLIST_NOTE.format(where=where, items="\n".join(f"{i}. {x}" for i, x in enumerate(items, 1)))


def count_tests(root: Path, files: list[str]) -> int:
    """The test functions in these files (`def test_...`), 0 for a file that cannot be read."""
    n = 0
    for f in files:
        try:
            n += len(re.findall(r"^\s*(?:async\s+)?def test_", (root / f).read_text(encoding="utf-8"), re.M))
        except OSError:
            pass
    return n


def earlier_note(task_id: str, command: str, summary: str, output: str) -> str:
    tail = "\n".join((output or "").splitlines()[-30:])
    return EARLIER_NOTE.format(task=task_id, command=command, summary=summary, output=tail)


# ── D-109 C5 (Qwen Code Q9, goals/goal-runtime.ts): "blocked" only for a reason outside the model ────────────────
# A small model gives up with "I'm blocked" / "I cannot proceed" while the next step is still in its hands. The claim
# is accepted for a user decision (it asks the user to choose), an outside cause (a tool failed for a reason the code
# cannot change: network, permission, credentials, quota, disk), or the same cause three turns running; otherwise
# the reason goes back and the turn goes on.
_BLOCKED = re.compile(
    r"\b(i\s*(am|'m)\s+(blocked|stuck)|i\s*(can'?t|cannot|can not|am unable to|'m unable to)\s+(proceed|continue|"
    r"complete|finish|go further|move forward|fix (this|it))|(this|it)\s+(is|seems)\s+(blocked|not possible)|"
    r"(cannot|can'?t) be (done|fixed|completed))\b", re.I)
_OUTSIDE = re.compile(
    r"(connection ?(error|refused|reset)|getaddrinfo|name or service not known|could not resolve|network is "
    r"unreachable|timed? ?out|\b40[13]\b|\b429\b|rate.?limit|quota|unauthori[sz]ed|forbidden|permission denied|"
    r"access is denied|authentication|api[_ ]?key|credentials?|no space left|requires? (sudo|admin))", re.I)
_DECISION = re.compile(r"\b(which (one|option|approach|do you)|do you want|would you (like|prefer)|should i|"
                       r"shall i|your (choice|decision|call)|let me know (which|if|whether))\b", re.I)
BLOCKED_STREAK = 3
BLOCKED_NOTE = ("[CodeMitra: you said you are blocked, but no reason outside your control was found: no tool failed "
                "for a network, permission, credential or quota reason, and you did not ask the user to choose. "
                "{last}The next step is still yours: read the failing output again, try a different cause or "
                "another way, and keep going. Say you are blocked only if the user must decide something or a cause "
                "outside the code stops you.]")


def says_blocked(text: str) -> bool:
    return bool(_BLOCKED.search(text or ""))


def asks_decision(text: str) -> bool:
    """The answer hands the user a choice: a question with a choice word."""
    return "?" in (text or "") and bool(_DECISION.search(text or ""))


def outside_cause(tools: list[tuple[str, bool, str]]) -> str:
    """The first line of a failed tool output this turn that shows a cause outside the code, or ''."""
    for _name, ok, out in reversed(tools or []):
        if ok:
            continue
        m = _OUTSIDE.search(out or "")
        if m:
            line = next((ln for ln in (out or "").splitlines() if m.group(0) in ln), m.group(0))
            return line.strip()[:200]
    return ""


def blocked_cause(tools: list[tuple[str, bool, str]]) -> str:
    """What the turn's last failure was (tool + first line, numbers dropped), to tell the same cause from a new one."""
    for name, ok, out in reversed(tools or []):
        if not ok:
            first = next((ln.strip() for ln in (out or "").splitlines() if ln.strip()), "")
            return f"{name}: " + re.sub(r"\d+", "#", first)[:160]
    return ""


def blocked_note(tools: list[tuple[str, bool, str]]) -> str:
    cause = blocked_cause(tools)
    return BLOCKED_NOTE.format(last=f"The last failure: {cause}. " if cause else "")
