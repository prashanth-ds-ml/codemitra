"""The work after you leave (D-113): `exit` closes at once, and a small process without a window does what the exit used
to make you wait for: how the answers went (one model call), the conversation's threads (one model call), the dashboard.

It writes to the same record and threads as before. When it cannot run (Ollama stopped, the machine turned off), nothing
is lost: the threads are caught up at the next start (D-071), and unlabelled answers just stay unlabelled.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

MAX_S = 600  # a marker older than this is from a process that died


def _marker() -> Path:
    from app.config import _codemitra_home
    return _codemitra_home() / "after_exit.json"


def busy(record: Path) -> bool:
    """The background work of an exit is still on this record (a start right after an exit leaves it alone)."""
    try:
        d = json.loads(_marker().read_text(encoding="utf-8"))
        import psutil
        return d["record"] == str(record) and time.time() - d["t"] < MAX_S and psutil.pid_exists(int(d["pid"]))
    except Exception:  # noqa: BLE001 - no marker, or one that cannot be read: nothing is running
        return False


def start(job: dict) -> bool:
    """Start the work in the background; False when that failed (the caller does it itself then)."""
    flags = (0x08000000 | 0x00000200) if os.name == "nt" else 0  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    try:
        proc = subprocess.Popen([sys.executable, "-m", "app.core.after_exit"],
                                cwd=str(Path(__file__).resolve().parents[2]), stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags,
                                env={**os.environ, "PYTHONIOENCODING": "utf-8"}, start_new_session=os.name != "nt")
        proc.stdin.write(json.dumps(job).encode("utf-8"))  # not on the command line, where other programs can read it
        proc.stdin.close()
        try:
            _marker().parent.mkdir(parents=True, exist_ok=True)
            _marker().write_text(json.dumps({"record": job["record"], "t": time.time(), "pid": proc.pid}),
                                 encoding="utf-8")
        except OSError:
            pass
        return True
    except OSError:
        return False


def label(llm, record: Path, ctx: dict) -> int:
    """How the answers went, from your next messages: the rows `ChatSession.label_turns` writes."""
    from app.core import signals
    from app.core.loop import Recorder
    rec = Recorder(record, traces=False)
    rec.ctx = dict(ctx)
    try:
        labels, asked = signals.model_labels(llm, record)
    except ValueError as exc:
        rec.write("model_labels_failed", error=str(exc)[:300])
        return 0
    for lb in labels:
        rec.write("signal", of_turn=lb["turn"], signal=lb["signal"], why=lb["why"], auto=True, source="model",
                  author="mitra")
    if asked:
        rec.write("model_labels", turns=asked, labelled=len(labels))
    return len(labels)


def run(job: dict, llm=None) -> dict:
    """Each part on its own: one that fails never stops the next."""
    record, done = Path(job["record"]), {}

    def _llm():
        nonlocal llm
        if llm is None:
            from app.llm import get_local_llm
            llm = get_local_llm(job["model"], job.get("temperature", 0.2), base_url=job.get("base_url"),
                                num_ctx=job.get("num_ctx"), num_gpu=job.get("num_gpu"), reasoning=job.get("reasoning"))
        return llm

    def _labels():
        from app.core import signals
        return label(_llm(), record, job.get("ctx") or {}) if signals.unlabelled_pairs(record) else 0

    def _threads():
        from app.core import threads
        return threads.summarize(_llm(), record, job.get("project", "")) if threads.pending_turns(record) else []

    def _dashboard():
        from app.core import dashboard
        return str(dashboard.build()[0])

    def _review():
        from app.core import signal_review, store
        from app.ui import prefs
        waiting = len(signal_review.unreviewed(sorted(set(store.stored_files()) | {record})))
        prefs.save(review_waiting=waiting)  # the next start says so when there are more than last time
        return waiting

    parts = [("labels", _labels)] + ([("threads", _threads)] if job.get("threads") else []) + [("dashboard", _dashboard),
                                                                                      ("review", _review)]
    for name, part in parts:
        try:
            done[name] = part()
        except Exception as exc:  # noqa: BLE001 - nobody is watching: the next start catches up
            done[name] = f"failed: {type(exc).__name__}"
    return done


if __name__ == "__main__":
    run(json.loads(sys.stdin.buffer.read().decode("utf-8")))
