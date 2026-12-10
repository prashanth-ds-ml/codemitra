"""D-086: the solve loop on LangChain's create_agent + middleware (app/core/engine_lc.py).

The scripted models in the other loop tests are plain objects; these use a real LangChain BaseChatModel, so the path
a real ChatOllama takes is covered: StructuredTool execution in LangGraph's tool node, the middleware stack, and
SummarizationMiddleware (which only a real chat model gets)."""
import json

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.core import engine_lc as E
from app.core import loop as L
from app.core import tools as T


class Chat(BaseChatModel):
    """A real LangChain chat model that answers from a script and keeps every request it got."""
    script: list = []
    seen: list = []
    model: str = "scripted"

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        self.seen.append({"tools": [getattr(t, "name", None) or t.get("name") for t in tools]})
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if any("handing a coding task over" in str(m.content) for m in messages):  # SummarizationMiddleware's call
            self.seen.append({"summary": list(messages)})
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content="## TASK\nx\n## NEXT\nrun_tests"))])
        self.seen.append({"messages": list(messages)})
        if not self.script:
            msg = AIMessage(content="")
        else:
            msg = self.script.pop(0)
            if isinstance(msg, Exception):
                raise msg
        return ChatResult(generations=[ChatGeneration(message=msg)])


def tc(name, n, **args):
    return {"name": name, "args": args, "id": f"c{n}", "type": "tool_call"}


def _ws(tmp_path, code="def f():\n    return 1\n"):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("from a import f\n\n\ndef test_f():\n    assert f() == 2\n",
                                                  encoding="utf-8")
    if code is not None:
        (tmp_path / "a.py").write_text(code, encoding="utf-8")
    return T.Workspace(tmp_path, test_command="python -m pytest -q tests")



def _rows(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]


def test_langgraph_is_the_only_engine_and_the_switch_is_gone(monkeypatch):
    """D-090: the classic loop is removed; an old CODEMITRA_ENGINE=classic in someone's shell changes nothing."""
    assert L.ENGINE == "langgraph" and not hasattr(L, "engine")
    monkeypatch.setenv("CODEMITRA_ENGINE", "classic")
    assert L._lc("engine_lc").__name__ == "app.core.engine_lc"


def test_a_real_chat_model_edits_through_langgraphs_tool_node_and_passes(tmp_path):
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("read_file", 0, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("edit_file", 1, path="a.py", old="return 1", new="return 2")]),
                     AIMessage(content="fixed", tool_calls=[tc("run_tests", 2)])], seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("make f return 2", ws, m, record_path=rec)
    assert res.status == "passed" and res.steps == 3
    assert (tmp_path / "a.py").read_text(encoding="utf-8").strip().endswith("return 2")
    rows = _rows(rec)
    assert rows[0]["kind"] == "start" and rows[0]["engine"] == "langgraph"
    assert [r["name"] for r in rows if r["kind"] == "tool"] == ["read_file", "edit_file", "run_tests"]
    assert rows[-1]["kind"] == "end" and rows[-1]["status"] == "passed"
    bound = next(s["tools"] for s in m.seen if "tools" in s)
    assert {"read_file", "edit_file", "run_tests", "finish"} <= set(bound)  # StructuredTools from TOOL_SPECS


def test_finish_with_failing_tests_is_sent_back_then_fails(tmp_path):
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("finish", i, summary="done")]) for i in range(3)], seen=[])
    res = L.solve("make f return 2", ws, m, max_failed_finishes=3)
    assert res.status == "failed" and "finish 3 times" in res.summary
    sent_back = [m_ for s in m.seen if "messages" in s for m_ in s["messages"]
                 if isinstance(m_, ToolMessage) and "Not done" in str(m_.content)]
    assert sent_back, "the failing check goes back to the model"


def test_a_call_written_as_text_runs_as_a_real_call(tmp_path):
    ws = _ws(tmp_path, code="def f():\n    return 2\n")
    # E-195: nothing was changed, so the first pass is sent back once; the second run_tests ends it
    m = Chat(script=[AIMessage(content='{"name": "run_tests", "arguments": {}}')] * 2, seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("check it", ws, m, record_path=rec)
    assert res.status == "passed"
    assert any(r["kind"] == "text_tool_calls" for r in _rows(rec))
    assert any(r["kind"] == "gate" and r.get("check") == "no_work" for r in _rows(rec))


def test_replies_without_tools_are_nudged_three_times_then_stopped(tmp_path):
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="I would edit a.py") for _ in range(3)], seen=[])
    res = L.solve("make f return 2", ws, m)
    assert res.status == "stopped" and "stopped using tools" in res.summary
    nudges = [x for s in m.seen if "messages" in s for x in s["messages"]
              if isinstance(x, HumanMessage) and "Use the tools to continue" in str(x.content)]
    assert nudges


