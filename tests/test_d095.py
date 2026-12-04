"""D-095: the small-model fixes from the 2026-12-04 research (QWEN_CODE_REFERENCE.md, SMALL_MODEL_AGENT_BRAINSTORM.md).

A no-op edit is an error; an edit that breaks a Python file is refused (SWE-agent); a missed edit shows the closest
lines (nanocoder); a thinking-budget stop carries the thinking into the re-ask (little-coder) at 2048 tokens; the
model sees its calls left (Qoder); the output cap fits the room left in the context (Qwen Code); the Polyglot runner
has a tests-visible protocol."""
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.core import engine_lc as E
from app.core import loop as L
from app.core import stream_guard as SG
from app.core import tools as T
from tests.test_engine_langgraph import Chat, _ws, tc


def _read(ws, rel):
    T.read_file(ws, rel)
    return (ws.root / rel).read_text(encoding="utf-8")


# ── edit_file ───────────────────────────────────────────────────────────────────────────────────────────────

def test_an_edit_with_the_same_old_and_new_is_an_error_not_a_change(tmp_path):
    ws = _ws(tmp_path)
    _read(ws, "a.py")
    with pytest.raises(T.ToolError, match="No change"):
        T.edit_file(ws, "a.py", "    return 1", "    return 1")
    assert "a.py" not in ws.changed


def test_an_edit_that_leaves_the_file_as_it_was_is_an_error(tmp_path):
    ws = _ws(tmp_path)
    _read(ws, "a.py")
    # the forgiving match finds the line despite the trailing spaces; `new` re-indented is the same line again
    with pytest.raises(T.ToolError, match="No change"):
        T.edit_file(ws, "a.py", "return 1  ", "return 1")
    assert "a.py" not in ws.changed


def test_old_without_its_indentation_and_new_with_it_does_not_double_the_indentation(tmp_path):
    # E-203: the exact match found `return 1` mid-line and kept the file's 4 spaces in front of new's 4
    ws = _ws(tmp_path, code="def f():\n    x = 1\n    return 1\n")
    _read(ws, "a.py")
    T.edit_file(ws, "a.py", "return 1", "    return 2")
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "def f():\n    x = 1\n    return 2\n"


def test_old_without_indentation_and_new_without_it_keeps_the_files_indentation(tmp_path):
    ws = _ws(tmp_path, code="def f():\n    return 1\n")
    _read(ws, "a.py")
    T.edit_file(ws, "a.py", "return 1", "return 2")
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "def f():\n    return 2\n"


def test_an_edit_that_breaks_the_syntax_is_refused_and_the_file_kept(tmp_path):
    ws = _ws(tmp_path)
    before = _read(ws, "a.py")
    with pytest.raises(T.ToolError) as err:
        T.edit_file(ws, "a.py", "    return 1", "    return (1")
    assert "Not applied" in str(err.value) and "unchanged" in str(err.value)
    assert "do not repeat the same edit" in str(err.value)
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == before
    assert "a.py" not in ws.changed


def test_a_file_that_was_already_broken_can_still_be_edited_step_by_step(tmp_path):
    ws = _ws(tmp_path, code="def f(:\n    return 1\n")
    _read(ws, "a.py")
    out = T.edit_file(ws, "a.py", "    return 1", "    return 2")
    assert out.startswith("Edited a.py")


def test_a_good_edit_still_works(tmp_path):
    ws = _ws(tmp_path)
    _read(ws, "a.py")
    assert T.edit_file(ws, "a.py", "    return 1", "    return 2").startswith("Edited a.py")
    assert "return 2" in (tmp_path / "a.py").read_text(encoding="utf-8")


def test_a_missed_edit_shows_the_closest_real_lines_and_changes_nothing(tmp_path):
    code = "def area(w, h):\n    total = w * h\n    return total\n\n\ndef other():\n    return 0\n"
    ws = _ws(tmp_path, code=code)
    _read(ws, "a.py")
    with pytest.raises(T.ToolError) as err:
        T.edit_file(ws, "a.py", "    total = w * hh\n    return total", "    return w * h")
    msg = str(err.value)
    assert "closest lines in 'a.py' are 2-3" in msg
    assert "   2|     total = w * h" in msg
    assert (tmp_path / "a.py").read_text(encoding="utf-8") == code


