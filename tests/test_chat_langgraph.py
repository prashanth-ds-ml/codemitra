"""D-086 phase 2: the chat turn on a LangGraph graph + middleware (app/core/chat_lc.py). The whole chat test suite
also runs on this engine (CODEMITRA_ENGINE=langgraph); these tests cover what only this engine can get wrong."""
import json
import threading
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, ToolMessage

from app.core import chat as C
from tests.test_chat_core import Model, call, fake_hooks, msgs, project, tc


@pytest.fixture(autouse=True)
def engine(monkeypatch):
    monkeypatch.setenv("CODEMITRA_ENGINE", "langgraph")


def _rows(s):
    return [json.loads(x) for x in s.rec.path.read_text(encoding="utf-8").splitlines()]


def test_the_history_is_changed_in_place_and_keeps_its_objects(tmp_path):
    project(tmp_path)
    hooks, _ = fake_hooks()
    s = C.ChatSession(workspace=tmp_path, llm=Model(call(tc("read_file", 1, path="tests/test_calc.py")),
                                                    AIMessage(content="It tests add.")), hooks=hooks)
    history = msgs("what does the test check?")
    system, user = history[0], history[1]
    res = s.turn(history)
    assert res.text == "It tests add." and res.steps == 2
    assert history[0] is system and history[1] is user  # callers remove their notes by identity
    assert [type(m).__name__ for m in history] == ["SystemMessage", "HumanMessage", "AIMessage", "ToolMessage",
                                                    "AIMessage"]
    start = next(r for r in _rows(s) if r["kind"] == "turn_start")
    assert start["engine"] == "langgraph"


def test_an_interrupted_turn_keeps_the_history_it_reached(tmp_path):
    project(tmp_path)
    calls = {"n": 0}

    def stream(chunks):
        calls["n"] += 1
        if calls["n"] == 2:
            raise KeyboardInterrupt
        msg = None
        for c in chunks:
            msg = c
        return SimpleNamespace(message=msg, text=(msg.content if msg else ""), stopped=False, printed=True)

    hooks, _ = fake_hooks()
    hooks.stream = stream
    s = C.ChatSession(workspace=tmp_path, llm=Model(call(tc("read_file", 1, path="tests/test_calc.py")),
                                                    AIMessage(content="never")), hooks=hooks)
    history = msgs("look")
    with pytest.raises(KeyboardInterrupt):
        s.turn(history)
    assert isinstance(history[-1], ToolMessage), "the read before ctrl+c stays in the history, as before"


def test_tools_and_approvals_run_on_the_main_thread(tmp_path):
    project(tmp_path)
    where = []
    hooks, _ = fake_hooks()

    def confirm(title, detail, question):
        where.append(threading.current_thread() is threading.main_thread())
        return True

    hooks.confirm = confirm
    s = C.ChatSession(workspace=tmp_path, mode="approve",
                      llm=Model(call(tc("write_file", 1, path="calc.py", content="def add(a, b):\n    return a + b\n")),
                                AIMessage(content="Written.")), hooks=hooks)
    s.turn(msgs("write calc.py"))
    assert where and all(where), "prompt_toolkit approvals and ctrl+c need the main thread"
    assert (tmp_path / "calc.py").is_file()


def test_the_step_limit_still_ends_with_a_wrap_up_answer(tmp_path):
    project(tmp_path)
    hooks, _ = fake_hooks()
    replies = [call(tc("list_files", i, path=f"d{i}")) for i in range(3)] + [AIMessage(content="Here is where I got.")]
    s = C.ChatSession(workspace=tmp_path, llm=Model(*replies), hooks=hooks)
    res = s.turn(msgs("explore"), max_steps=3)
    assert res.stopped and "step limit" in res.stop_reason and res.text == "Here is where I got."


def test_on_a_remote_backend_the_chat_redacts_secrets_before_the_call(tmp_path):
    (tmp_path / "deploy.sh").write_text("export OPENAI_API_KEY=sk-proj-abcdefghijklmnop1234\n", encoding="utf-8")
    hooks, _ = fake_hooks()
    seen = []

    class Seeing(Model):
        def stream(self, messages):
            seen.append(" ".join(str(m.content) for m in messages))
            return super().stream(messages)

    s = C.ChatSession(workspace=tmp_path, llm=Seeing(call(tc("read_file", 1, path="deploy.sh")),
                                                     AIMessage(content="It sets a key.")), hooks=hooks)
    s.backend_kind = "remote"
    s.turn(msgs("what is in deploy.sh?"))
    assert len(seen) == 2 and "sk-proj-abcdefghijklmnop1234" not in seen[1] and "[REDACTED_SECRET]" in seen[1]
