"""Plan first (D-065 P4, P5): a small context pack → a short runnable plan → (you: Go / Change / Save / Cancel) →
the steps run one at a time with fresh context → failed steps re-planned once → `.codemitra/resume.md`.

The plan uses the format `/run` understands (`### T1:` … `- Done when: ` + one command in backticks), so the same
plan can also run unattended. `plans.check_text` checks it; problems go back to the planner once.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

PLAN_TIMEOUT_S = 600
MAX_TREE_LINES = 60
MAX_OUTLINED = 5

PLANNER_PROMPT = """You plan coding work for a small local model that does ONE small step at a time with little
context. Write a plan of 2-6 tasks for the request, in exactly this format and nothing else:

# Feature: <one line>

## Goal
<two sentences: what it does when done>

## Design notes
- <exact names: files, functions, classes, numbers the tests can check>

## Tasks

### T1: <small piece>
- Files: `tests/test_<name>.py`, `<path>.py`
- Kind: behaviour
- Do: first write the test, then the code. <one or two sentences>
- Done when: `python -m pytest -q tests/test_<name>.py` passes
- Needs: -

Rules: Kind is behaviour (it changes what the code does: its test is written first and fails now) or cosmetic
(only text, colours, comments or names: Done when is the project's whole test command, no new test). Each task
touches at most 3 files, all listed on its Files line, and can be done in a few edits; every task has ONE Done-when command in
backticks (no && or pipes; python -m pytest ...); paths are relative to the project folder (as in the file tree);
reuse existing files and names from the outlines; Needs names earlier tasks or -. To delete a file or folder, say
"delete `<path>` with delete_file" in Do; never put a test inside it. No text outside the plan."""

SPEC_PROMPT = """You write a feature spec for a small coding model that builds it one task at a time. You get the
request and the project's context. Write the spec in exactly this format and nothing else:

# Feature: <one line>

## Goal
<two sentences: what is true for the user when it is done>

## Out of scope
- <what this feature does not do>

## Criteria
- AC-1: <one observable fact when done> · check: `python -m pytest -q tests/test_ac1_<name>.py`
- AC-2: <another fact> · check: `python -m pytest -q tests/test_ac2_<name>.py`
- AC-3: <a fact only a person can judge: looks, wording> · check: you check

## Needs
- <a library that must be installed, e.g. fpdf2> (or "- none")

## Tasks

### T1: <small piece>
- Files: `tests/test_ac1_<name>.py`, `<path>.py`
- Kind: behaviour
- Criteria: AC-1
- Do: first write the test for AC-1 (it must fail now), then the code. <one or two sentences>
- Done when: `python -m pytest -q tests/test_ac1_<name>.py` passes
- Needs: -

Rules: 2-7 criteria; each criterion is checked by its own NEW test file that its task writes first, so the check
fails before the work and passes after (a check that passes already proves nothing). Tests are for code only: a
README, PRD, plan or other document, a folder layout, or something deleted gets NO test file; its criterion says
"check: you check" and the work is part of a task that changes code. Never use the existing test suite
as a check. Each task touches at most 3 files, names its criteria, and has ONE Done-when command in backticks (no &&
or pipes; python -m pytest ...). Paths are relative to the project folder; reuse existing files and names from the
outlines; Needs names earlier tasks or -. To delete a file or folder, say "delete `<path>` with delete_file" in Do;
never put a test inside it. No text outside the spec."""

REPLAN_PROMPT = """These tasks of the plan failed. Rewrite ONLY them as smaller, clearer tasks (same format, new ids
T101, T102, ...; '- Needs: -'), using what the failure says. No text outside the tasks."""


def _invoke(llm, messages, timeout_s: float = PLAN_TIMEOUT_S) -> str:
    def call() -> str:
        # streamed, not one invoke: over the Kaggle tunnel a reply that sends nothing for 120 s is cut by
        # Cloudflare (error 524, live 2026-11-11); a stream keeps bytes flowing while the plan is written
        if hasattr(llm, "stream"):
            return "".join(str(getattr(c, "content", "") or "") for c in llm.stream(messages))
        return str(getattr(llm.invoke(messages), "content", "") or "")

    from app.core import cancel
    return cancel.call(call, timeout=timeout_s, what="the planner")  # E-193: stops at its next token on timeout


DISCUSSION_MAX_CHARS = 4000


_OFFERED = ": only this, which CodeMitra offered"
_TALK = "\n\nBuild what we discussed just before"  # what follows it is the discussion, not the request
_OFFER_START = re.compile(r"^.*?\b(?:(?:shall|should|can|may) i|(?:do you )?want me to|would you like me to|"
                          r"ready (?:for me )?to|ok(?:ay)? (?:for me )?to|good to)\s+(?:now\s+)?", re.I)


def offer_title(offer: str, talk: str = "") -> str:
    """"Should I create the backend now?" -> "Create the backend": the task a yes agrees to."""
    said = re.sub(r"[\s?.!]+$", "", _OFFER_START.sub("", " ".join((offer or "").split()), count=1))
    said = re.sub(r"\s+(?:right )?now$", "", said, flags=re.I)
    if talk and re.search(r"\b(this|that|it)$", said, re.I):  # "Plan and build this": say what
        said += f": {' '.join(talk.split())[:80]}"
    return said[:1].upper() + said[1:]


def with_discussion(request: str, messages: list, max_chars: int = DISCUSSION_MAX_CHARS, folder: str = "",
                    offer: str = "") -> str:
    """"ok lets build it" after talking an idea through: the task is the discussion, not those four words.
    The last few user messages and CodeMitra's last answer, newest kept first when it is too long (live 2026-11-11).
    `offer`: `request` is a yes to this offer: the offer is the task (E-332, live 2026-12-23: the planner got only
    "yes" and planned another project; with "ok" it planned the last finished work again)."""
    from langchain_core.messages import AIMessage, HumanMessage

    talk = [m for m in messages if isinstance(m, (HumanMessage, AIMessage)) and str(m.content or "").strip()
            and not getattr(m, "tool_calls", None)]
    users = [str(m.content).split(_TALK)[0].strip() for m in talk if isinstance(m, HumanMessage)
             and not str(m.content).lstrip().startswith(("[CodeMitra", "✗"))][-4:]  # CodeMitra's own notes are not yours
    answers = [str(m.content).strip() for m in talk if isinstance(m, AIMessage)]
    parts = [f"- {u[:1200]}" for u in users]
    text = "\n".join(parts) + (f"\n\nCodeMitra's last answer:\n{answers[-1][:2000]}" if answers else "")
    if offer and answers[-3:-1]:  # what "Phase 1" is was often said an answer or two before the offer
        text = "CodeMitra's answers before that:\n" + "\n\n".join(a[:1200] for a in answers[-3:-1]) + \
            "\n\nWhat the user said:\n" + text
        max_chars += 2400
    if len(text) > max_chars:
        text = text[-max_chars:]
    where = f" The work is in the folder `{folder}/`: stay in it." if folder else ""  # E-325
    if offer:
        return (f"{offer_title(offer, users[-1] if users else '')}{_TALK}{_OFFERED} (\"{offer}\") and the user agreed to "
                f"(\"{request}\"). What was asked for earlier and is built already is done: do not plan it again. "
                "When a plan document in the project already describes this work, plan the work itself (the code that "
                "does it), not the document or its folder again."
                f"{where} The discussion, for the details:\n{text}")
    return f"{request}{_TALK}.{where} What you said, in order:\n{text}" if text else request


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9]{2,}", (text or "").lower())}


def context_pack(root: Path, task: str) -> str:
    """What the planner sees: the resume brief, the file tree, and outlines of the files that match the request."""
    from app.core import resume
    from app.core import tools as T
    ws = T.Workspace(Path(root))
    parts = []
    # E-332: for a yes to an offer the last plan is finished work; shown here, the 9B planned it a second time
    brief = "" if _OFFERED in task else resume.brief(Path(root), max_chars=1200)
    if brief:
        parts.append(brief)
    from app.core import specs
    rules = specs.project_rules(Path(root))  # Stage 2.2: your vision, must-haves and rules, when written
    if rules:
        parts.append("## specs/project.md\n" + rules)
    try:
        tree = T.list_files(ws, ".").splitlines()
    except T.ToolError:
        tree = []
    shown = tree[:MAX_TREE_LINES] + ([f"… {len(tree) - MAX_TREE_LINES} more"] if len(tree) > MAX_TREE_LINES else [])
    parts.append("## Files\n" + "\n".join(shown))
    note = projects_note(Path(root))
    if note:
        parts.append(note)
    want = _words(task)
    scored = []
    for line in tree:
        rel = line.strip().rstrip("/")
        if not rel.endswith((".py", ".md", ".js", ".ts", ".toml", ".json")) or "(" in rel:
            continue
        if re.match(r"(?:.*/)?specs/F-\d+", rel):  # an earlier feature's spec: finished work, not this request
            continue
        score = len(want & _words(Path(rel).stem.replace("_", " ").replace("-", " ")))
        score += 0.5 if rel.endswith(".py") else 0
        scored.append((score, rel))
    for _, rel in sorted(scored, reverse=True)[:MAX_OUTLINED]:
        path = Path(root) / rel
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        entries = T.outline_entries(rel, text)
        if entries:
            parts.append(f"## Outline of {rel} ({len(text.splitlines())} lines)\n"
                         + "\n".join(f"{i}: {e}" for i, e in entries[:40]))
    return "\n\n".join(parts)


def extract(text: str) -> str:
    """The plan from a reply: the fenced block that holds it (if any), no chatter before or after."""
    for block in re.findall(r"```[a-zA-Z]*\n(.*?)```", text or "", flags=re.S):
        if "### T" in block:
            text = block
            break
    text = re.sub(r"```[a-zA-Z]*\n?", "", text or "").strip()
    start = min([i for i in (text.find("# Feature"), text.find("### T1")) if i >= 0] or [0])
    return text[start:].strip() + "\n"


def projects_note(root: Path) -> str:
    """E-208: in a folder of several projects, the spec's work goes inside ONE project folder (tests too). Said to
    the planner here; `folder_problem` holds it to it."""
    from app.core import tools as T
    if not T.is_multi_project(Path(root)):
        return ""
    names = T._sub_projects(Path(root))
    return ("## Projects\nThis folder holds several projects: " + ", ".join(f"{n}/" for n in names) + ". Put this "
            "feature inside ONE project folder (the one it belongs to, or a new folder named for it): every path "
            "starts with that folder, tests too, e.g. `<folder>/tests/test_ac1_<name>.py` checked by "
            "`python -m pytest -q <folder>/tests/test_ac1_<name>.py`. Never write files at the top level or in a "
            "top-level tests/ folder.")


_PATH = re.compile(r"(?<![\w./\\-])([\w.-]+(?:[/\\][\w.-]+)*\.(?:py|md|txt|json|toml|cfg|ini|ya?ml|js|ts|html|css))\b")
_PATH_LINE = re.compile(r"^\s*-\s*(?:Files|Done when)\s*:|·\s*check\s*:", re.I)


_PARTS = frozenset({"docs", "doc", "src", "lib", "static", "templates", "assets", "scripts", "data", "examples", "public"})


def _by_project(text: str) -> tuple[list[str], list[str]]:
    """(project folders, paths outside any) of a spec in a folder of projects; `docs/` is a part, not a project."""
    from app.core import tools as T
    paths = spec_paths(text)
    loose = {p for p in paths if "/" not in p or p.split("/")[0] in T.SHARED_DIRS | _PARTS}
    return sorted({p.split("/")[0] for p in paths if p not in loose}), sorted(loose)


def place_in_project(text: str, root: Path | None) -> str:
    """E-335: a spec whose work is in one project folder but whose tests (or a new file) are at the top of a folder
    of projects: code puts them inside that folder, everywhere the spec names them. A file that is there stays."""
    from app.core import tools as T
    if root is None or not T.is_multi_project(Path(root)):
        return text
    tops, loose = _by_project(text)
    if len(tops) != 1:
        return text  # which project is not clear: the planner is asked
    for p in loose:
        if "/" not in p and (Path(root) / p).exists():
            continue
        text = re.sub(r"(?<![\w./\\-])" + re.escape(p) + r"(?![\w/])", f"{tops[0]}/{p}", text)
    return text


def full_tests(text: str, root: Path, focus: str = "", default: str = "python -m pytest -q") -> str:
    """E-334: the test command for the end of a build: in a folder of projects the spec's own project folder(s) and
    test files, never every project's (one of them opened a game window at each build)."""
    from app.core import tools as T
    if not T.is_multi_project(Path(root)):
        return default
    tops, loose = _by_project(text)
    tests = [p for p in loose if re.search(r"(?:^|/)(?:test_[^/]*|[^/]*_test)\.py$", p)]
    what = tops + tests or ([focus] if focus else [])
    return " ".join([default, *what])


def spec_paths(text: str) -> list[str]:
    """The file paths a spec's tasks and checks name: in backticks on Files, Done when and check lines (a
    criterion's own words, "README.md links ...", are not paths)."""
    out = []
    for line in (text or "").splitlines():
        if _PATH_LINE.search(line):
            line = re.split(r"·\s*check\s*:", line, maxsplit=1, flags=re.I)[-1]  # a criterion's words are not paths
            for code in re.findall(r"`([^`]+)`", line):
                out += [p.replace("\\", "/") for p in _PATH.findall(code)]
    return out


def spec_folder(text: str) -> str:
    """The one top-level folder every path of the spec is in, or '' (paths at the top, or in several folders)."""
    tops = {p.split("/")[0] if "/" in p else "" for p in spec_paths(text)}
    return next(iter(tops)) if len(tops) == 1 else ""


def folder_problem(text: str, root: Path | None) -> str:
    """E-208: a spec in a folder of projects whose files are not all inside one project folder ('' when fine).
    Its tests at the top made the whole folder look like one project, and every later test run collected every
    project's tests."""
    from app.core import tools as T
    if root is None or not T.is_multi_project(Path(root)):
        return ""
    paths = spec_paths(text)
    loose = sorted({p for p in paths if "/" not in p or p.split("/")[0] in T.SHARED_DIRS})
    if loose:
        return (f"this folder holds several projects, but {', '.join(loose[:3])} "
                f"{'is' if len(loose) == 1 else 'are'} not inside a project folder: put every file, tests too, "
                f"under one project folder (e.g. `{(_by_project(text)[0] or ['<folder>'])[0]}/tests/test_ac1_x.py`)")
    tops = sorted({p.split("/")[0] for p in paths})
    if len(tops) > 1:
        return f"the files are in {len(tops)} project folders ({', '.join(tops)}): keep this feature in one"
    return ""


def make_spec(llm, task: str, pack: str, *, feedback: str = "", previous: str = "",
              root: Path | None = None) -> tuple[str, str]:
    """Stage 2.2: (spec text, problem). A feature spec (criteria with checks, needs, tasks in the runnable plan
    format); one repair round when specs.check (or, in a folder of projects, folder_problem) finds problems."""
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
    from app.core import specs

    def problems(t: str) -> str:
        spec, p = specs.check(t)
        found = [x.rstrip(".") for x in (p, folder_problem(t, root), old_checks(spec, root), needless_tests(t, spec)) if x]
        return "; ".join(found) + "." if found else ""

    ask = f"Request:\n{task}\n\nProject:\n{pack}"
    if previous:
        ask += f"\n\nYour previous spec:\n{previous}\n\nChange it like this: {feedback}"
    msgs = [SystemMessage(content=SPEC_PROMPT), HumanMessage(content=ask)]
    text = place_in_project(extract_spec(_invoke(llm, msgs)), root)
    problem = problems(text)
    if problem:
        msgs += [AIMessage(content=text),
                 HumanMessage(content=f"The spec cannot run: {problem} Write the whole spec again, fixed.")]
        text = place_in_project(extract_spec(_invoke(llm, msgs)), root)
        problem = problems(text)
    return text, problem


_DOC_TEST = re.compile(r"test_(?:ac\d+_)?(?:readme|prd|docs?|documentation|changelog|folders?|structure|layout|deleted?|"
                       r"removed?|removal|deletion)(?:_\w+)?\.py$", re.I)
_DELETES = re.compile(r"\b(?:delete|remove)\s+(?:the\s+)?`([^`]+)`", re.I)


def needless_tests(text: str, spec) -> str:
    """E-354 (the user: "codemitra is writing unnecessary test"): a test file for a document, a folder layout or a
    deletion; E-353: a check inside the folder the plan deletes. '' when fine."""
    out = []
    checks = {c.id: _PATH.findall(c.check) for c in spec.criteria if not c.by_you}
    code = [p for p in spec_paths(text) if re.search(r"\.(py|js|ts|tsx|jsx|html|css)$", p) and not re.match(r"test_", Path(p).name)]
    for cid, paths in checks.items():
        for p in paths:
            if code and _DOC_TEST.search(p):
                out.append(f"{cid} needs no test file ({p}): documents, folders and deletions are not tested; write "
                           "`check: you check` and drop that test")
    listed = {p for p in spec_paths(text) if _DOC_TEST.search(p)} - {p for paths in checks.values() for p in paths}
    for p in sorted(listed) if code else []:  # live 2026-12-24: "you check", and still a README test in the step's files
        out.append(f"{p} is a test file for a document, a folder or a deletion: drop it, and do that work in the task "
                   "that changes the code")
    for gone in _DELETES.findall(text):
        folder = gone.replace("\\", "/").rstrip("/") + "/"
        inside = sorted({p for paths in checks.values() for p in paths if p.startswith(folder)})
        if inside:
            out.append(f"{inside[0]} is inside {folder}, which this spec deletes: it cannot check anything after that")
    return "; ".join(out[:3])


def old_checks(spec, root: Path | None) -> str:
    """E-335 (live 2026-12-23): AC-2 of a new project was "passed" by another feature's test_ac2_requirements.py."""
    if root is None:
        return ""
    old = sorted({p for c in spec.criteria if not c.by_you for p in _PATH.findall(c.check)
                  if re.match(r"test_ac\d+_", Path(p).name) and (Path(root) / p).is_file()})
    return (f"{', '.join(old[:3])} {'is' if len(old) == 1 else 'are'} there already, from an earlier feature: give this "
            "feature's checks new file names") if old else ""


def extract_spec(text: str) -> str:
    """The spec from the reply: from its '# Feature' line (thinking or chatter before it dropped)."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:markdown|md)?\s*\n|\n```\s*$", "", text)
    text = re.sub(r"(?m)(?<=[.!?)`])[ \t]+<one or two sentences>[ \t]*$", "", text)  # copied after a finished line
    at = re.search(r"^#\s*Feature", text, re.M)
    return (text[at.start():] if at else text).strip() + "\n"


def slug(task: str) -> str:
    words = re.findall(r"[a-z0-9]+", (task or "").lower())[:5]
    return "-".join(words) or "task"


def save(root: Path, task: str, text: str) -> Path:
    """`<project>/<slug>.plan.md`: in the project folder, so `/run` runs it there too."""
    path = Path(root) / f"{slug(task)}.plan.md"
    if path.exists():
        path = Path(root) / f"{slug(task)}-{time.strftime('%H%M%S')}.plan.md"
    path.write_text(text, encoding="utf-8")
    return path


def replan_failed(llm, plan_text: str, failures: dict) -> str:
    """Tasks for the failed ones, smaller (ids R1..), or "" when the planner cannot."""
    from langchain_core.messages import HumanMessage, SystemMessage
    from app.core import plans
    from app.core.loop import parse_plan
    header, _ = parse_plan(plan_text)
    detail = "\n".join(f"- {tid}: {why}" for tid, why in failures.items())
    msgs = [SystemMessage(content=PLANNER_PROMPT + "\n\n" + REPLAN_PROMPT),
            HumanMessage(content=f"The plan:\n{plan_text}\n\nFailed:\n{detail}")]
    try:
        tasks = extract(_invoke(llm, msgs))
    except TimeoutError:
        return ""
    text = header.rstrip() + "\n\n## Tasks\n\n" + tasks[tasks.find("### "):] if "### " in tasks else ""
    if not text:
        return ""
    n, problem = plans.check_text(text)
    return "" if problem or not n else text


def end_problems(final: str, final_passed: bool, before: dict | None, not_met: list[str]) -> tuple[list[str], bool]:
    """E-333: (what keeps a build whose steps all passed from being done, whether it is only that the project's tests
    failed before it too). Live 2026-12-23: four builds said "done" next to "2 errors". No tests at all is no failure."""
    out = []
    failed = not final_passed and not _NO_TESTS.search(final or "")
    was = str((before or {}).get("summary") or "")
    old = failed and bool(before) and not before.get("passed") and bool(re.search(r"\d+ (failed|error)|timed out", was))
    if failed:
        out.append(f"the project's tests fail: {final}" + (f" (before this build too: {was})" if old else ""))
    if not_met:
        out.append(f"not met: {', '.join(not_met)}")
    return out, old and not not_met


_NO_TESTS = re.compile(r"no tests ran(?! .*error)|collected 0 items(?! .*error)")


def resume_note(task: str, plan_path: Path | None, results: dict, final_tests: str, stopped_at: str = "",
                problems: list[str] | None = None) -> str:
    """`.codemitra/resume.md`: what the plan did, so "where did we stop" is instant next time. `stopped_at`: the step
    you stopped it at; "all tasks passed" is said only when every task ran and passed (E-318)."""
    lines = [f"# Plan: {task.splitlines()[0][:120] if task.strip() else ''}", f"{time.strftime('%Y-%m-%d %H:%M')}"
             + (f" · plan file: {plan_path.name}" if plan_path else "")]
    next_step = ""
    for tid, r in results.items():
        ok = r.get("status") == "passed"
        lines.append(f"- {tid} {'✓' if ok else '✗'} {r.get('title', '')}: {r.get('tests', '')}".rstrip(": "))
        if not ok and not next_step:
            next_step = f"{tid} {r.get('title', '')}: {str(r.get('summary', ''))[:160]}"
    lines.append(f"- all tests at the end: {final_tests}")
    lines.append("")  # its own line: in markdown it ran on behind the last bullet
    if stopped_at:
        lines.append(f"Next: you stopped it at {stopped_at}; look at the changes, then ask again for what is left.")
    elif next_step or not results:
        lines.append(f"Next: {next_step or 'nothing was built; ask again when you want it.'}")
    elif problems:
        lines.append(f"Next: the steps are built, but {'; '.join(problems)}.")
    else:
        lines.append("Next: all tasks passed; review the changes (`git diff`).")
    return "\n".join(lines) + "\n"