def test_a_missed_edit_far_from_anything_gives_no_made_up_candidate(tmp_path):
    ws = _ws(tmp_path)
    _read(ws, "a.py")
    with pytest.raises(T.ToolError) as err:
        T.edit_file(ws, "a.py", "class Zebra:\n    stripes = []", "x")
    assert "closest lines" not in str(err.value)


# ── thinking budget and carry-over ──────────────────────────────────────────────────────────────────────────

def test_the_thinking_budget_is_2048_tokens():
    assert SG.THINK_BUDGET_TOKENS == 2048


def test_a_budget_stop_carries_the_end_of_the_thinking_into_the_re_ask():
    g = SG.StreamGuard(budget=5, detect=False)
    with pytest.raises(SG.LoopAbort) as stop:
        for i in range(10):
            g.feed(f"step{i} ", "")
    msgs = stop.value.retry_messages()
    assert isinstance(msgs[0], AIMessage) and msgs[0].content.startswith("Here is my analysis so far:\n")
    assert "step5" in msgs[0].content
    assert isinstance(msgs[1], HumanMessage) and "act on it directly" in msgs[1].content


def test_the_carried_thinking_is_only_the_last_part():
    g = SG.StreamGuard(budget=3000, detect=False)
    with pytest.raises(SG.LoopAbort) as stop:
        for _ in range(3001):
            g.feed("x", "")
    assert len(stop.value.thinking) == SG.CARRY_CHARS


def test_a_repetition_stop_does_not_carry_the_looping_thinking():
    stop = SG.LoopAbort("repetition", "thinking", 900, thinking="the same paragraph again")
    msgs = stop.retry_messages()
    assert len(msgs) == 1 and isinstance(msgs[0], HumanMessage) and "Act now" in msgs[0].content


# ── output cap fitted to the context ────────────────────────────────────────────────────────────────────────

def test_the_output_cap_is_lowered_when_the_prompt_leaves_less_room():
    # 32K window, 24.5K prompt: 8192 would run past the window; the margin is max(1024, 5%) = 1638
    assert SG.fitted_output(24_500, 32_768, 8192) == 32_768 - 24_500 - 1638


def test_the_output_cap_is_kept_when_it_fits_and_never_goes_below_the_floor():
    assert SG.fitted_output(5_000, 32_768, 8192) is None
    assert SG.fitted_output(32_000, 32_768, 8192) == SG.MIN_OUTPUT_TOKENS
    assert SG.fitted_output(5_000, 32_768, None) is None


def test_with_guard_sets_the_fitted_cap_on_a_chat_model_copy():
    from langchain_ollama import ChatOllama
    m = ChatOllama(model="x", num_predict=8192)
    copy = SG.with_guard(m, SG.StreamGuard(), num_predict=3000)
    assert copy.num_predict == 3000 and m.num_predict == 8192


# ── calls left ──────────────────────────────────────────────────────────────────────────────────────────────

def test_the_calls_left_note_explains_once_then_only_counts():
    run = SimpleNamespace(max_steps=20, result=SimpleNamespace(steps=3), budget_told=False)
    first = E.budget_note(run)
    assert "17 model calls left" in first and "never call work done when it is not" in first
    run.result.steps = 19
    second = E.budget_note(run)
    assert second == "\n[CodeMitra: 1 model call left.]"


def test_solve_shows_the_calls_left_after_each_tool_result(tmp_path):
    ws = _ws(tmp_path)
    m = Chat(script=[AIMessage(content="", tool_calls=[tc("read_file", 1, path="a.py")]),
                     AIMessage(content="", tool_calls=[tc("edit_file", 2, path="a.py", old="    return 1",
                                                          new="    return 2")]),
                     AIMessage(content="", tool_calls=[tc("run_tests", 3)])], seen=[])
    res = L.solve("make f return 2", ws, m, num_ctx=14000, max_steps=12, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed"
    tool_msgs = [msg for req in m.seen if "messages" in req for msg in req["messages"] if isinstance(msg, ToolMessage)]
    assert any("model calls left. Use them" in str(t.content) for t in tool_msgs)
    assert any(str(t.content).endswith("[CodeMitra: 10 model calls left.]") for t in tool_msgs)
