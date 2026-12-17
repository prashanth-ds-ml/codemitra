"""D-109 G2: the lite tuning loop keeps a change only if it fixes a failed learn item and loses nothing held-out;
the proposer sees CodeMitra's records, never the hidden checks' output."""
import json
from types import SimpleNamespace

from bench import h2lite as L
from bench import specbench as S
from app.core import improve as I


def _items(split, ids):
    return [SimpleNamespace(id=i, split=split) for i in ids]


def _run(monkeypatch, tmp_path, outcomes, changes):
    """outcomes: (arm, item) -> passed; changes: what the proposer returns each round."""
    monkeypatch.setattr(S, "hash_problems", lambda: [])
    monkeypatch.setattr(S, "load_items", lambda only, split: _items(split, ["a", "b"] if split == "learn" else ["h1", "h2"]))
    monkeypatch.setattr(L, "RESULTS", tmp_path / "results")
    seen_homes = []

    def run_one(item, repeat, home, work):
        seen_homes.append(home)
        arm = home.name
        return {"item": item.id, "passed": outcomes.get((arm, item.id), False), "ws": str(tmp_path / "nows"),
                "detail": "HIDDEN CHECK OUTPUT", "seconds": 1}

    monkeypatch.setattr(S, "run_one", run_one)
    monkeypatch.setattr(L, "wait_for_ram", lambda: None)
    monkeypatch.setattr(S, "remote_wait", lambda home: "")
    proposals = iter(changes)
    asked = []
    monkeypatch.setattr(I, "propose", lambda rep, h, llm, tools: (asked.append(rep), next(proposals))[1])
    monkeypatch.setattr("app.llm.get_local_llm", lambda *a, **k: None)
    assert L.main(["run", "--home-base", str(tmp_path / "homes"), "--rounds", "2"]) == 0
    out = (tmp_path / "results").glob("*.jsonl")
    rows = [json.loads(x) for f in out for x in f.read_text(encoding="utf-8").splitlines()]
    return rows[-1]["summary"], seen_homes, asked


RULE = (I.Change("rule", "why", text="Run the tests after every edit."), "")
LIMIT = (I.Change("limit", "why", name="solve_max_steps", value=30), "")


def test_a_change_that_fixes_learn_and_keeps_held_out_is_kept(monkeypatch, tmp_path):
    out = {("base", "a"): True, ("base", "h1"): True, ("r1", "b"): True, ("r1", "h1"): True}
    summary, homes, _ = _run(monkeypatch, tmp_path, out, [RULE])
    assert summary["base"] == {"learn": 1, "held_out": 1}
    assert summary["rounds"][0]["kept"] and summary["rounds"][0]["fixed_learn"] == ["b"]
    assert "Run the tests after every edit." in summary["final_harness"]
    assert "Run the tests" in (tmp_path / "homes" / "r1" / "harness.toml").read_text(encoding="utf-8")
    assert not (tmp_path / "homes" / "base" / "harness.toml").exists()          # the base is the defaults
    assert (tmp_path / "homes" / "base" / "last_model").read_text() == "qwen3.5:latest"
    assert json.loads((tmp_path / "homes" / "base" / "backend.json").read_text())["kaggle_use"] == "never"
    assert json.loads((tmp_path / "homes" / "r1" / "context.json").read_text()) == {"qwen3.5:latest": 131072}


def test_a_held_out_loss_or_no_fix_drops_it(monkeypatch, tmp_path):
    out = {("base", "h1"): True, ("base", "h2"): True, ("r1", "a"): True, ("r1", "h1"): True}
    summary, _, _ = _run(monkeypatch, tmp_path, out, [RULE, LIMIT])
    first, second = summary["rounds"]
    assert not first["kept"] and first["reason"] == "held-out 1 vs 2"
    assert not second["kept"] and second["reason"] == "no failed learn item fixed"
    assert "Run the tests" not in summary["final_harness"]


def test_the_proposer_reads_records_not_the_hidden_output(monkeypatch, tmp_path):
    ws = tmp_path / "nows" / ".codemitra" / "runs" / "1"
    ws.mkdir(parents=True)
    (ws / "T1.jsonl").write_text(json.dumps({"kind": "tool", "name": "run_tests", "ok": False}) + "\n",
                                 encoding="utf-8")
    _, _, asked = _run(monkeypatch, tmp_path, {}, [(None, "no JSON")])
    assert "HIDDEN CHECK OUTPUT" not in repr(vars(asked[0]))


def test_a_build_that_paused_on_low_memory_is_built_again(monkeypatch, tmp_path):
    calls, waits = [], []
    monkeypatch.setattr(L, "wait_for_ram", lambda: waits.append(1))
    monkeypatch.setattr(S, "remote_wait", lambda home: "")
    monkeypatch.setattr(S, "run_one", lambda item, r, home, work: (calls.append(1), {"passed": len(calls) == 2})[1])
    monkeypatch.setattr(L, "paused", lambda row: len(calls) == 1)
    assert L.build_one(SimpleNamespace(id="a"), tmp_path, tmp_path)["passed"] and len(calls) == 2 and len(waits) == 2
    monkeypatch.setattr(L, "paused", lambda row: True)
    calls.clear()
    row = L.build_one(SimpleNamespace(id="a"), tmp_path, tmp_path)
    assert row["paused"] and not row["passed"] and len(calls) == 3
    assert L.passed({"a": row, "b": {"passed": True}}) == 1


