"""D-094 step 1 (E-200): the stream guard stops a looping or over-long call while it streams, the solve engine asks
once more with thinking off, and thinking runs only on the first call and after a failure (B4)."""
import json

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

from app.core import loop as L
from app.core import stream_guard as SG
from app.core import tools as T

LOOP = ("I'm analyzing the board structure and realizing my current approach doesn't match the expected behavior. "
        "The key insight is that territory should be determined by surrounding stones, not the cell's own content. ")


def thinking_chunk(text):
    return ChatGenerationChunk(message=AIMessageChunk(content="", additional_kwargs={"reasoning_content": text}))


def words(text):
    return [w + " " for w in text.split(" ") if w]


# ── the guard on its own ──────────────────────────────────────────────────────────────────────────────────────────

def test_a_paragraph_repeated_in_thinking_is_stopped_long_before_the_output_cap():
    g = SG.StreamGuard()
    with pytest.raises(SG.LoopAbort) as stop:
        for w in words(LOOP * 60):
            g.feed(w, "")
    assert stop.value.why == "repetition" and stop.value.part == "thinking"
    assert stop.value.tokens < 1000  # the real runaways went to 8192 tokens


def test_varied_thinking_under_the_budget_passes():
    g = SG.StreamGuard()
    for i in range(1500):
        g.feed(f"step {i}: check case {i * 7 % 13} against rule {i % 5}. ", "")
    assert g.think_tokens == 1500


def test_thinking_over_the_budget_is_stopped():
    g = SG.StreamGuard(budget=100)
    with pytest.raises(SG.LoopAbort) as stop:
        for i in range(200):
            g.feed(f"t{i} ", "")
    assert stop.value.why == "budget" and stop.value.tokens == 101


def test_a_repeating_answer_is_stopped_too():
    g = SG.StreamGuard()
    with pytest.raises(SG.LoopAbort) as stop:
        for w in words(LOOP * 60):
            g.feed("", w)
    assert stop.value.part == "answer"


def test_guard_chunks_closes_the_stream_so_ollama_stops():
    closed = []

    def gen():
        try:
            for w in words(LOOP * 60):
                yield AIMessageChunk(content="", additional_kwargs={"reasoning_content": w})
        finally:
            closed.append(True)

    with pytest.raises(SG.LoopAbort):
        list(SG.guard_chunks(gen(), SG.StreamGuard()))
    assert closed == [True]


def test_with_guard_sets_thinking_and_leaves_the_original_alone():
    from app.llm import get_local_llm
    m = get_local_llm("qwen3.5:latest", reasoning=True)
    g = SG.with_guard(m, SG.StreamGuard(), thinking=False)
    assert g.reasoning is False and m.reasoning is True
    assert any(isinstance(c, SG.GuardCallback) for c in g.callbacks) and not m.callbacks


# ── in the solve engine ───────────────────────────────────────────────────────────────────────────────────────────

class Streaming(BaseChatModel):
    """A chat model that streams its script; an item ("loop",) streams a repeated paragraph as thinking forever."""
    script: list = []
    seen: list = []
    model: str = "scripted"
    reasoning: bool | None = True

    @property
    def _llm_type(self) -> str:
        return "streaming-scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append({"reasoning": self.reasoning, "last": str(messages[-1].content)})
        item = self.script.pop(0) if self.script else AIMessage(content="")
        if item == ("loop",):
            for w in words(LOOP * 400):  # would be ~16K tokens without the guard
                if run_manager:
                    run_manager.on_llm_new_token(w, chunk=thinking_chunk(w))
            raise AssertionError("the guard did not stop the stream")
        return ChatResult(generations=[ChatGeneration(message=item)])


def tc(name, n, **args):
    return {"name": name, "args": args, "id": f"c{n}", "type": "tool_call"}


def _ws(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("from a import f\n\n\ndef test_f():\n    assert f() == 2\n",
                                                  encoding="utf-8")
    (tmp_path / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    return T.Workspace(tmp_path, test_command="python -m pytest -q tests")


def _rows(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]


def test_a_looping_call_is_stopped_and_asked_again_without_thinking(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(script=[("loop",),
                          AIMessage(content="", tool_calls=[tc("read_file", 0, path="a.py")]),
                          AIMessage(content="", tool_calls=[tc("edit_file", 1, path="a.py", old="return 1",
                                                               new="return 2")]),
                          AIMessage(content="fixed", tool_calls=[tc("run_tests", 2)])], seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("make f return 2", ws, m, record_path=rec)
    assert res.status == "passed"
    aborts = [r for r in _rows(rec) if r["kind"] == "loop_abort"]
    assert len(aborts) == 1 and aborts[0]["why"] == "repetition" and aborts[0]["part"] == "thinking"
    assert m.seen[0]["reasoning"] is True                      # the first call plans with thinking
    assert m.seen[1]["reasoning"] is False                     # the retry answers without it
    assert "Act now" in m.seen[1]["last"]                      # ... and is told why
    assert res.tokens_out > 0                                  # the stopped call's tokens are counted


def test_a_retry_that_loops_too_gives_an_empty_reply_never_a_pass(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(script=[("loop",), ("loop",)], seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("make f return 2", ws, m, record_path=rec, max_steps=4)
    assert res.status != "passed"
    assert [r["retry"] for r in _rows(rec) if r["kind"] == "loop_abort"][:2] == [False, True]


def test_thinking_only_on_the_first_call_and_after_a_failed_test(tmp_path, monkeypatch):
    monkeypatch.delenv("CODEMITRA_THINK_POLICY", raising=False)
    ws = _ws(tmp_path)
    m = Streaming(script=[AIMessage(content="", tool_calls=[tc("read_file", 0, path="a.py")]),
                          AIMessage(content="", tool_calls=[tc("run_tests", 1)]),       # fails: f() == 1
                          AIMessage(content="", tool_calls=[tc("edit_file", 2, path="a.py", old="return 1",
                                                               new="return 2")]),
                          AIMessage(content="ok", tool_calls=[tc("run_tests", 3)])], seen=[])
    res = L.solve("make f return 2", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed"
    assert [s["reasoning"] for s in m.seen] == [True, False, True, False]


def test_think_policy_always_keeps_the_old_behaviour(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEMITRA_THINK_POLICY", "always")
    ws = _ws(tmp_path)
    m = Streaming(script=[AIMessage(content="", tool_calls=[tc("read_file", 0, path="a.py")]),
                          AIMessage(content="", tool_calls=[tc("edit_file", 1, path="a.py", old="return 1",
                                                               new="return 2")]),
                          AIMessage(content="ok", tool_calls=[tc("run_tests", 2)])], seen=[])
    L.solve("make f return 2", ws, m, record_path=tmp_path / "r.jsonl")
    assert [s["reasoning"] for s in m.seen] == [True, True, True]


def test_a_model_that_does_not_think_is_never_switched_on(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(reasoning=None, script=[AIMessage(content="", tool_calls=[tc("edit_file", 1, path="a.py",
                                                                             old="return 1", new="return 2")]),
                                          AIMessage(content="ok", tool_calls=[tc("run_tests", 2)])], seen=[])
    L.solve("make f return 2", ws, m, record_path=tmp_path / "r.jsonl")
    assert {s["reasoning"] for s in m.seen} == {None}