def test_the_step_limit_is_langchains_model_call_limit(tmp_path):
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("list_files", i, path=f"d{i}")]) for i in range(10)], seen=[])
    res = L.solve("make f return 2", ws, m, max_steps=3)
    assert res.status == "stuck" and "the step limit (3) was reached" in res.summary  # D-094 C4/C5
    assert sum(1 for s in m.seen if "messages" in s) == 3


def test_a_failed_model_call_is_retried_once_by_model_retry_middleware(tmp_path):
    ws = _ws(tmp_path, code="def f():\n    return 2\n")
    m = Chat(script=[RuntimeError("ollama down"), AIMessage(content="", tool_calls=[tc("run_tests", 0)]),
                     AIMessage(content="", tool_calls=[tc("run_tests", 1)])], seen=[])  # E-195: no change: twice
    rec = tmp_path / "r.jsonl"
    res = L.solve("check it", ws, m, record_path=rec)
    assert res.status == "passed"
    assert sum(1 for r in _rows(rec) if r["kind"] == "model_error") == 1


def test_two_failed_model_calls_end_with_an_error(tmp_path):
    ws = _ws(tmp_path)
    m = Chat(script=[ConnectionError("down"), ConnectionError("down")], seen=[])  # audit B3 #12: Ollama only then
    res = L.solve("x", ws, m)
    assert res.status == "error" and "Ollama" in res.summary


def test_old_tool_output_is_cleared_by_context_editing_middleware(tmp_path):
    ws = _ws(tmp_path)
    for i in range(8):
        (tmp_path / f"big{i}.txt").write_text(f"word{i} " * 1500, encoding="utf-8")
    script = [AIMessage(content="", tool_calls=[tc("read_file", i, path=f"big{i}.txt")]) for i in range(8)]
    m = Chat(script=script, seen=[])
    rec = tmp_path / "r.jsonl"
    L.solve("x", ws, m, num_ctx=16000, max_steps=8, record_path=rec)  # D-103: 5 outputs kept (was 4 at 12000)
    last = [s["messages"] for s in m.seen if "messages" in s][-1]
    assert not any(r["kind"] == "summarize" for r in _rows(rec)), "clearing was enough: no summary call"
    assert any(isinstance(x, ToolMessage) and x.content == E.PLACEHOLDER for x in last)
    assert any(r["kind"] == "compact" and r.get("by") == "ContextEditingMiddleware" for r in _rows(rec))


def test_a_full_context_is_summarized_and_the_facts_are_added(tmp_path):
    ws = _ws(tmp_path)
    for i in range(12):
        (tmp_path / f"big{i}.txt").write_text(f"word{i} " * 3000, encoding="utf-8")
    script = [AIMessage(content="", tool_calls=[tc("read_file", i, path=f"big{i}.txt")]) for i in range(12)]
    m = Chat(script=script, seen=[])
    rec = tmp_path / "r.jsonl"
    L.solve("make f return 2", ws, m, num_ctx=14000, max_steps=12, record_path=rec)
    rows = _rows(rec)
    assert any(r["kind"] == "summarize" and r.get("by") == "SummarizationMiddleware" for r in rows)
    facts = [x for s in m.seen if "messages" in s for x in s["messages"]
             if isinstance(x, HumanMessage) and "facts from the records" in str(x.content)]
    assert facts and "Last test result" in facts[0].content  # code-written facts next to the model's summary


def test_summarization_counts_the_history_as_context_editing_leaves_it():
    big = [AIMessage(content="", tool_calls=[tc("read_file", i, path="x")]) for i in range(6)]
    msgs = []
    for i, a in enumerate(big):
        msgs += [a, ToolMessage(content="x " * 4000, tool_call_id=f"c{i}")]
    from langchain_core.messages.utils import count_tokens_approximately
    assert E.cleared_tokens(msgs) < count_tokens_approximately(msgs) * 0.8  # 2 of 6 big outputs are placeholders


