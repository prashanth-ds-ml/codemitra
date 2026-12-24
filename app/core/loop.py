"""The core agent loop (M1): model -> tools -> results -> repeat, until the tests pass or a limit is hit.

One loop for everything: `codemitra solve`, the plan runner, and (next) the terminal chat. Built for small models:
- the tests decide "done", not the model: a passing test run ends the task;
- a step limit, a repeat guard and a cap on failed test runs stop a stuck model;
- one retry on a failed model call; an empty reply is a mistake the model is told about, never a pass (L-002);
- old tool output is dropped when the context fills, so a long task stays inside num_ctx (L-001);
- every event is recorded to a JSONL file with authorship "mitra" (D-022).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

# engine_lc builds its notes as L.HumanMessage / L.ToolMessage, and tests spy on them there
from langchain_core.messages import HumanMessage, ToolMessage  # noqa: F401

from app.core import rules as RULES
from app.core import tools as T
from app.core.scrub import scrub_obj

SYSTEM_PROMPT = """You are CodeMitra, a coding agent. You work inside one project folder using tools.

How to work:
1. Look first: list_files, then read the files that matter (the task, plan.md, the tests).
2. Make small changes. Read a file before you edit it. Create new files with write_file.
3. Run run_tests after each change. Read the failures and fix the code.
4. Never change files under tests/. Make the code pass the tests as they are.
5. When the tests pass you are done; call finish with one line about what you did.

