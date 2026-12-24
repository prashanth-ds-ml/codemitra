"""The run log (D-111 W1, WORKFLOWS.md "Shared part 2"): one schema for every workflow.

Every workflow writes through `loop.Recorder` (one JSON line per event, `source`, schema version, secrets scrubbed,
mirrored to `~/.codemitra/data/runs`). This module adds what the workflows share:

- `begin(rec, workflow, ...)`: every later row carries `run_id`, `workflow` and `backend` (laptop / kaggle / ...).
- `answer(rec, question, choice, ...)`: every question CodeMitra asks you and your answer, as a `user` row.
- `end(rec, outcome, ...)`: the run's result (`done` / `failed` / `stopped` / `not_checked`).
- OpenTelemetry GenAI names (`gen_ai.*`) on model-call rows, so standard tools can read the traces.
- `prune(runs_dir)`: the project's own logs are kept 30 days or up to 500 MB; runs that failed or that you marked to
  learn from are always kept, whole (record, trace, app logs), and so are the step runner's records. The central
  copy is never pruned (D-041).
- `ignore_private(root)`: the logs and local state in `.codemitra/` stay out of git.
"""
from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path

WORKFLOWS = ("chat", "change", "fix", "run", "command", "improve")
OUTCOMES = ("done", "failed", "stopped", "not_checked")
KEEP_DAYS = 30
KEEP_MB = 500
# rows that make a run worth keeping past the limits: a failure, or something you marked to learn from
_KEEP_KINDS = ("error", "fix_refused", "stuck", "report")
_FAILED_OUTCOMES = ("failed", "tests_failed", "error", "stuck")
_NEVER = ("criteria.jsonl",)  # state, not a log: spec_status reads the criteria answers from it


def new_run_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


def backend_name() -> str:
    """Where the model runs, for every row (fit rule 11): `kaggle` when a remote is active, else `laptop`."""
    try:
        from app import remote
        state = remote.active()
        return str((state or {}).get("name") or "remote") if state else "laptop"
    except Exception:
        return "laptop"


def begin(rec, workflow: str, *, backend: str | None = None, run_id: str | None = None, **data) -> str:
    """Start a workflow run on `rec`: sets the shared fields and writes a `run_start` row. Returns the run id."""
    if workflow not in WORKFLOWS:
        raise ValueError(f"unknown workflow {workflow!r}")
    rid = run_id or new_run_id()
    rec.ctx.update(run_id=rid, workflow=workflow, backend=backend or backend_name())
    rec.write("run_start", **data)
    return rid


def answer(rec, question: str, choice: str, *, options: str = "", default: str = "", unattended: bool = False,
           **data) -> None:
    """Record one question and your answer (a `user` row). Unattended answers are marked as such."""
    rec.write("answer", question=str(question)[:300], choice=str(choice), options=options, default=default,
              unattended=unattended, source="harness" if unattended else "user", **data)


def end(rec, outcome: str, **data) -> None:
    """Close a workflow run with its outcome; the shared fields are cleared so later rows are not mislabelled."""
    if outcome not in OUTCOMES:
        raise ValueError(f"unknown outcome {outcome!r}")
    rec.write("run_end", outcome=outcome, **data)
    for k in ("run_id", "workflow"):
        rec.ctx.pop(k, None)


def gen_ai_fields(*, model: str = "", tokens_in: int = 0, tokens_out: int = 0, operation: str = "chat",
                  system: str = "ollama") -> dict:
    """OpenTelemetry GenAI semantic-convention names for one model call (no server needed: they are just keys)."""
    return {"gen_ai.operation.name": operation, "gen_ai.system": system, "gen_ai.request.model": model,
            "gen_ai.usage.input_tokens": int(tokens_in or 0), "gen_ai.usage.output_tokens": int(tokens_out or 0)}


def copy_enabled() -> bool:
    """The one setting that turns the central copy off: CODEMITRA_COPY_LOGS=0."""
    return os.environ.get("CODEMITRA_COPY_LOGS", "1").strip().lower() not in ("0", "false", "no", "off")


# what CodeMitra writes for itself in a project's .codemitra; rules/, skills/, memory.md and plans stay yours to commit
PRIVATE = (".gitignore", "runs/", "output/", "reports/", "logs/", "backup/", "trash/", "mcp-output/", "handoffs.jsonl",
           "fixes.jsonl", "project.json", "edit_trial.jsonl", "git_offer.json", "checkpoints.sqlite*", "debug.md",
           "resume.md", "errors.log", "execution_trace.jsonl", "last_change.json", "session.json", "memory.sqlite*",
           "local.toml")


