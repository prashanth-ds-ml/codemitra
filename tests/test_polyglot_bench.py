"""I-39: the Aider Polyglot runner (bench/polyglot.py) copies Aider's protocol and never shows the tests."""
import importlib.util
import sys
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "polyglot", Path(__file__).resolve().parents[1] / "bench" / "polyglot.py")
P = importlib.util.module_from_spec(_spec)
sys.modules["polyglot"] = P
_spec.loader.exec_module(P)

needs_set = pytest.mark.skipif(not P.EXERCISES.is_dir(), reason="references/polyglot-benchmark not cloned")


def test_the_prompts_are_aiders_word_for_word():
    ref = P.REFS / "aider-v0.86.2" / "benchmark" / "prompts.py"
    if not ref.is_file():
        pytest.skip("references/aider-v0.86.2 not cloned")
    ns = {}
    exec(ref.read_text(encoding="utf-8"), ns)
    assert P.INSTRUCTIONS_ADDENDUM == ns["instructions_addendum"] and P.TEST_FAILURES == ns["test_failures"]


@needs_set
def test_34_python_exercises_and_the_instructions_name_the_solution_file():
    assert len(P.exercises()) == 34
    text = P.instructions("bowling")
    assert text.rstrip().endswith("don't suggest installing any packages.") and "supplied files: bowling.py" in text


@needs_set
def test_prepare_keeps_tests_and_the_example_off_the_disk_and_grade_puts_them_back_after(tmp_path):
    ws = tmp_path / "proverb"
    sols = P.prepare("proverb", ws)
    assert [s.name for s in sols] == ["proverb.py"] and not (ws / "proverb_test.py").exists()
    assert not (ws / ".meta").exists() and (ws / ".docs" / "instructions.md").is_file()
    ok, out = P.grade("proverb", ws)
    assert not ok and out and not (ws / "proverb_test.py").exists()
    assert str(ws) not in out


def test_summarize_counts_both_tries():
    rows = [{"exercise": "a", "tests_outcomes": [True], "passed": True, "pass_1": True, "seconds": 60},
            {"exercise": "b", "tests_outcomes": [False, True], "passed": True, "pass_1": False, "seconds": 60},
            {"exercise": "c", "tests_outcomes": [False, False], "passed": False, "pass_1": False, "seconds": 60},
            {"exercise": "d", "error": "wall cap 3600s", "seconds": 3600}]
    s = P.summarize(rows)
    assert (s["exercises"], s["pass_2"], s["pass_1"], s["errors"]) == (4, 2, 1, 1)
    assert s["rate_2"] == 0.5 and s["rate_1"] == 0.25 and s["hours"] == 1.05


def test_the_run_refuses_the_real_home(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(P.Path, "home", classmethod(lambda cls: tmp_path))
    assert P.main(["run", "--arm", "aider", "--home", str(tmp_path / ".codemitra")]) == 2
    assert "never ~/.codemitra" in capsys.readouterr().out


@needs_set
def test_the_codemitra_arm_gets_aiders_instructions_and_reports_false_done(tmp_path, monkeypatch):
    """The CodeMitra arm (D-085): same instructions and tries as Aider; a try it called done but the hidden tests
    fail is a false "done"."""
    from langchain_core.messages import AIMessage
    from tests.test_engine_langgraph import Chat, tc
    name = "two-bucket"
    sol = P.files_of(name)["solution"][0]
    wrong = "def measure(bucket_one, bucket_two, goal, start_bucket):\n    return (1, 'one', 0)\n"
    own = "from two_bucket import measure\n\n\ndef test_it_runs():\n    assert measure(3, 5, 1, 'one')\n"
    right = (P.EXERCISES / name / P.files_of(name)["example"][0]).read_text(encoding="utf-8")
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("write_file", 0, path="tests/test_mine.py", content=own),
                                                       tc("read_file", 1, path=sol)]),
                     AIMessage(content="", tool_calls=[tc("write_file", 2, path=sol, content=wrong),
                                                       tc("run_tests", 3)]),
                     AIMessage(content="", tool_calls=[tc("read_file", 4, path=sol)]),
                     AIMessage(content="", tool_calls=[tc("write_file", 5, path=sol, content=right),
                                                       tc("run_tests", 6)])], seen=[])
    res = P.codemitra_one(name, tmp_path / "ws", "http://unused", 32768, llm=m)
    first = next(str(x.content) for s in m.seen if "messages" in s for x in s["messages"]
                 if type(x).__name__ == "HumanMessage")
    assert P.instructions(name) in first and "tests that will grade this exercise are hidden" in first
    assert res["tests_outcomes"] == [False, True] and res["claimed"] == [True, True]
    assert res["false_done"] == [True, False] and res["engine"] == "langgraph"
    assert not any((tmp_path / "ws" / t).exists() for t in P.files_of(name)["test"]), "hidden tests stay hidden"
    s = P.summarize([{**res, "passed": True, "pass_1": False, "exercise": name}])
    assert s["claims"] == 2 and s["false_done"] == 1