Keep replies short. Use tools instead of describing what you would do. Paths are relative to the project folder.
Report outcomes faithfully: if a test failed or you did not run it, say so. Never say done for something you did
not verify. Say which parts you checked (a test or command you ran, a file you read) and which you only assumed."""

COMPACT_AT = 0.75        # share of num_ctx at which old tool output is dropped
FRESH_AT = 0.9           # share of num_ctx at which a fresh round starts (with a handoff note)
KEEP_RECENT = 8          # messages always kept in full
CALL_TIMEOUT_S = 600     # one model call; a stalled call counts as a failed call
SCHEMA_VERSION = 2       # record rows: 2 = Stage 1 (session_id, spec ids, change / claim rows, time split, tags)


@dataclass
class Event:
    kind: str            # "think" | "say" | "tool" | "result" | "tests" | "note" | "done"
    data: dict


@dataclass
class RunResult:
    status: str                      # "passed" | "failed" | "stopped" | "stuck" (D-094 C4) | "needs_env" | "error"
    summary: str
    steps: int = 0
    tests: T.TestRun | None = None
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0
    changed: list[str] = field(default_factory=list)
    record_path: str = ""
    needs: str = ""  # Stage 2.4: the library the task needs installed (status "needs_env")
    outside: list = field(default_factory=list)  # E-164: existing functions changed that the task does not name
    verified: str = ""       # D-104 B2: what a test run after the last change showed (from the records)
    not_verified: str = ""   # D-104 B2: files changed after the last passing test run, and why

    def to_json(self) -> dict:
        return {"status": self.status, "summary": self.summary, "steps": self.steps, "needs": self.needs,
                "verified": self.verified, "not_verified": self.not_verified,
                "outside_task": [f"{p}:{line} {n}" for p, n, line in self.outside],
                "tests_passed": bool(self.tests and self.tests.passed),
                "tests": self.tests.summary if self.tests else "", "tokens_in": self.tokens_in,
                "tokens_out": self.tokens_out, "seconds": round(self.seconds, 1), "changed": self.changed,
                "record": self.record_path}


def _role(m) -> str:
    return {"system": "system", "human": "user", "ai": "assistant", "tool": "tool"}.get(getattr(m, "type", ""), "user")


def message_dict(m) -> dict:
    """A LangChain message as plain data, nothing cut (traces, D-041)."""
    d = {"role": _role(m), "content": m.content if isinstance(m.content, str) else json.dumps(m.content, default=str)}
    if getattr(m, "tool_calls", None):
        d["tool_calls"] = [{"name": c.get("name"), "args": c.get("args"), "id": c.get("id")} for c in m.tool_calls]
    if getattr(m, "tool_call_id", None):
        d["tool_call_id"] = m.tool_call_id
    thinking = (getattr(m, "additional_kwargs", None) or {}).get("reasoning_content")
    if thinking:
        d["thinking"] = thinking
    return d


def _fp(d: dict) -> str:
    import hashlib
    return hashlib.sha1(json.dumps(d, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


# D-109 C5 (Qwen Code Q9): who each record row came from. user: what you typed or decided; tool: what a tool or test
# run returned (evidence); model: what the model said or chose (a claim, never evidence); harness: CodeMitra's own
# steps. A check that counts evidence reads only `tool` rows.
SOURCES = {
    "user": ("turn_start", "user_edit", "feedback", "session_rating", "declined", "signal", "approval", "stopped",
             "answer"),
    "tool": ("tool", "tests", "reproduce", "fail_first", "write", "change", "outside_read", "evidence"),
    "model": ("model", "text_tool_calls", "bad_tool_call", "empty_answer", "claim", "cannot", "promise", "phase",
              "unclosed_think", "model_labels", "criteria_answers", "blocked", "fix_refused"),
}
_SOURCE_OF = {kind: src for src, kinds in SOURCES.items() for kind in kinds}


def source_of(kind: str) -> str:
    return _SOURCE_OF.get(kind, "harness")


class Recorder:
    """Append-only JSONL record of a run (authorship per part, D-022), mirrored to the central store (D-041).

    With traces on, every model call is also saved in full next to the record (`traces/<record>.jsonl`): the
    messages the model got, its reply with thinking and tool calls, model and context. The system prompt + tool specs
    are saved once (`prompt` row, by hash); a call stores only the messages new since the call before it when the
    history just grew (`base`), else all of them (after compaction or a fresh round). `rebuild_calls` undoes this."""

    def __init__(self, path: Path | None, *, traces: bool = True):
        self.path = path
        self.trace_path = (path.parent / "traces" / f"{path.stem}.jsonl") if (path and traces) else None
        self.ctx: dict = {}  # Stage 1.2: added to every row and call (e.g. session_id); set by the owner
        self.seen: list[str] = []  # kinds written since the owner last cleared it (a chat turn)
        self.model_s = 0.0  # Stage 1.7: seconds of every traced model call, summed (the owner takes differences)
        self._prompts: set[str] = set()
        self._calls = 0
        self._last: list[str] = []  # fingerprints of the last call's input + reply
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def _append(self, path: Path, row: dict) -> None:
        # secrets never reach a record or a trace: both may become training data (D-022)
        line = json.dumps(scrub_obj(row), ensure_ascii=False, default=str) + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(line)
        from app.core import store
        store.append(path, line)  # central copy: never lost with the project (D-041)

    def write(self, kind: str, **data) -> None:
        if not self.path:
            return
        self.seen.append(kind + ("_stall" if data.get("stalled") else ""))  # Stage 1.8: the turn's rows, for tags
        self._append(self.path, {"t": time.time(), "kind": kind, "author": data.pop("author", "mitra"),
                                 "source": data.pop("source", source_of(kind)), "v": SCHEMA_VERSION, **self.ctx,
                                 **data})

    def tool_output(self, output: str, **meta) -> None:
        """Stage 1.3: a tool output too long for its record row, kept in full in the trace. Never raises."""
        if not self.trace_path:
            return
        try:
            self._append(self.trace_path, {"t": time.time(), "kind": "tool_output", "v": SCHEMA_VERSION, **self.ctx,
                                           **meta, "output": output})
        except Exception:
            pass

    def trace(self, messages: list, reply, *, tools: list | None = None, model: str = "", num_ctx: int = 0,
              seconds: float | None = None, thinking: str = "", **meta) -> None:
        """Save one model call in full. Never raises: a trace must not break a run."""
        if seconds:
            self.model_s += float(seconds)
        if not self.trace_path:
            return
        try:
            msgs = [message_dict(m) for m in messages]
            prompt = ""
            if msgs and msgs[0]["role"] == "system":
                prompt = _fp({"system": msgs[0]["content"], "tools": tools or []})[:16]
                if prompt not in self._prompts:
                    self._prompts.add(prompt)
                    self._append(self.trace_path, {"t": time.time(), "kind": "prompt", "hash": prompt,
                                                   "system": msgs[0]["content"], "tools": tools or []})
                msgs[0] = {"role": "system", "prompt": prompt}
            fps = [_fp(m) for m in msgs]
            grew = bool(self._last) and fps[:len(self._last)] == self._last
            new = msgs[len(self._last):] if grew else msgs
            out = message_dict(reply) if reply is not None else None
            if out is not None and thinking and "thinking" not in out:
                out["thinking"] = thinking  # the chat streams thinking separately from the reply
            self._calls += 1
            meta_in, meta_out = _tokens(reply) if reply is not None else (0, 0)
            from app.core import runinfo, runlog
            self._append(self.trace_path, {
                "t": time.time(), "kind": "call", "id": self._calls, "base": self._calls - 1 if grew else None,
                "author": "mitra", "model": model, "num_ctx": num_ctx, "prompt": prompt, "new": new, "reply": out,
                "seconds": round(seconds, 2) if seconds is not None else None, "tokens_in": meta_in,
                "tokens_out": meta_out, "code_version": runinfo.code_version(), "v": SCHEMA_VERSION, **self.ctx,
                **(runinfo.ollama_timings(reply) if reply is not None else {}),
                **runlog.gen_ai_fields(model=model, tokens_in=meta_in, tokens_out=meta_out), **meta})
            self._last = fps + ([_fp(out)] if out else [])
        except Exception:
            pass


def rebuild_calls(rows: list[dict]) -> list[dict]:
    """From trace rows back to full calls: [{"messages": [...], "reply": {...}, "tools": [...], **meta}]."""
    prompts = {r["hash"]: r for r in rows if r.get("kind") == "prompt"}
    out, history = [], []
    for r in rows:
        if r.get("kind") != "call":
            continue
        base = history if r.get("base") is not None else []
        msgs = base + [dict(m) for m in r.get("new") or []]
        p = prompts.get(r.get("prompt") or "")
        full = [{"role": "system", "content": p["system"]} if (m.get("role") == "system" and "prompt" in m and p)
                else m for m in msgs]
        out.append({**{k: v for k, v in r.items() if k not in ("new",)}, "messages": full,
                    "tools": p["tools"] if p else []})
        history = msgs + ([r["reply"]] if r.get("reply") else [])
    return out


def _tokens(msg) -> tuple[int, int]:
    meta = getattr(msg, "usage_metadata", None) or {}
    return int(meta.get("input_tokens", 0) or 0), int(meta.get("output_tokens", 0) or 0)


def _strip_think(text: str) -> str:
    return re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()


def handoff_note(task: str, ws: T.Workspace, last: T.TestRun | None, round_no: int, reason: str) -> str:
    """Short status for a fresh round (dsh tool-ralph): what was done, the evidence, the next step."""
    tail = "\n".join((last.output if last else "").splitlines()[-25:])
    changed = ", ".join(sorted(ws.changed)) or "none"
    return (f"Task:\n{task}\n\nThis is round {round_no}; the previous round ended because {reason}.\n"
            f"- Files changed so far (kept on disk): {changed}\n"
            f"- Last test result: {last.summary if last else 'not run yet'}\n"
            + (f"- Last test output (end):\n{tail}\n" if tail else "")
            + "- Next step: read the failing test and the code it calls, fix the cause, then run_tests.\n"
            f"Test command: {ws.test_command}")


ENGINE = "langgraph"  # D-086..D-090: the only loop (LangChain create_agent + LangGraph); written on every record


def _lc(name: str):
    """One of the LangChain / LangGraph modules (engine_lc, chat_lc, plan_lc). E-179: `codemitra update` pulls the
    code, and the new packages need a reinstall; without them CodeMitra says what to run instead of a traceback."""
    import importlib
    try:
        return importlib.import_module(f"app.core.{name}")
    except ImportError as exc:
        raise RuntimeError(f"CodeMitra needs langchain and langgraph, which this install does not have ({exc}). "
                           "Run `codemitra update` in a terminal: it installs them.") from exc


def run_tool(ws: T.Workspace, name: str, args: dict) -> tuple[str, T.TestRun | None]:
    """Run one tool; mistakes come back as text starting with ✗ (never an exception). A file tool's result carries the
    project rules for that file, once per turn (D-109 C1, `app/core/rules.py`)."""
    out, run = _run_tool(ws, name, args or {})
    if name in RULES.FILE_TOOLS and not out.startswith("✗"):
        try:
            out += RULES.note_for(ws.root, ws.rel(ws.path(str((args or {}).get("path", "")))), ws.rules_given)
        except (T.ToolError, OSError, ValueError):
            pass  # a rule never breaks a tool
    return out, run


def _run_tool(ws: T.Workspace, name: str, args: dict) -> tuple[str, T.TestRun | None]:
    try:
        if name == "list_files":
            return T.list_files(ws, args.get("path", ".")), None
        if name == "read_file":
            return T.read_file(ws, args.get("path", ""), args.get("start", 1), args.get("end", 0)), None
        if name == "search":
            return T.search(ws, args.get("pattern", ""), args.get("path", ".")), None
        if name == "package_info":
            return T.package_info(ws, args.get("name", "")), None
        if name == "make_dir":
            return T.make_dir(ws, args.get("path", "")), None
        if name == "write_file":
            return T.write_file(ws, args.get("path", ""), args.get("content", "")), None
        if name == "edit_file":
            return T.edit_file(ws, args.get("path", ""), args.get("old", ""), args.get("new", "")), None
        if name == "append_file":
            return T.append_file(ws, args.get("path", ""), args.get("content", "")), None
        if name == "check_code":
            return T.check_code(ws, args.get("path", ".") or "."), None
        if name == "delete_file":  # D-121
            from app.core import deletes
            return deletes.delete(ws, str(args.get("path", ""))), None
        if name == "run_script":  # D-111 W4 / E-284
            return T.run_script(ws, str(args.get("path", "")), str(args.get("args", "") or "")), None
        if name == "run_tests":
            folder, path = str(args.get("folder") or "").strip("/\\"), str(args.get("path") or "")
            if folder and path:  # E-126: a path inside the project folder is given relative to it
                full, base = ws.path(path), ws.path(folder)
                try:
                    path = full.relative_to(base).as_posix()
                except ValueError:
                    folder = ""  # a file outside the project folder: run from the workspace root
            named = ws.path(str(args.get("path"))) if args.get("path") else None
            if (named is not None and named.is_file() and named.suffix == ".py"
                    and not re.match(r"test_|conftest|.*_test\.py$", named.name)):
                from app.core import deletes
                deletes.check_script(ws, named)  # E-361: pytest runs the code of any file it is given
            extra = T.test_args(ws, "", str(args.get("keyword") or ""), bool(args.get("first_failure")))
            if path:
                extra = [path if folder else ws.rel(ws.path(path))] + extra
            run = T.run_tests(ws, extra=extra, folder=folder)
            head = "PASSED" if run.passed else "FAILED"
            scope = f" ({' '.join(([f'in {folder}/'] if folder else []) + extra)})" if extra or folder else ""
            return f"{head}{scope}: {run.summary}\n\n{run.output}", run
        return (f"✗ Unknown tool '{name}'. Tools: list_files, read_file, search, make_dir, write_file, edit_file, "
                "append_file, delete_file, check_code, run_tests, finish."), None
    except T.ToolError as exc:
        return f"✗ {exc}", None
    except Exception as exc:  # a crash in a tool is reported, never fatal (E-018)
        return f"✗ {name} failed: {type(exc).__name__}: {exc}", None


def solve(
    task: str,
    ws: T.Workspace,
    llm,
    *,
    max_steps: int | None = None,
    max_failed_finishes: int = 3,
    num_ctx: int = 65536,
    on_event: Callable[[Event], None] | None = None,
    record_path: Path | None = None,
    context: str = "",
    call_timeout: float = CALL_TIMEOUT_S,
    fresh_round_after: int | None = None,
    max_rounds: int = 3,
    rollback: bool = False,
    harness=None,
    record_ctx: dict | None = None,
    edge_cases: bool = False,
    keep_checks: list[tuple[str, str]] | None = None,
    fallback_llm=None,
    fallback_ctx: int = 0,
) -> RunResult:
    """Work on `task` in `ws` until `ws.test_command` passes or a limit is hit.
    `edge_cases` (E-166): once, when the check first passes, ask for tests of the rule beyond the task's example.
    `keep_checks` (E-167): (task id, command) of earlier tasks' checks that must still pass before "done".
    The loop is LangChain's create_agent + CodeMitra's middleware (engine_lc.py, D-086, the only one since D-090)."""
    return _lc("engine_lc").solve(task, ws, llm, max_steps=max_steps, max_failed_finishes=max_failed_finishes,
                                  num_ctx=num_ctx, on_event=on_event, record_path=record_path, context=context,
                                  call_timeout=call_timeout, fresh_round_after=fresh_round_after,
                                  max_rounds=max_rounds, rollback=rollback, harness=harness, record_ctx=record_ctx,
                                  edge_cases=edge_cases, keep_checks=keep_checks, fallback_llm=fallback_llm,
                                  fallback_ctx=fallback_ctx)


@dataclass
class PlanTask:
    id: str
    title: str
    body: str
    test_command: str
    needs: list[str]


def parse_plan(text: str) -> tuple[str, list[PlanTask]]:
    """Split a plan in the playground format (docs/PLAN_FORMAT.md) into its header and tasks."""
    parts = re.split(r"^### (T\d+):\s*(.*)$", text, flags=re.M)
    header = parts[0].replace("## Tasks", "").strip()
    tasks = []
    for i in range(1, len(parts) - 2, 3):
        tid, title, body = parts[i], parts[i + 1].strip(), parts[i + 2].strip()
        cmd = re.search(r"Done when:\s*`([^`]+)`", body)
        needs = re.search(r"Needs:\s*(.*)", body)
        need_ids = re.findall(r"T\d+", needs.group(1)) if needs else []
        tasks.append(PlanTask(tid, title, body, cmd.group(1) if cmd else "", need_ids))
    return header, tasks


def _git(ws: T.Workspace, *args: str) -> tuple[int, str]:
    import subprocess

    try:
        p = subprocess.run(["git", *args], cwd=ws.root, capture_output=True, text=True, timeout=60,
                           encoding="utf-8", errors="replace")
        return p.returncode, (p.stdout + p.stderr).strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def start_branch(ws: T.Workspace) -> tuple[str, str]:
    """Work on a new branch codemitra/plan-<time> so the user's branch is never touched. Returns (branch, error)."""
    code, top = _git(ws, "rev-parse", "--show-toplevel")
    if code != 0:
        return "", "not a git repository"
    code, now = _git(ws, "symbolic-ref", "--short", "HEAD")
    if code == 0 and now.startswith("codemitra/"):  # E-292: the chat already made the work branch
        return now, ""
    branch = time.strftime("codemitra/plan-%Y%m%d-%H%M%S")
    code, out = _git(ws, "switch", "-c", branch)
    return (branch, "") if code == 0 else ("", out)