def test_calls_in_one_reply_run_one_at_a_time_in_order(tmp_path):
    ws = _ws(tmp_path, code=None)
    batch = AIMessage(content="", tool_calls=[tc("write_file", 0, path="a.py", content="def f():\n    return 2\n"),
                                              tc("run_tests", 1)])
    m = Chat(script=[batch], seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("make f return 2", ws, m, record_path=rec)
    assert res.status == "passed", "run_tests must see the write before it (LangGraph runs calls in parallel)"
    assert [r["name"] for r in _rows(rec) if r["kind"] == "tool"] == ["write_file", "run_tests"]


def test_tool_runs_never_overlap(tmp_path, monkeypatch):
    import threading
    import time as _t
    real, spans, lock = L.run_tool, [], threading.Lock()

    def slow(ws, name, args):
        t0 = _t.monotonic()
        _t.sleep(0.2)
        out = real(ws, name, args)
        with lock:
            spans.append((name, t0, _t.monotonic()))
        return out

    monkeypatch.setattr(L, "run_tool", slow)
    ws = _ws(tmp_path)
    batch = AIMessage(content="", tool_calls=[tc("list_files", i, path=".") if i % 2 else tc("read_file", i, path="a.py")
                                              for i in range(4)])
    L.solve("look", ws, Chat(script=[batch], seen=[]), max_steps=2)
    spans.sort(key=lambda s: s[1])
    assert len(spans) >= 2 and all(a[2] <= b[1] for a, b in zip(spans, spans[1:])), spans
    assert [s[0] for s in spans][:2] == ["read_file", "list_files"]  # the reply's order


def test_a_finished_task_never_pays_for_a_summary_call(tmp_path):
    ws = _ws(tmp_path, code="def f():\n    return 2\n")
    for i in range(5):
        (tmp_path / f"big{i}.txt").write_text(f"word{i} " * 3000, encoding="utf-8")
    script = [AIMessage(content="", tool_calls=[tc("read_file", i, path=f"big{i}.txt")]) for i in range(4)]
    script.append(AIMessage(content="", tool_calls=[tc("run_tests", 9)]))
    script.append(AIMessage(content="", tool_calls=[tc("run_tests", 10)]))  # E-195: no change: asked once more
    m = Chat(script=script, seen=[])
    rec = tmp_path / "r.jsonl"
    res = L.solve("check it", ws, m, num_ctx=14000, max_steps=10, record_path=rec)
    assert res.status == "passed"
    traces = _rows(tmp_path / "traces" / "r.jsonl")
    last_call = max(i for i, t in enumerate(traces) if t.get("kind") == "call" and t.get("step"))
    assert not [t for t in traces[last_call + 1:] if t.get("purpose") == "compact"]


def test_the_summary_call_is_traced_with_a_timeout_model(tmp_path):
    ws = _ws(tmp_path)
    for i in range(12):
        (tmp_path / f"big{i}.txt").write_text(f"word{i} " * 3000, encoding="utf-8")
    script = [AIMessage(content="", tool_calls=[tc("read_file", i, path=f"big{i}.txt")]) for i in range(12)]
    m = Chat(script=script, seen=[])
    rec = tmp_path / "r.jsonl"
    L.solve("make f return 2", ws, m, num_ctx=14000, max_steps=12, record_path=rec)
    traces = _rows(tmp_path / "traces" / "r.jsonl")
    assert any(t.get("kind") == "call" and t.get("purpose") == "compact" for t in traces)


def test_without_langchain_installed_codemitra_says_what_to_run(tmp_path, monkeypatch):
    """E-179 / D-090: `codemitra update` pulls the code; the new packages need a reinstall the user may not have done.
    With no classic loop left to fall back to, the error names the command instead of a traceback."""
    import sys
    ws, model = _ws(tmp_path), Chat(script=[], seen=[])
    monkeypatch.setitem(sys.modules, "langchain.agents", None)  # None in sys.modules: the import fails
    monkeypatch.delitem(sys.modules, "app.core.engine_lc", raising=False)
    with pytest.raises(RuntimeError, match="uv tool install --reinstall"):
        L.solve("check it", ws, model)


def test_the_model_gets_exactly_the_tool_json_the_prompt_budget_measures():
    """The prompt budget (CI) measures CodeMitra's specs; the new engine must send exactly those."""
    from langchain_core.utils.function_calling import convert_to_openai_tool
    from types import SimpleNamespace
    from app.core import harness as H
    specs = H.apply_tools(T.TOOL_SPECS, H.Harness())
    new = [convert_to_openai_tool(t) for t in E._tools(SimpleNamespace(specs=specs, ws=None))]
    assert new == [convert_to_openai_tool(s) for s in specs]


def test_the_model_call_thread_keeps_the_callers_context(tmp_path):
    import contextvars
    var = contextvars.ContextVar("probe", default="lost")
    got = []

    class Probe(Chat):
        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            got.append(var.get())
            return super()._generate(messages, stop, run_manager, **kwargs)

    var.set("kept")
    ws = _ws(tmp_path, code="def f():\n    return 2\n")
    L.solve("check it", ws, Probe(script=[AIMessage(content="", tool_calls=[tc("run_tests", 0)])], seen=[]))
    assert got and set(got) == {"kept"}


def test_model_error_rows_count_the_attempts(tmp_path):
    ws = _ws(tmp_path, code="def f():\n    return 2\n")
    m = Chat(script=[RuntimeError("down"), RuntimeError("down")], seen=[])
    rec = tmp_path / "r.jsonl"
    L.solve("x", ws, m, record_path=rec)
    assert [r["attempt"] for r in _rows(rec) if r["kind"] == "model_error"] == [0, 1]


def test_when_the_remote_stops_answering_the_laptop_model_goes_on(tmp_path, monkeypatch):
    from app.core import runinfo
    monkeypatch.setattr(runinfo, "ram_free_gb", lambda: 20.0)
    ws = _ws(tmp_path, code="def f():\n    return 2\n")
    remote = Chat(script=[ConnectionError("kaggle gone")] * 4, seen=[])
    laptop = Chat(script=[AIMessage(content="", tool_calls=[tc("run_tests", n)]) for n in (0, 1)], seen=[])  # E-195
    events, rec = [], tmp_path / "r.jsonl"
    res = L.solve("check it", ws, remote, record_path=rec, on_event=events.append, fallback_llm=laptop,
                  fallback_ctx=32768)
    assert res.status == "passed"
    assert any(r["kind"] == "fallback" and r["by"] == "ModelFallbackMiddleware" for r in _rows(rec))
    assert any("goes on with the laptop model" in e.data.get("text", "") for e in events if e.kind == "note")


def test_the_laptop_fallback_refuses_a_history_it_cannot_hold(tmp_path, monkeypatch):
    from app.core import runinfo
    monkeypatch.setattr(runinfo, "ram_free_gb", lambda: 20.0)
    ws = _ws(tmp_path)
    remote = Chat(script=[ConnectionError("kaggle gone")] * 4, seen=[])
    laptop = Chat(script=[AIMessage(content="", tool_calls=[tc("run_tests", 0)])], seen=[])
    res = L.solve("make f return 2 " + "word " * 4000, ws, remote, fallback_llm=laptop, fallback_ctx=2048)
    assert res.status == "error" and "cannot take this history" in res.summary
    assert not [s for s in laptop.seen if "messages" in s], "never sent a cut-off history"


def test_the_laptop_fallback_needs_free_ram(tmp_path, monkeypatch):
    from app.core import runinfo
    monkeypatch.setattr(runinfo, "ram_free_gb", lambda: 3.2)
    ws = _ws(tmp_path)
    res = L.solve("x", ws, Chat(script=[ConnectionError("gone")] * 4, seen=[]),
                  fallback_llm=Chat(script=[], seen=[]), fallback_ctx=32768)
    assert res.status == "error" and "free RAM" in res.summary


def test_secret_spans_find_tokens_and_env_values_but_not_code():
    from app.core.scrub import secret_spans
    text = ("GITHUB_TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0123\nOPENAI_API_KEY='sk-proj-abcdefghijklmnop1234'\n"
            "curl -H 'Authorization: Bearer abc.def.ghi'\nDEBUG=true\nMAX_TOKENS=4096\n"
            "def test_login():\n    token = \"abc\"\n")
    found = {x["value"] for x in secret_spans(text)}
    assert "ghp_abcdefghijklmnopqrstuvwxyz0123" in found and "sk-proj-abcdefghijklmnop1234" in found
    assert "abc.def.ghi" in found
    assert not ({"true", "4096", "abc"} & found), "flags, counts and test fixtures stay readable"


class RemoteChat(Chat):
    base_url: str = "https://example.trycloudflare.com/tok"


def test_a_remote_model_never_sees_a_secret_a_tool_read(tmp_path):
    ws = _ws(tmp_path, code="def f():\n    return 2\n")
    # .env itself is never read (tools.py); a token pasted into an ordinary file is what the guard is for
    (tmp_path / "deploy.sh").write_text("export GITHUB_TOKEN=ghp_abcdefghijklmnopqrstuvwxyz0123\n", encoding="utf-8")
    script = [AIMessage(content="", tool_calls=[tc("read_file", 0, path="deploy.sh")]),
              AIMessage(content="", tool_calls=[tc("run_tests", 1)])]
    remote = RemoteChat(script=list(script), seen=[])
    L.solve("check it", ws, remote)
    sent = " ".join(str(x.content) for s in remote.seen if "messages" in s for x in s["messages"])
    assert "ghp_abcdefghijklmnopqrstuvwxyz0123" not in sent and "[REDACTED_SECRET]" in sent
    local = Chat(script=list(script), seen=[])
    L.solve("check it", ws, local)
    sent = " ".join(str(x.content) for s in local.seen if "messages" in s for x in s["messages"])
    assert "ghp_abcdefghijklmnopqrstuvwxyz0123" in sent, "on this machine nothing is hidden"