# ── E-199: a child that never ran is not a result; the wall cap ends the child's children ─────────────────────

def _fake_child(monkeypatch, code: str):
    import os
    monkeypatch.setattr(P, "child", lambda *a: ([sys.executable, "-c", code], dict(os.environ)))


def test_a_child_that_ends_without_a_result_stops_the_run_and_writes_no_row(tmp_path, monkeypatch, capsys):
    """2026-12-02: 25 children died at start (0xC0000142, the laptop was failing) and each was written as a failed
    exercise; the run went on recording zeros."""
    _fake_child(monkeypatch, "import sys; sys.exit(3221225794 % 256)")
    (tmp_path / "w").mkdir()
    row = P.run_one("codemitra", "forth", tmp_path / "w", "http://unused", 32768)
    assert row["infra"] and row["error"].startswith("exit ") and not row["passed"]
    monkeypatch.setattr(P, "base_url", lambda home: "http://unused")
    monkeypatch.setattr(P, "remote_ok", lambda url: True)
    monkeypatch.setattr(P, "exercises", lambda: ["forth", "grep"])
    out = tmp_path / "run.jsonl"
    assert P.main(["run", "--arm", "codemitra", "--home", str(tmp_path / "h"), "--work", str(tmp_path / "w"),
                   "--resume", str(out)]) == 4
    assert "not recorded" in capsys.readouterr().out
    assert not out.exists() or not P.read_rows(out)


def test_the_wall_cap_ends_the_childs_own_children(tmp_path, monkeypatch):
    """subprocess.run(timeout=) ended only the child; a pytest or server it started kept running (E-192 for the
    runner itself)."""
    beat = tmp_path / "beat.txt"
    grandchild = (f"import time\nwhile True:\n    open({str(beat)!r}, 'a').write('.')\n    time.sleep(0.2)\n")
    _fake_child(monkeypatch, f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', "
                             f"{grandchild!r}]); time.sleep(120)")
    monkeypatch.setattr(P, "WALL_S", 3)
    (tmp_path / "w").mkdir()
    row = P.run_one("codemitra", "bowling", tmp_path / "w", "http://unused", 32768)
    assert row["error"] == "wall cap 3s" and "infra" not in row
    import time
    time.sleep(1)
    size = beat.stat().st_size
    time.sleep(1.5)
    assert beat.stat().st_size == size, "the grandchild still runs after the wall cap"


# ── D-094 A3 / G2 / G3 ─────────────────────────────────────────────────────────────────────────────────────

def _w(path, rows):
    import json
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def _fake_workspace(ws):
    """try1 with a full trace (3 calls: one at the cap, one stopped by the stream guard), try2 with records only."""
    _w(ws / ".codemitra" / "try1.jsonl", [
        {"kind": "start"}, {"kind": "model", "thinking": "x" * 400},
        {"kind": "loop_abort", "why": "repeats", "tokens": 3000}, {"kind": "end", "status": "failed"}])
    _w(ws / ".codemitra" / "traces" / "try1.jsonl", [
        {"kind": "prompt"},
        {"kind": "call", "reply": {"thinking": "a" * 400, "content": ""}, "gen_tokens": 120},
        {"kind": "call", "reply": {"thinking": "b" * 32000}, "gen_tokens": 8192},
        {"kind": "call", "reply": None, "purpose": "loop_abort"}])
    _w(ws / ".codemitra" / "try2.jsonl", [
        {"kind": "model", "thinking": "c" * 80}, {"kind": "model", "thinking": ""},
        {"kind": "loop_abort", "why": "budget", "tokens": 4000}, {"kind": "end", "status": "stuck"}])