def commit_task(ws: T.Workspace, files: list[str], message: str) -> str:
    """Commit only the task's files. Returns the short hash, or "" if nothing was committed."""
    if not files:
        return ""
    _git(ws, "add", "--", *files)
    code, _ = _git(ws, "commit", "-m", message, "--", *files)
    if code != 0:  # no git identity on this machine: commit as CodeMitra, as the Fix workflow does
        code, _ = _git(ws, "-c", "user.name=CodeMitra", "-c", "user.email=codemitra@localhost", "commit", "-m",
                       message, "--", *files)
    if code != 0:
        return ""
    return _git(ws, "rev-parse", "--short", "HEAD")[1]


def needs_help(task: "PlanTask", res: RunResult, files: list[str]) -> str:
    out = res.tests.output if res.tests else ""
    tail = "\n".join(out.splitlines()[-20:])
    return (f"### {task.id}: {task.title}: needs help\n- Result: {res.status}: {res.summary}\n"
            f"- Files it tried: {', '.join(files) or 'none'} (changes rolled back)\n"
            f"- Test command: `{task.test_command}`\n" + (f"- Last test output:\n```\n{tail}\n```\n" if tail else ""))


def run_plan(plan_text: str, ws: T.Workspace, llm, *, full_test_command: str, max_steps: int | None = None,
             on_event: Callable[[Event], None] | None = None, record_dir: Path | None = None,
             num_ctx: int = 65536, git: bool = True, rollback: bool = True, harness=None,
             record_ctx: dict | None = None, fail_first: bool = False, resume: bool = False,
             fallback_llm=None, fallback_ctx: int = 0, min_ram_gb: float | None = None) -> dict:
    """For each task: implement until its 'Done when' command passes; then run the full tests.
    `fail_first` (Stage 2.2, E-151): run each task's check before the task; one that already passes tests nothing
    about it, so the task is not built (status "check_passes") and the plan goes back to be fixed. A spec build
    (fail_first) also gets the edge-case round (E-166); every plan keeps earlier tasks' checks passing (E-167).
    D-086 #6: a LangGraph graph with checkpoints (plan_lc.py); `resume` continues a stopped run from its next
    task."""
    return _lc("plan_lc").run_plan(plan_text, ws, llm, full_test_command=full_test_command, max_steps=max_steps,
                                   on_event=on_event, record_dir=record_dir, num_ctx=num_ctx, git=git,
                                   rollback=rollback, harness=harness, record_ctx=record_ctx, fail_first=fail_first,
                                   resume=resume, fallback_llm=fallback_llm, fallback_ctx=fallback_ctx,
                                   min_ram_gb=min_ram_gb)
