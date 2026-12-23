"""E-325, E-326, E-327 (live 2026-12-23): "go through all the recent turns and continue" became a new plan in another
project folder; that plan's checks passed before any work and it was called failed; "all tests passing" was said twice
without a run while 12 failed."""
from langchain_core.messages import AIMessage, HumanMessage

from app.core import chat as C
from app.core import planner
from app.core import router
from tests.test_chat_core import Model, fake_hooks, msgs


def test_refers_back():
    for text in ("once check or go through all the recent turns and continue", "continue", "ok keep going", "try again"):
        assert C.refers_back(text), text
    for text in ("add a dark theme", "continue in calculator/engine.py with the parser", "", "make a tests page"):
        assert not C.refers_back(text), text


def test_continue_stays_with_the_chat_that_did_the_work(tmp_path, monkeypatch):
    arms = iter(["direct", "change", "change"])
    monkeypatch.setattr(router, "edit_arm", lambda *a, **k: next(arms))
    hooks = fake_hooks()[0]
    hooks.planner = True
    s = C.ChatSession(workspace=tmp_path, llm=Model(), hooks=hooks)
    s._trial_arm = ""
    assert s._edit_route("make_change", "fix all the issues") == "make_change"
    s._trial_arm = ""
    assert s._edit_route("make_change", "go through the recent turns and continue") == "make_change"
    assert s._edit_route("make_change", "add a settings page") == "propose_plan"  # its own request: the trial decides
    s._trial_arm = ""
    assert s._edit_route("make_change", "continue") == "propose_plan"             # the planner did the last one


def test_the_planner_is_told_what_continue_means_and_where():
    task = planner.with_discussion("continue", [HumanMessage(content="fix the calculator's parser"),
                                                AIMessage(content="It hangs on [")], folder="calculator")
    assert task.startswith("continue") and "fix the calculator's parser" in task and "`calculator/`" in task


def _claims(tmp_path, body, answer="The engine is complete and all tests pass."):
    (tmp_path / "test_a.py").write_text(f"def test_a():\n    assert {body}\n", encoding="utf-8")
    s = C.ChatSession(workspace=tmp_path, llm=Model(AIMessage(content=answer)), hooks=fake_hooks()[0])
    s.check_claims = True
    return s, s.turn(msgs("what is the status of the engine?"))


def test_a_tests_pass_answer_is_checked_by_running_them(tmp_path):
    s, res = _claims(tmp_path, "False")
    assert res.tests_run == 1 and res.last_test_ok is False and res.unverified
    assert s.ws.test_timeout_s == 0  # the short limit is for this check only


def test_a_true_claim_is_confirmed_and_other_answers_run_nothing(tmp_path):
    _, res = _claims(tmp_path, "True")
    assert res.last_test_ok is True and not res.unverified
    _, res = _claims(tmp_path, "False", answer="The engine adds and divides.")
    assert res.tests_run == 0
