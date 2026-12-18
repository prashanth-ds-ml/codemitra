"""The run log (D-111 W1, WORKFLOWS.md "Shared part 2"): one schema for every workflow.

Every workflow writes through `loop.Recorder` (one JSON line per event, `source`, schema version, secrets scrubbed,
mirrored to `~/.codemitra/data/runs`). This module adds what the workflows share:

- `begin(rec, workflow, ...)`: every later row carries `run_id`, `workflow` and `backend` (laptop / kaggle / ...).
- `answer(rec, question, choice, ...)`: every question CodeMitra asks you and your answer, as a `user` row.
- `end(rec, outcome, ...)`: the run's result (`done` / `failed` / `stopped` / `not_checked`).
- OpenTelemetry GenAI names (`gen_ai.*`) on model-call rows, so standard tools can read the traces.
- `prune(runs_dir)`: the project's own logs are kept 30 days or up to 500 MB; runs that failed or that you marked to
  learn from are always kept. The central copy is never pruned (D-041).
"""
from __future__ import annotations

import json
import os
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


def _keep(path: Path, learn_marked: set[str]) -> bool:
    if path.name in _NEVER:
        return True
    if path.name in learn_marked or str(path) in learn_marked:
        return True
    try:
        with path.open(encoding="utf-8") as f:
            for line in f:
                if '"kind"' not in line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                kind = row.get("kind")
                if kind in _KEEP_KINDS or row.get("learn") is True:
                    return True
                if kind in ("run_end", "turn_end", "result") and str(row.get("outcome")) in _FAILED_OUTCOMES:
                    return True
                if kind == "feedback" and row.get("verdict") == "bad":
                    return True
    except OSError:
        return True  # unreadable: never delete what we cannot check
    return False


def prune(runs_dir: Path, *, now: float | None = None, days: int = KEEP_DAYS, max_mb: int = KEEP_MB,
          learn_marked: set[str] | None = None) -> list[Path]:
    """Delete the project's own old logs: older than `days`, then the oldest until under `max_mb`. Failed and
    learn-marked runs are kept. Returns what was deleted. The central copy is untouched."""
    runs_dir = Path(runs_dir)
    if not runs_dir.is_dir():
        return []
    now = time.time() if now is None else now
    learn_marked = learn_marked or set()
    files = sorted((p for p in runs_dir.rglob("*") if p.is_file()), key=lambda p: p.stat().st_mtime)
    deleted: list[Path] = []

    def drop(p: Path) -> None:
        try:
            p.unlink()
            deleted.append(p)
        except OSError:
            pass

    for p in files:
        if now - p.stat().st_mtime > days * 86400 and not _keep(p, learn_marked):
            drop(p)
    left = [p for p in files if p not in deleted and p.exists()]
    total = sum(p.stat().st_size for p in left)
    for p in left:  # oldest first
        if total <= max_mb * 1024 * 1024:
            break
        if _keep(p, learn_marked):
            continue
        size = p.stat().st_size
        drop(p)
        total -= size
    return deleted