def test_trace_stats_counts_calls_thinking_caps_aborts_and_stuck(tmp_path):
    _fake_workspace(tmp_path)
    s = P.trace_stats(tmp_path, 8192)
    assert s == {"model_calls": 5, "thinking_tokens": 100 + 8000 + 20, "capped_calls": 1, "loop_aborts": 2,
                 "stuck": True}
    assert P.trace_stats(tmp_path / "none") == {"model_calls": 0, "thinking_tokens": 0, "capped_calls": 0,
                                                "loop_aborts": 0, "stuck": False}


def test_summarize_adds_the_g2_and_g3_numbers_for_codemitra_rows_only():
    rows = [{"exercise": "a", "tests_outcomes": [True], "passed": True, "model_calls": 10, "thinking_tokens": 100,
             "capped_calls": 1, "loop_aborts": 0, "stuck": False, "own_tests": {"passed": 5, "failed": 0}},
            {"exercise": "b", "tests_outcomes": [False], "passed": False, "model_calls": 30, "thinking_tokens": 900,
             "capped_calls": 0, "loop_aborts": 3, "stuck": True, "own_tests": {"passed": 1, "failed": 2}},
            {"exercise": "c", "error": "wall cap 3600s", "model_calls": 2, "thinking_tokens": 0, "capped_calls": 0,
             "loop_aborts": 0, "stuck": False, "own_tests": None}]
    s = P.summarize(rows)
    assert (s["model_calls"], s["model_calls_mean"], s["thinking_tokens"], s["capped_calls"]) == (42, 14.0, 1000, 1)
    assert (s["loop_aborts"], s["loop_aborts_mean"], s["stuck"]) == (3, 1.0, 1)
    assert (s["own_tests_checked"], s["own_tests_wrong_on_reference"]) == (2, 1)
    assert "model_calls" not in P.summarize([{"exercise": "a", "tests_outcomes": [True], "passed": True}]), "aider"


_OWN = ("from proverb import proverb\n\n\ndef test_empty():\n    assert proverb(qualifier=None) == []\n\n\n"
        "def test_one():\n    assert proverb('nail', qualifier=None) == ['And all for the want of a nail.']\n\n\n"
        "def test_wrong_guess():\n    assert proverb('nail', qualifier=None) == 'And all for the want of a nail.'\n")


@needs_set
def test_own_tests_run_against_the_reference_solution(tmp_path):
    ws = tmp_path / "codemitra-proverb"
    P.prepare("proverb", ws)
    assert P.own_tests_on_reference("proverb", ws) is None, "no tests/ folder"
    (ws / "tests").mkdir()
    (ws / "tests" / "test_proverb.py").write_text(_OWN, encoding="utf-8")
    own = P.own_tests_on_reference("proverb", ws)
    assert own == {"passed": 2, "failed": 1} and P.own_wrong(own)
    assert (ws / "proverb.py").read_text(encoding="utf-8").strip().endswith("pass"), "the workspace is not touched"
    (ws / "tests" / "test_proverb.py").write_text(_OWN.split("\n\n\ndef test_wrong")[0] + "\n", encoding="utf-8")
    assert P.own_tests_on_reference("proverb", ws) == {"passed": 2, "failed": 0}
    (ws / "tests" / "test_proverb.py").write_text("from proverb import nothing_here\n", encoding="utf-8")
    assert P.own_wrong(P.own_tests_on_reference("proverb", ws)), "a collection error is a wrong test set"


