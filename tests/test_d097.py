"""D-097: the partial and pending items from the agent comparison.
- edits that break JSON / TOML / YAML are refused too, and write_file over a file that parses;
- the chat streams through the stream guard and fits its output cap;
- the tool-loop extras: last 5 outputs, repeat-read note and capsule always on since D-103; the diff review behind
  CODEMITRA_LOOP_EXTRAS."""
import json
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.core import chat as C
from app.core import chat_lc as CL
from app.core import engine_lc as E
from app.core import tools as T
from tests.test_engine_langgraph import Chat, _rows, _ws, tc
from tests.test_stream_guard import LOOP, thinking_chunk, words


def _seen(tmp_path):
    return T.Workspace(tmp_path)


# ── refusing edits that break more kinds of file ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name,good,old,new,said", [
    ("cfg.json", '{"a": 1, "b": 2}\n', '"b": 2', '"b": 2,', "line"),
    ("pyproject.toml", '[tool]\nname = "x"\n', 'name = "x"', 'name = "x', "line"),
    ("ci.yml", "jobs:\n  test:\n    runs: pytest\n", "runs: pytest", "runs: [pytest", "line"),
])
def test_an_edit_that_breaks_json_toml_or_yaml_is_refused_and_the_file_kept(tmp_path, name, good, old, new, said):
    (tmp_path / name).write_text(good, encoding="utf-8")
    ws = _seen(tmp_path)
    T.read_file(ws, name)
    with pytest.raises(T.ToolError) as e:
        T.edit_file(ws, name, old, new)
    assert "Not applied: this edit would break" in str(e.value) and said in str(e.value)
    assert "brackets, quotes or commas" in str(e.value)
    assert (tmp_path / name).read_text(encoding="utf-8") == good


def test_an_already_broken_json_file_can_still_be_edited(tmp_path):
    (tmp_path / "x.json").write_text('{"a": 1,,}\n', encoding="utf-8")
    ws = _seen(tmp_path)
    T.read_file(ws, "x.json")
    T.edit_file(ws, "x.json", '"a": 1,,', '"a": 2,,')  # still broken, but it was before: allowed
    assert "2" in (tmp_path / "x.json").read_text(encoding="utf-8")


