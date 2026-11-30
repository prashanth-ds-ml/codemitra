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


def test_the_codemitra_arm_gets_aiders_instructions_and_reports_false_done(tmp_path, monkeypatch):
    """The CodeMitra arm (D-085): same instructions and tries as Aider; a try it called done but the hidden tests
    fail is a false "done"."""
    from langchain_core.messages import AIMessage
    from tests.test_engine_langgraph import Chat, tc
    monkeypatch.setenv("CODEMITRA_ENGINE", "langgraph")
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