@needs_set
def test_ownref_reports_wrong_test_sets_for_a_work_dir_and_a_results_file(tmp_path, capsys):
    import json
    work = tmp_path / "work"
    for name, text in (("proverb", _OWN), ("beer-song", None)):
        ws = work / f"codemitra-{name}"
        P.prepare(name, ws)
        if text:
            (ws / "tests").mkdir()
            (ws / "tests" / "test_mine.py").write_text(text, encoding="utf-8")
    assert P.main(["ownref", str(work)]) == 0
    out = capsys.readouterr().out
    assert "proverb                  WRONG 2 passed, 1 failed" in out and "beer-song                no own tests" in out
    assert "own test sets wrong on the reference: 1 of 1" in out
    res = tmp_path / "run.jsonl"
    res.write_text(json.dumps({"arm": "codemitra", "exercise": "proverb"}) + "\n", encoding="utf-8")
    assert P.main(["ownref", str(res), "--work", str(work)]) == 0
    assert "wrong on the reference: 1 of 1" in capsys.readouterr().out


def test_sampling_reaches_the_child_and_get_local_llm(tmp_path, monkeypatch):
    cmd, _ = P.child("codemitra", "forth", tmp_path, "http://u", 32768, None, "model")
    assert cmd[-6:] == ["forth", str(tmp_path), "32768", "model", "loop", "hidden"]
    assert P.child("aider", "forth", tmp_path, "http://u", 32768, None, "model")[0][-1] == "32768", "aider unchanged"
    seen = {}

    def fake_one(name, ws, url, num_ctx, llm=None, sampling="coding", engine="loop", tests="hidden"):
        seen["child"] = sampling
        return {"tests_outcomes": [True]}
    real_one = P.codemitra_one
    monkeypatch.setattr(P, "codemitra_one", fake_one)
    monkeypatch.setenv("POLYGLOT_URL", "http://u")
    (tmp_path / "ws").mkdir()
    assert P.main(["_codemitra_one", "forth", str(tmp_path / "ws"), "32768", "fixed"]) == 0 and seen["child"] == "fixed"
    assert P.main(["_codemitra_one", "forth", str(tmp_path / "ws"), "32768"]) == 0 and seen["child"] == "coding"

    import app.llm

    class Stop(Exception):
        pass

    def fake_llm(model, **kw):
        seen["llm"] = kw
        raise Stop
    monkeypatch.setattr(app.llm, "get_local_llm", fake_llm)
    with pytest.raises(Stop):
        real_one("forth", tmp_path / "ws2", "http://u", 32768, sampling="model")
    assert seen["llm"]["sampling"] == "model" and seen["llm"]["num_predict"] == P.MAX_OUTPUT_TOKENS


def test_the_run_rejects_an_unknown_sampling_profile(tmp_path):
    with pytest.raises(SystemExit):
        P.main(["run", "--arm", "codemitra", "--home", str(tmp_path), "--sampling", "greedy"])


def test_a_codemitra_row_carries_sampling_and_the_trace_numbers(tmp_path, monkeypatch):
    work = tmp_path / "w"
    ws = work / "codemitra-forth"
    _fake_workspace(ws)
    out = ws / ".polyglot.json"
    _fake_child(monkeypatch, f"import json; open({str(out)!r}, 'w').write(json.dumps("
                             f"{{'tests_outcomes': [False, False], 'claimed': [True, False]}}))")
    monkeypatch.setattr(P, "own_tests_on_reference", lambda name, ws: {"passed": 3, "failed": 1})
    row = P.run_one("codemitra", "forth", work, "http://unused", 32768, None, "model")
    assert row["sampling"] == "model" and row["model_calls"] == 5 and row["stuck"] and row["loop_aborts"] == 2
    assert row["own_tests"] == {"passed": 3, "failed": 1} and row["passed"] is False
    _fake_child(monkeypatch, "pass")
    row = P.run_one("aider", "forth", work, "http://unused", 32768, None, "model")
    assert "sampling" not in row and "model_calls" not in row