def ignore_private(root: Path) -> None:
    """Keep the logs and local state of `<project>/.codemitra` out of git (E-313), through a .gitignore of its own.
    One that is there already is never changed. Never raises."""
    vault = Path(root) / ".codemitra"
    try:
        from app.core import harness as H
        if (vault / ".gitignore").exists() or vault.resolve() == H.home().resolve():
            return
        vault.mkdir(parents=True, exist_ok=True)
        (vault / ".gitignore").write_text("# CodeMitra's logs and local state (they can hold private text)\n"
                                          + "\n".join(PRIVATE) + "\n", encoding="utf-8")
    except OSError:
        pass


def _learn_keys() -> set[str]:
    """The signals you marked learn (or that a kept rule used): `codemitra improve --chat --review` keeps them."""
    from app.core import signal_review as SR
    return {k for k, v in SR.load_state().items() if isinstance(v, dict) and v.get("status") in ("learn", "used")}


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _keep(path: Path, learn_marked: set[str], learn_keys: set[str]) -> bool:
    """Does this record hold a failure, or something you marked to learn from?"""
    if path.name in _NEVER or path.name in learn_marked or str(path) in learn_marked:
        return True
    if path.suffix != ".jsonl" or "traces" in path.parts[-2:]:  # a trace (large) goes with its record
        return False
    from app.core.signal_review import key_of
    try:
        lines = _text(path).splitlines()
    except OSError:
        return True  # unreadable: never delete what we cannot check
    for line in lines:
        if '"kind"' not in line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        kind = row.get("kind")
        if kind in _KEEP_KINDS or row.get("learn") is True:
            return True
        if kind in ("run_end", "turn_end", "result") and str(row.get("outcome")) in _FAILED_OUTCOMES:
            return True
        if kind == "end" and str(row.get("status")) != "passed":  # solve, a fix, a task: anything but passed
            return True
        if kind == "feedback" and row.get("verdict") == "bad":
            return True
        if kind == "signal" and learn_keys:
            try:
                if key_of(row.get("t"), str(row.get("signal"))) in learn_keys:
                    return True
            except (TypeError, ValueError):
                continue
    return False


def _runs(runs_dir: Path) -> list[list[Path]]:
    """The files of the folder, one list per run: a folder of its own (`solve`), or a record with its trace; any
    other file (an app's log, a screenshot) alone. Step-runner records (`T1.jsonl`, `plan*/`) are left out: they are
    what `codemitra status` reads a task's state from."""
    groups: dict[str, list[Path]] = {}
    state: set[str] = set()
    for p in sorted(runs_dir.rglob("*")):
        if not p.is_file():
            continue
        parts = p.relative_to(runs_dir).parts
        folder = parts[0] if len(parts) > 1 and parts[0] not in ("traces", "output") else ""
        key = folder or (parts[1] if parts[0] == "traces" else "/".join(parts))
        groups.setdefault(key, []).append(p)
        if folder and (folder.startswith("plan") or (len(parts) == 2 and re.fullmatch(r"[TR]\d+.*\.jsonl", parts[1]))):
            state.add(key)
    return [files for key, files in groups.items() if key not in state]


def prune(runs_dir: Path, *, now: float | None = None, days: int = KEEP_DAYS, max_mb: int = KEEP_MB,
          learn_marked: set[str] | None = None) -> list[Path]:
    """Delete the project's own old runs: older than `days`, then the oldest until under `max_mb`. A run goes or stays
    whole (E-311): one that failed or that you marked to learn from is kept with its trace and its apps' logs, the
    step runner's records always. Returns what was deleted. The central copy is untouched."""
    runs_dir = Path(runs_dir)
    if not runs_dir.is_dir():
        return []
    now = time.time() if now is None else now
    learn_marked, learn_keys = learn_marked or set(), _learn_keys()

    def size(files: list[Path]) -> int:
        return sum(p.stat().st_size for p in files if p.exists())

    found = [(max(p.stat().st_mtime for p in files), files) for files in _runs(runs_dir)]
    found.sort(key=lambda x: x[0])
    total = sum(p.stat().st_size for p in runs_dir.rglob("*") if p.is_file())
    if not found or (now - found[0][0] <= days * 86400 and total <= max_mb * 1024 * 1024):
        return []  # the usual start: nothing is old, nothing is read
    named: set[str] | None = None  # the app logs the kept runs name: read only when an app log is up for deletion

    def kept(files: list[Path]) -> bool:
        return any(_keep(p, learn_marked, learn_keys) for p in files)

    deleted: list[Path] = []
    for t, files in found:  # oldest first
        if now - t <= days * 86400 and total <= max_mb * 1024 * 1024:
            break
        if kept(files):
            continue
        if files[0].name.startswith("app-") and files[0].suffix == ".log":
            if named is None:
                named = {n for _, fs in found if kept(fs) for p in fs if p.suffix == ".jsonl" and p.is_file()
                         and "traces" not in p.parts[-2:] for n in re.findall(r"app-[\w\-]+\.log", _text(p))}
            if files[0].name in named:
                continue
        before = size(files)
        for p in files:
            try:
                p.unlink()
                deleted.append(p)
            except OSError:
                pass
        total -= before - size(files)
    return deleted
