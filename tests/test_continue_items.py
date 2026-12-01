"""E-187 (live chat 2026-12-01): "complete all the remaining 1 by 1 by yourself"; every turn did one practice problem,
answered "Now moving to Problem 7 (Fibonacci Nth Term)..." and ended, so the user had to say "go on" for each one."""
import json

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app.core import chat as C
from tests.test_chat_core import Model, fake_hooks, tc


def _session(tmp_path, m):
    (tmp_path / "coding_test").mkdir()
    return C.ChatSession(workspace=tmp_path, llm=m, hooks=fake_hooks()[0])


def _rows(s):
    return [json.loads(x) for x in s.rec.path.read_text(encoding="utf-8").splitlines() if x.strip()]


def _msgs(text):
    return [SystemMessage(content=C.PHASED_PROMPT), HumanMessage(content=text)]


ASK = "plan and complete all the remaining 1 by 1 by yourself, i dont want to keep saying next or yes"


def test_moving_on_to_the_next_item_goes_on_in_the_same_turn(tmp_path):
    m = Model(AIMessage(content="", tool_calls=[tc("make_change", 1, what="problems 6 to 7")]),
              AIMessage(content="", tool_calls=[tc("write_file", 2, path="coding_test/problem_06.py",
                                                   content="def factorial(n):\n    return 1\n")]),
              AIMessage(content="**Problem 6 Complete**. All tests passed.\n\nNow moving to Problem 7 (Fibonacci)..."),
              AIMessage(content="", tool_calls=[tc("write_file", 3, path="coding_test/problem_07.py",
                                                   content="def fib(n):\n    return n\n")]),
              AIMessage(content="Problem 7 done too. All remaining problems are complete."))
    s = _session(tmp_path, m)
    res = s.phased(_msgs(ASK))
    assert (tmp_path / "coding_test" / "problem_07.py").exists()                  # without the fix: only 6
    assert res.text.startswith("Problem 7 done") and m.calls == 5
    cont = [r for r in _rows(s) if r["kind"] == "continue"]
    assert len(cont) == 1 and cont[0]["said"].startswith("Now moving to Problem 7")
    assert len([r for r in _rows(s) if r["kind"] == "turn_start"]) == 1          # one turn, no "go on" needed


def test_an_offer_or_an_answer_with_no_change_is_not_continued(tmp_path):
    m = Model(AIMessage(content="", tool_calls=[tc("make_change", 1, what="problem 6")]),
              AIMessage(content="", tool_calls=[tc("write_file", 2, path="coding_test/problem_06.py",
                                                   content="def factorial(n):\n    return 1\n")]),
              AIMessage(content="Problem 6 is done. Shall I move on to problem 7?"))
    s = _session(tmp_path, m)
    s.phased(_msgs("solve problem 6"))
    assert m.calls == 3 and not [r for r in _rows(s) if r["kind"] == "continue"]


def test_a_round_that_changes_nothing_ends_the_turn(tmp_path):
    m = Model(AIMessage(content="", tool_calls=[tc("make_change", 1, what="problems")]),
              AIMessage(content="", tool_calls=[tc("write_file", 2, path="coding_test/problem_06.py",
                                                   content="def factorial(n):\n    return 1\n")]),
              AIMessage(content="Problem 6 done. Continuing to Problem 7..."),
              AIMessage(content="Continuing to Problem 7..."))                  # talks again, writes nothing
    s = _session(tmp_path, m)
    s.phased(_msgs(ASK))
    assert m.calls == 4 and len([r for r in _rows(s) if r["kind"] == "continue"]) == 1


def test_which_endings_move_on_to_the_next_item():
    for said in ("Now moving to Problem 7 (Fibonacci Nth Term)...", "Continuing to Problem 9 (Two Sum)...",
                 "Moving on to the next problem.", "Next: Problem 10, Longest Substring."):
        assert C.announced_next("Problem 6 complete. All tests passed.\n\n" + said) == said
    for text in ("What would you like to do next?", "Next steps for you: review the code.",
                 "I'm going to keep it simple. It works.", "Problem 6 done. Shall I continue to problem 7?",
                 "I moved the helper to utils.py."):
        assert C.announced_next(text) == "", text