def test_write_file_over_a_file_that_parses_is_refused_when_it_would_break_it_but_a_new_file_is_free(tmp_path):
    (tmp_path / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    ws = _seen(tmp_path)
    T.read_file(ws, "a.py")
    with pytest.raises(T.ToolError) as e:
        T.write_file(ws, "a.py", "def f(:\n    return 2\n")
    assert "Not applied" in str(e.value) and "in the content" in str(e.value)
    assert T.write_file(ws, "b.py", "def g(:\n").startswith("Wrote b.py")  # a skeleton may start broken


# ── the chat ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_chat_stream_is_stopped_when_the_thinking_repeats_itself_and_becomes_a_runaway():
    chunks = (thinking_chunk(w) for w in words(LOOP * 400))
    with pytest.raises(C.Runaway) as e:
        list(CL.guarded(chunks))
    assert "repeating itself" in str(e.value) and "repeating itself" in e.value.note


def test_a_normal_chat_stream_passes_through_unchanged():
    chunks = [thinking_chunk("Let me look."), AIMessage(content="Hello there.")]
    assert list(CL.guarded(iter(chunks))) == chunks


def test_the_chat_lowers_its_output_cap_when_the_prompt_leaves_little_room():
    from langchain_ollama import ChatOllama
    rows = []
    llm = ChatOllama(model="x", num_predict=8192)
    session = SimpleNamespace(llm=llm, num_ctx=16384, rec=SimpleNamespace(write=lambda k, **d: rows.append((k, d))),
                              turn_no=1)
    m = CL._ScreenModel(session=session, turn=SimpleNamespace(step=1, specs=[]), bound=None, specs=[])
    big = [HumanMessage(content="word " * 40000)]          # ~10K tokens of prompt in a 16K window
    fitted = m._fitted(big)
    assert fitted.num_predict < 8192 and rows and rows[0][0] == "output_cap"
    assert m._fitted([HumanMessage(content="hi")]) is llm  # it fits: the model as it was


# ── the tool-loop extras ───────────────────────────────────────────────────────────────────────────────────────

FIX = "def f():\n    return 2\n"


def _outputs(m):
    """The tool results the model saw, in order (from its fullest request: when the script runs out, the empty
    replies start a fresh round with an empty history, D-102 P8)."""
    asks = [s["messages"] for s in m.seen if "messages" in s]
    last = max(reversed(asks), key=lambda msgs: sum(1 for x in msgs if x.type == "tool"))
    return [str(x.content) for x in last if x.type == "tool"]


def test_the_diff_review_is_off_by_default_and_the_repeat_read_note_on(tmp_path, monkeypatch):  # D-103
    monkeypatch.delenv("CODEMITRA_LOOP_EXTRAS", raising=False)
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("read_file", 0, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("read_file", 1, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("write_file", 2, path="a.py", content=FIX),
                                                       tc("run_tests", 3)])], seen=[])
    res = E.solve("make f return 2", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed" and res.steps == 3          # no review step
    outs = _outputs(m)
    assert "has not changed since you read it" in outs[1]


def test_a_repeat_read_of_an_unchanged_file_gets_a_note_and_a_changed_one_is_read_again(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEMITRA_LOOP_EXTRAS", "1")
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("read_file", 0, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("read_file", 1, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("edit_file", 2, path="a.py", old="return 1",
                                                          new="return 3")]),
                     AIMessage(content="", tool_calls=[tc("read_file", 3, path="a.py")])], seen=[])
    rec = tmp_path / "r.jsonl"
    E.solve("make f return 2", ws, m, record_path=rec, max_steps=5)
    outs = _outputs(m)
    assert "has not changed since you read it" in outs[1]
    assert "return 3" in outs[3]                               # changed since: read again
    assert [r["path"] for r in _rows(rec) if r["kind"] == "reread_note"] == ["a.py"]


def test_before_done_the_model_reviews_its_diff_once_then_finish_passes(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEMITRA_LOOP_EXTRAS", "1")
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("read_file", 0, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("edit_file", 1, path="a.py", old="return 1",
                                                          new="return 2"), tc("run_tests", 2)]),
                     AIMessage(content="", tool_calls=[tc("finish", 3, summary="f returns 2")])], seen=[])
    rec = tmp_path / "r.jsonl"
    res = E.solve("make f return 2", ws, m, record_path=rec)
    assert res.status == "passed" and res.steps == 3
    review = [str(x.content) for x in [s for s in m.seen if "messages" in s][-1]["messages"]
              if "review your change" in str(x.content)]
    assert review and "-    return 1" in review[0] and "+    return 2" in review[0]
    assert [r["check"] for r in _rows(rec) if r["kind"] == "gate"] == ["review_diff"]


def test_a_failing_run_starts_with_the_capsule_and_old_outputs_beyond_five_are_cleared(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEMITRA_LOOP_EXTRAS", "1")
    ws = _ws(tmp_path)
    calls = [AIMessage(content="", tool_calls=[tc("search", i, pattern=f"word{i}")]) for i in range(5)]
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("run_tests", 9)]), *calls], seen=[])
    E.solve("make f return 2", ws, m, record_path=tmp_path / "r.jsonl", max_steps=7)
    outs = _outputs(m)
    assert outs[0] == E.PLACEHOLDER                             # the first of six results is cleared
    first = [s for s in m.seen if "messages" in s][1]["messages"]
    shown = [str(x.content) for x in first if x.type == "tool"][0]
    assert shown.startswith("Failing, in short:\nFAILED tests/test_a.py::test_f")


# ── the first review of D-097 (E-206) ──────────────────────────────────────────────────────────────────────────

def test_the_chat_guard_has_no_thinking_budget():
    long_thinking = (thinking_chunk(f"step {i} of the reasoning about a new idea number {i * 7}.") for i in range(3000))
    assert sum(1 for _ in CL.guarded(long_thinking)) == 3000   # long but not repeating: passes


