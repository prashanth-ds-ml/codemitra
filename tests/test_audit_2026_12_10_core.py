"""Audit 2026-12-10, core fixes (app/core, app/memory.py, app/agents/reviewer.py): one regression test per fix."""
from app.core import loop as L
from app.core import tools as T


# ── #2: a flow's write must be undoable (/undo skipped entries with no `kind`) ─────────────────────────────────────

def test_flow_write_is_undone_by_undo(tmp_path):
    from app import memory
    from app.agents import filesystem
    from app.core import solve_flow as F

    (tmp_path / "calc.py").write_text("old\n", encoding="utf-8")
    ws = T.Workspace(tmp_path)
    ws.journal = []
    run = F.FlowRun("t", ws, object(), L.Recorder(None), lambda e: None, num_ctx=4096, call_timeout=5)
    run.write("calc.py", "new\n")
    run.write("added.py", "x = 1\n")
    memory.record_last_change_set(str(tmp_path), {"entries": list(ws.journal)})  # what main does after a turn
    filesystem.undo_last_change_set(str(tmp_path))
    assert (tmp_path / "calc.py").read_text(encoding="utf-8") == "old\n"
    assert not (tmp_path / "added.py").exists()