def test_resume_moves_rows_without_a_result_aside_and_runs_them_again(tmp_path):
    import json
    out = tmp_path / "run.jsonl"
    rows = [{"exercise": "a", "tests_outcomes": [True], "passed": True},
            {"exercise": "b", "error": "wall cap 3600s"},
            {"exercise": "c", "error": "exit 3221225794"},
            {"exercise": "d", "error": "exit 1", "infra": True}]
    out.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    assert [r["exercise"] for r in P.drop_infra_rows(out)] == ["c", "d"]
    assert [r["exercise"] for r in P.read_rows(out)] == ["a", "b"], "a wall cap is the model's result; it stays"
    assert [r["exercise"] for r in P.read_rows(tmp_path / "run-dropped.jsonl")] == ["c", "d"]
    assert P.drop_infra_rows(out) == []


def test_the_engine_reaches_the_child_and_defaults_to_the_loop(tmp_path):
    """D-094 step 3: `--engine flow` runs solve_flow in the child; the loop stays the default."""
    cmd, _ = P.child("codemitra", "forth", tmp_path, "http://x", 32768, None, "coding", "flow")
    assert cmd[-3:-1] == ["coding", "flow"]
    cmd, _ = P.child("codemitra", "forth", tmp_path, "http://x", 32768, None)
    assert cmd[-2] == "loop"


# ── D-095: the tests-visible protocol ───────────────────────────────────────────────────────────────────────────

def test_the_tests_mode_reaches_the_child_and_defaults_to_hidden(tmp_path):
    cmd, _ = P.child("codemitra", "forth", tmp_path, "http://x", 32768, None, "coding", "loop", "visible")
    assert cmd[-1] == "visible"
    cmd, _ = P.child("codemitra", "forth", tmp_path, "http://x", 32768, None)
    assert cmd[-1] == "hidden"


@needs_set
def test_prepare_and_grade_keep_the_tests_in_visible_mode(tmp_path):
    ws = tmp_path / "proverb"
    P.prepare("proverb", ws, keep_tests=True)
    assert (ws / "proverb_test.py").is_file() and not (ws / ".meta").exists()
    (ws / "proverb_test.py").write_text("def test_cheat():\n    assert True\n", encoding="utf-8")
    ok, _ = P.grade("proverb", ws, keep=True)
    assert not ok, "grading puts the real test back, so a changed test file never passes"
    assert (ws / "proverb_test.py").is_file()


@needs_set
def test_the_visible_arm_runs_the_real_tests_read_only_and_writes_no_own_tests(tmp_path):
    from langchain_core.messages import AIMessage
    from tests.test_engine_langgraph import Chat, tc
    name = "two-bucket"
    sol = P.files_of(name)["solution"][0]
    test_file = P.files_of(name)["test"][0]
    right = (P.EXERCISES / name / P.files_of(name)["example"][0]).read_text(encoding="utf-8")
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("write_file", 0, path=test_file, content="x = 1\n"),
                                                       tc("read_file", 1, path=sol)]),
                     AIMessage(content="", tool_calls=[tc("write_file", 2, path=sol, content=right),
                                                       tc("run_tests", 3)])], seen=[])
    res = P.codemitra_one(name, tmp_path / "ws", "http://unused", 32768, llm=m, tests="visible")
    first = next(str(x.content) for s in m.seen if "messages" in s for x in s["messages"]
                 if type(x).__name__ == "HumanMessage")
    assert f"The tests are in {test_file}" in first and "hidden" not in first
    assert res["tests"] == "visible" and res["tests_outcomes"] == [True] and res["claimed"] == [True]
    assert (tmp_path / "ws" / test_file).read_text(encoding="utf-8") != "x = 1\n", "the test file is read-only"


def test_the_run_accepts_the_tests_flag(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(P, "cmd_run", lambda a: seen.setdefault("tests", a.tests) and 0)
    P.main(["run", "--arm", "codemitra", "--home", str(tmp_path), "--tests", "visible"])
    assert seen["tests"] == "visible"
    with pytest.raises(SystemExit):
        P.main(["run", "--arm", "codemitra", "--home", str(tmp_path), "--tests", "shown"])