def test_results_since_finds_the_read_only_while_it_is_still_in_the_history():
    from langchain_core.messages import ToolMessage
    msgs = [ToolMessage(content="x", tool_call_id=i) for i in ("a", "b", "c")]
    assert E.results_since({"messages": msgs}, "a") == 2
    assert E.results_since({"messages": msgs}, "c") == 0
    assert E.results_since({"messages": msgs[1:]}, "a") is None   # a fresh round or a summary took it away
    assert E.results_since({"messages": msgs}, None) is None


def test_a_read_whose_output_was_cleared_is_not_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEMITRA_LOOP_EXTRAS", "1")
    ws = _ws(tmp_path)
    others = [AIMessage(content="", tool_calls=[tc("search", i, pattern=f"w{i}")]) for i in range(1, 6)]
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("read_file", 0, path="a.py")]), *others,
                     AIMessage(content="", tool_calls=[tc("read_file", 9, path="a.py")])], seen=[])
    E.solve("make f return 2", ws, m, record_path=tmp_path / "r.jsonl", max_steps=8)
    assert "return 1" in _outputs(m)[-1]


def test_a_word_answer_to_the_review_note_ends_the_run_passed(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEMITRA_LOOP_EXTRAS", "1")
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("read_file", 5, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("edit_file", 0, path="a.py", old="return 1",
                                                          new="return 2"), tc("run_tests", 1)]),
                     AIMessage(content="The diff looks right.")], seen=[])   # an answer in words, no finish
    res = E.solve("make f return 2", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed" and res.summary == "The diff looks right."


def test_the_record_keeps_the_whole_test_output_when_the_model_sees_the_capsule(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEMITRA_LOOP_EXTRAS", "1")
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("run_tests", 0)])], seen=[])
    rec = tmp_path / "r.jsonl"
    E.solve("make f return 2", ws, m, record_path=rec, max_steps=2)
    row = [r for r in _rows(rec) if r["kind"] == "tool" and r["name"] == "run_tests"][0]
    assert not row["output"].startswith("Failing, in short") and "assert" in row["output"]


@pytest.mark.parametrize("name,good,old,new", [
    ("tsconfig.json", '{\n  // strict\n  "a": 1,\n}\n', '"a": 1', '"a": 2'),
    (".vscode/settings.json", '{"u": "http://x"} // c\n', '"http://x"', '"http://y"'),
    ("stack.yaml", "Value: !Ref Name\n", "Name", "Other"),
])
def test_jsonc_settings_and_tagged_yaml_can_be_edited(tmp_path, name, good, old, new):
    (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / name).write_text(good, encoding="utf-8")
    ws = _seen(tmp_path)
    T.read_file(ws, name)
    T.edit_file(ws, name, old, new)
    assert new in (tmp_path / name).read_text(encoding="utf-8")


def test_the_jsonc_reader_leaves_strings_alone():
    assert json.loads(T._strip_json_comments('{"u": "a//b /* c */", // x\n "v": [1,],}')) == \
        {"u": "a//b /* c */", "v": [1]}


def test_cleared_tokens_counts_with_the_keep_it_is_given():
    from langchain_core.messages import ToolMessage
    msgs = [ToolMessage(content="word " * 500, tool_call_id=str(i)) for i in range(8)]
    assert E.cleared_tokens(msgs, 5) > E.cleared_tokens(msgs, 2)


def test_a_resume_with_another_engine_tests_or_extras_is_refused(tmp_path):
    from tests.test_personal_bench import B as P  # E-197 (E-227 renamed bench/bench.py to benchlib.py)
    out = tmp_path / "r.jsonl"
    out.write_text(json.dumps({"id": "a", "engine": "langgraph", "tests": "hidden", "extras": True}) + "\n",
                   encoding="utf-8")
    assert P.resume_mismatch(out, engine="loop", tests="hidden", extras=True) == ""
    assert "engine=loop" in P.resume_mismatch(out, engine="flow", tests="hidden", extras=False)
    assert P.resume_mismatch(out, engine="loop", tests="visible", extras=True)
    assert P.resume_mismatch(out, engine="loop", tests="hidden", extras=False)
