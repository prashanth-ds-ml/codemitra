"""E-275 (G1, 2026-12-16): a network blip of a few minutes ended a 10-hour Kaggle benchmark run, and two builds it
hit were scored as CodeMitra's fails. The bench waits for the remote, builds a network-failed build again, and never
scores one."""
import json
from types import SimpleNamespace

from bench import specbench as S

DISCONNECT = "  · model call failed: Server disconnected without sending a response.\n"


def test_a_build_whose_model_calls_failed_on_the_network_is_built_again(tmp_path):
    item = SimpleNamespace(id="price")
    log = tmp_path / "price-r1.log"
    calls = []

    def run(item, n, home, work):
        calls.append(1)
        log.write_text(DISCONNECT if len(calls) == 1 else "all good\n", encoding="utf-8")
        return {"item": "price", "repeat": 1, "passed": len(calls) == 2}

    row = S.build_counted(item, 1, tmp_path, tmp_path, run=run, wait=lambda home: "")
    assert row["passed"] and len(calls) == 2 and "infra" not in row


def test_still_failing_on_the_network_it_is_marked_not_scored(tmp_path):
    (tmp_path / "price-r1.log").write_text(DISCONNECT, encoding="utf-8")
    row = S.build_counted(SimpleNamespace(id="price"), 1, tmp_path, tmp_path,
                          run=lambda *a: {"item": "price", "repeat": 1, "passed": False}, wait=lambda home: "")
    assert row["infra"].startswith("model call failed: Server disconnected")
    rows = [row, {"item": "ok", "repeat": 1, "passed": True, "split": "learn", "kind": "skill"}]
    assert S.summarize(rows)["score"] == 1.0                      # only the real result counts


def test_an_agent_failure_is_not_a_network_failure(tmp_path):
    (tmp_path / "x-r1.log").write_text("FAILED tests/test_x.py - assert 1 == 2\n", encoding="utf-8")
    calls = []
    row = S.build_counted(SimpleNamespace(id="x"), 1, tmp_path, tmp_path,
                          run=lambda *a: (calls.append(1), {"passed": False})[1], wait=lambda home: "")
    assert len(calls) == 1 and "infra" not in row


def test_the_bench_waits_for_the_remote_to_come_back():
    answers, slept = iter(["URLError: unreachable", "URLError: getaddrinfo failed", ""]), []
    assert S.remote_wait(None, sleep=slept.append, check=lambda home: next(answers)) == ""
    assert slept == [S.REMOTE_POLL_S, S.REMOTE_POLL_S]
    gone = S.remote_wait(None, sleep=lambda s: None, check=lambda home: "URLError: gone")
    assert gone == "URLError: gone"                               # after REMOTE_WAIT_S it stops, as before


def test_resume_marks_old_network_failed_rows_and_keeps_the_newest_row(tmp_path):
    out = tmp_path / "run.jsonl"
    rows = [{"item": "price", "repeat": 1, "passed": False}, {"item": "greet", "repeat": 1, "passed": True}]
    out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (tmp_path / "price-r1.log").write_text(DISCONNECT, encoding="utf-8")
    assert S.mark_infra(out, tmp_path) == ["price r1"]
    first = S.read_rows(out)[0]
    assert first["infra"] and S.mark_infra(out, tmp_path) == []   # once
    rebuilt = S.read_rows(out) + [{"item": "price", "repeat": 1, "passed": True, "split": "learn", "kind": "skill"}]
    for r in rebuilt:
        r.setdefault("split", "learn"), r.setdefault("kind", "skill")
    assert S.summarize(rebuilt)["score"] == 1.0
