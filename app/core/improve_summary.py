"""The summary of top problems (D-111 W8, WORKFLOWS.md "Shared part 4", step 2): counted by code from the run logs.

Reads the project's `.codemitra/runs/*.jsonl` and the central copy (`~/.codemitra/data/runs`, `store.stored_files`),
rows deduplicated (the central copy mirrors the project's). Counts runs by workflow and outcome (`run_start` /
`run_end`, W1) and the problems: failed and stopped runs, `no_progress_stop`, `fix_refused`, `tried` (a fix that did
not work), failed test runs, questions you answered no / cancel, "looks right?" answered no. Output: a short ranked
list (problem, count, example run ids). No model.

Offered when 20 new runs or 7 days have passed since the last summary (`~/.codemitra/improve_state.json`).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from app.core import harness as H

STATE = "improve_state.json"
DUE_RUNS = 20
DUE_DAYS = 7
TOP = 8
EXAMPLES = 3
_NO = ("n", "no", "cancel", "cancelled", "canceled", "drop", "q", "quit", "stop")


@dataclass
class Problem:
    key: str
    text: str
    count: int = 0
    runs: list[str] = field(default_factory=list)

    def add(self, run: str) -> None:
        self.count += 1
        if run and run not in self.runs:
            self.runs.append(run)


@dataclass
class Summary:
    runs: dict[str, dict[str, int]]          # workflow -> {outcome: n}  (outcome "open" = started, no run_end)
    problems: list[Problem]                  # ranked, most first
    rows: int = 0

    def lines(self) -> list[str]:
        out = []
        if self.runs:
            parts = []
            for wf, outs in sorted(self.runs.items()):
                parts.append(f"{wf}: " + ", ".join(f"{n} {o}" for o, n in sorted(outs.items(), key=lambda x: -x[1])))
            out.append("runs  " + " · ".join(parts))
        if not self.problems:
            out.append("no problems counted in the run logs")
        for i, p in enumerate(self.problems, 1):
            ex = ", ".join(p.runs[:EXAMPLES])
            out.append(f"{i}. {p.text}: {p.count}" + (f"  (e.g. {ex})" if ex else ""))
        return out


def project_files(root: Path | None = None) -> list[Path]:
    d = Path(root or Path.cwd()) / ".codemitra" / "runs"
    return sorted(d.glob("*.jsonl")) if d.is_dir() else []


def default_files(root: Path | None = None) -> list[Path]:
    """The project's own logs plus the central copy (never `import_all`: the summary only reads)."""
    from app.core import store
    seen, out = set(), []
    for p in project_files(root) + store.stored_files():
        k = str(Path(p).resolve())
        if k not in seen:
            seen.add(k)
            out.append(Path(p))
    return out


def _rows(files: list[Path], since: float = 0.0):
    seen = set()
    for f in files:
        try:
            if since and f.stat().st_mtime < since:
                continue
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict) or (since and float(r.get("t") or 0) < since):
                continue
            key = (r.get("t"), r.get("kind"), r.get("run_id"), r.get("session_id"))
            if key in seen:
                continue
            seen.add(key)
            r.setdefault("_file", f.stem)
            yield r


def summarize(files: list[Path] | None = None, *, since: float = 0.0, top: int = TOP) -> Summary:
    files = default_files() if files is None else files
    runs: dict[str, dict[str, int]] = {}
    started: dict[str, str] = {}
    ended: set[str] = set()
    probs: dict[str, Problem] = {}
    n = 0

    def hit(key: str, text: str, run: str) -> None:
        probs.setdefault(key, Problem(key, text)).add(run)

    for r in _rows(files, since):
        n += 1
        kind, wf = r.get("kind"), str(r.get("workflow") or "")
        run = str(r.get("run_id") or r.get("session_id") or r.get("_file") or "")
        if kind == "run_start" and r.get("run_id"):
            started[run] = wf or "?"
        elif kind == "run_end":
            out = str(r.get("outcome") or "?")
            if run in ended:
                continue
            ended.add(run)
            runs.setdefault(wf or "?", {}).setdefault(out, 0)
            runs[wf or "?"][out] += 1
            if out in ("failed", "stopped"):
                hit(f"run_{out}:{wf}", f"{wf or '?'} runs that ended {out}", run)
        elif kind == "handoff" and str(r.get("status")) in ("failed", "stopped") and not r.get("run_id"):
            # a report outside a run (a run's own failure is counted from its run_end)
            hit(f"report_{r.get('status')}:{wf}", f"{wf or '?'} reports: {r.get('status')}", run)
        elif kind == "no_progress_stop":
            hit("no_progress_stop", "fixes stopped: 2 tries in a row did not help", run)
        elif kind == "fix_refused":
            hit("fix_refused", "fix attempts refused (no change, repeat, broken file, test edit)", run)
        elif kind == "tried":
            hit("tried", "fix tries that did not work", run)
        elif kind == "tests" and r.get("passed") is False:
            hit("tests_failed", "test runs that failed", run)
        elif kind == "answer" and not r.get("unattended") and str(r.get("choice", "")).strip().lower() in _NO:
            hit("answer_no", "questions you answered no / cancel", run)
        elif kind == "looks_right" and str(r.get("answer", "")).lower() == "no":
            hit("looks_wrong", "apps you said do not look right", run)
    for run, wf in started.items():
        if run not in ended:
            runs.setdefault(wf, {}).setdefault("open", 0)
            runs[wf]["open"] += 1
    ranked = sorted(probs.values(), key=lambda p: (-p.count, p.key))[:top]
    return Summary(runs=runs, problems=ranked, rows=n)


# ── when to offer it ────────────────────────────────────────────────────────────────────────────────────────

def state_path() -> Path:
    return H.home() / STATE


def load_state() -> dict:
    try:
        return json.loads(state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(**data) -> None:
    st = {**load_state(), **data}
    p = state_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(st), encoding="utf-8")


def mark_shown(now: float | None = None) -> None:
    save_state(last_summary_t=time.time() if now is None else now)


def new_runs(files: list[Path], since: float, stop: int = 0) -> int:
    """Runs started after `since` (files not touched since then are skipped, so the chat start stays quick); counting
    stops at `stop` when given."""
    ids = set()
    for f in sorted(files, key=lambda x: -x.stat().st_mtime if x.exists() else 0):
        if stop and len(ids) >= stop:
            break
        try:
            if f.stat().st_mtime < since:
                continue
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                if '"run_start"' not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("kind") == "run_start" and float(r.get("t") or 0) >= since:
                    ids.add(r.get("run_id"))
        except OSError:
            continue
    return len(ids)


def due(files: list[Path] | None = None, now: float | None = None) -> str:
    """Why a summary is due now ("" when it is not): 20 new runs, or 7 days since the last one (with new runs)."""
    now = time.time() if now is None else now
    last = float(load_state().get("last_summary_t") or 0)
    # never read further back than 30 days: the central copy is never pruned and this runs at every chat start
    n = new_runs(default_files() if files is None else files, max(last, now - 30 * 86400), stop=DUE_RUNS)
    if not n:
        return ""
    if n >= DUE_RUNS:
        return f"{n} new runs since the last summary"
    if now - last >= DUE_DAYS * 86400:
        return "first summary" if not last else f"{int((now - last) // 86400)} days since the last summary"
    return ""