def test_waiting_for_memory_stops_when_enough_is_free():
    frees, slept = iter([2.0, 2.5, 4.0, 4.0]), []
    L.wait_for_ram(say=lambda m: None, sleep=slept.append, free=lambda: next(frees))
    assert slept == [30, 30]


def test_on_kaggle_every_arm_uses_the_proposer_homes_remote(monkeypatch, tmp_path):
    """G2 on Kaggle: `kaggle start` writes <home-base>/proposer/remote.json; each arm's home gets the same one,
    so no build falls back to this machine's model."""
    base = tmp_path / "homes"
    (base / "proposer").mkdir(parents=True)
    (base / "proposer" / "remote.json").write_text('{"url": "https://x.example/tok", "name": "kaggle"}',
                                                   encoding="utf-8")
    for tag in ("base", "r1"):
        assert json.loads((L._home(base, tag, "") / "remote.json").read_text())["url"] == "https://x.example/tok"
    assert not (L._home(tmp_path / "other", "base", "") / "remote.json").exists()  # no remote: this machine


def test_a_dead_remote_stops_the_loop_and_a_network_broken_build_is_not_scored(monkeypatch, tmp_path):
    import pytest
    monkeypatch.setattr(L, "wait_for_ram", lambda: None)
    monkeypatch.setattr(S, "remote_wait", lambda home: "the remote does not answer: getaddrinfo failed")
    with pytest.raises(SystemExit, match="remote does not answer"):
        L.build_one(SimpleNamespace(id="a"), tmp_path, tmp_path)
    monkeypatch.setattr(S, "remote_wait", lambda home: "")
    monkeypatch.setattr(S, "build_counted", lambda item, n, home, work: {"passed": False, "infra": "timed out"})
    monkeypatch.setattr(L, "paused", lambda row: False)
    row = L.build_one(SimpleNamespace(id="a"), tmp_path, tmp_path)
    assert row["infra"] and L.passed({"a": row, "b": {"passed": True}}) == 1


def _fake(monkeypatch, tmp_path, outcomes, built, proposals, pause_after=None):
    monkeypatch.setattr(S, "hash_problems", lambda: [])
    monkeypatch.setattr(S, "load_items", lambda only, split: _items(split, ["a", "b"] if split == "learn" else ["h1", "h2"]))
    monkeypatch.setattr(L, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(L, "wait_for_ram", lambda: None)
    monkeypatch.setattr(S, "remote_wait", lambda home: "")

    def run_one(item, repeat, home, work):
        built.append((home.name, item.id))
        if pause_after and len(built) == pause_after:
            (tmp_path / "homes" / "PAUSE").write_text("", encoding="utf-8")
        return {"item": item.id, "passed": outcomes.get((home.name, item.id), False), "ws": str(tmp_path / "nows"),
                "seconds": 1}

    monkeypatch.setattr(S, "run_one", run_one)
    it = iter(proposals)
    monkeypatch.setattr(I, "propose", lambda rep, h, llm, tools: next(it))
    monkeypatch.setattr("app.llm.get_local_llm", lambda *a, **k: None)


def test_pause_then_resume_keeps_finished_builds_and_the_recorded_proposal(monkeypatch, tmp_path):
    """Pause: a PAUSE file stops the run before its next build. Resume: builds already in the file are not built
    again, and a round's recorded proposal is reused (the model is not asked again)."""
    out = {("base", "a"): True, ("base", "h1"): True, ("r1", "b"): True, ("r1", "h1"): True}
    built = []
    _fake(monkeypatch, tmp_path, out, built, [RULE], pause_after=5)  # base: 4 builds, then r1 b is build 5
    homes = str(tmp_path / "homes")
    assert L.main(["run", "--home-base", homes, "--rounds", "1"]) == 4
    assert built == [("base", "a"), ("base", "b"), ("base", "h1"), ("base", "h2"), ("r1", "b")]
    path = next((tmp_path / "results").glob("*.jsonl"))
    assert sum("proposal" in json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()) == 1

    built2 = []
    _fake(monkeypatch, tmp_path, out, built2, [])  # an empty proposer: asking it again would fail
    assert L.main(["run", "--home-base", homes, "--rounds", "1", "--resume", str(path)]) == 0
    assert built2 == [("r1", "h1"), ("r1", "h2")]          # only what the paused run had not built
    assert not (tmp_path / "homes" / "PAUSE").exists()
    summary = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])["summary"]
    assert summary["base"] == {"learn": 1, "held_out": 1} and summary["rounds"][0]["kept"]
    assert "Run the tests after every edit." in summary["final_harness"]


def test_a_resume_builds_again_what_the_network_or_low_memory_stopped():
    assert L.finished({"passed": False}) and L.finished({"passed": True})
    assert not L.finished({"passed": False, "infra": "timed out"}) and not L.finished({"passed": False, "paused": True})
    assert not L.finished({"error": "setup: boom"})


def test_e281_a_committed_row_with_home_placeholder_still_finds_its_records(monkeypatch, tmp_path):
    """Committed results write the home folder as <home>; a G2 resume must still find the build's records."""
    runs = tmp_path / "codemitra-bench" / "g2k" / "work" / "base" / "trip-r0" / ".codemitra" / "runs" / "s1"
    runs.mkdir(parents=True)
    (runs / "rec.jsonl").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(L.Path, "home", classmethod(lambda cls: tmp_path))
    row = {"ws": "<home>\\codemitra-bench\\g2k\\work\\base\\trip-r0".replace("\\", "/")}
    assert L.record_files({"trip": row}) == [runs / "rec.jsonl"]
