"""D-111 W1: the run log shared by every workflow."""
import json
import os
import time

import pytest

from app.core import loop as L
from app.core import runlog, store


def _rows(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def test_begin_answer_end_share_one_schema(tmp_path):
    rec = L.Recorder(tmp_path / "runs" / "fix.jsonl", traces=False)
    rid = runlog.begin(rec, "fix", backend="laptop", task="KeyError")
    runlog.answer(rec, "Fix this?", "enter", options="enter/n", default="enter")
    runlog.answer(rec, "Install pandas?", "n", unattended=True)
    runlog.end(rec, "done", tests="15/15")
    rows = _rows(tmp_path / "runs" / "fix.jsonl")
    assert [r["kind"] for r in rows] == ["run_start", "answer", "answer", "run_end"]
    assert all(r["run_id"] == rid and r["workflow"] == "fix" and r["backend"] == "laptop" for r in rows)
    assert rows[1]["source"] == "user" and rows[1]["choice"] == "enter"
    assert rows[2]["source"] == "harness" and rows[2]["unattended"] is True
    assert rows[3]["outcome"] == "done"
    assert "run_id" not in rec.ctx and "workflow" not in rec.ctx


def test_unknown_workflow_and_outcome_are_refused(tmp_path):
    rec = L.Recorder(tmp_path / "r.jsonl", traces=False)
    with pytest.raises(ValueError):
        runlog.begin(rec, "deploy")
    with pytest.raises(ValueError):
        runlog.end(rec, "great")


def test_trace_rows_carry_open_telemetry_names(tmp_path):
    rec = L.Recorder(tmp_path / "runs" / "chat.jsonl", traces=True)
    from langchain_core.messages import AIMessage, HumanMessage
    rec.trace([HumanMessage(content="hi")], AIMessage(content="hello"), model="qwen:9b")
    call = [r for r in _rows(rec.trace_path) if r["kind"] == "call"][0]
    assert call["gen_ai.request.model"] == "qwen:9b"
    assert call["gen_ai.operation.name"] == "chat"
    assert "gen_ai.usage.input_tokens" in call


def test_error_names_survive_in_records(tmp_path):
    """E-283 through the recorder: the traceback's value is kept, a real key is not."""
    rec = L.Recorder(tmp_path / "r.jsonl", traces=False)
    fake = "not" + "-a-real-" + "value-12345"  # built at run time so secret scanners see no key in the source
    rec.write("tool", output="KeyError: 'quantity'\n" + "API_" + "KEY=" + fake)
    row = _rows(tmp_path / "r.jsonl")[0]
    assert "KeyError: 'quantity'" in row["output"] and fake not in row["output"]


def test_central_copy_can_be_turned_off(tmp_path, monkeypatch):
    rec_path = tmp_path / "proj" / ".codemitra" / "runs" / "a.jsonl"
    monkeypatch.setenv("CODEMITRA_COPY_LOGS", "0")
    L.Recorder(rec_path, traces=False).write("tool", name="x")
    mirror = store.mirror_path(rec_path)
    assert mirror is None or not mirror.exists()
    monkeypatch.setenv("CODEMITRA_COPY_LOGS", "1")
    L.Recorder(rec_path, traces=False).write("tool", name="y")
    assert store.mirror_path(rec_path).exists()


def _old(path, text, days):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    t = time.time() - days * 86400
    os.utime(path, (t, t))
    return path


def test_prune_keeps_failed_learn_marked_and_state(tmp_path):
    runs = tmp_path / "runs"
    ok_old = _old(runs / "ok.jsonl", json.dumps({"kind": "run_end", "outcome": "done"}) + "\n", 40)
    failed_old = _old(runs / "bad.jsonl", json.dumps({"kind": "run_end", "outcome": "failed"}) + "\n", 40)
    learn_old = _old(runs / "learn.jsonl", json.dumps({"kind": "tool"}) + "\n", 40)
    criteria = _old(runs / "criteria.jsonl", json.dumps({"kind": "criteria"}) + "\n", 90)
    recent = _old(runs / "new.jsonl", json.dumps({"kind": "tool"}) + "\n", 1)
    gone = runlog.prune(runs, learn_marked={"learn.jsonl"})
    assert gone == [ok_old]
    assert failed_old.exists() and learn_old.exists() and criteria.exists() and recent.exists()


def test_prune_by_size_drops_oldest_first(tmp_path):
    runs = tmp_path / "runs"
    a = _old(runs / "a.log", "x" * 600_000, 5)
    b = _old(runs / "b.log", "x" * 600_000, 3)
    c = _old(runs / "c.log", "x" * 600_000, 1)
    gone = runlog.prune(runs, max_mb=1)
    assert gone == [a, b] and c.exists()
