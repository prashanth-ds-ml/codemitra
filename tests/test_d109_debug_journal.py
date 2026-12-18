"""D-109 C2 (Qwen Code Q16): the debug journal: hypothesis / change / result of each failed attempt in
.codemitra/debug.md, read by every next attempt, and a step back after 3 failed attempts."""
from langchain_core.messages import AIMessage

from app.core import chat as C
from app.core import debug_journal as DJ
from app.core import fix_flow as X
from tests.test_fix_flow import GOOD_BALANCE, UTILS, _fix_only
from tests.test_stream_guard import Streaming


def caused(cause, code):
    return AIMessage(content=f"Cause: {cause}\n```python\n{code}```")


WRONG = ["def balance(paid, owed):\n    return paid * owed\n", "def balance(paid, owed):\n    return owed - paid\n",
         "def balance(paid, owed):\n    return paid + owed + 0\n"]


def test_the_journal_keeps_each_attempt_and_steps_back_after_three(tmp_path):
    j = DJ.Journal(tmp_path, "fix test_balance")
    assert j.for_prompt() == "" and not j.path.exists()
    j.add("adds instead of subtracting", "- a + b\n+ a * b", "taken back: assert 40 == 6")
    assert j.path.exists() and "## Attempt 1" in j.path.read_text(encoding="utf-8")
    assert "Hypothesis: adds instead of subtracting" in j.for_prompt() and "Step back" not in j.for_prompt()
    j.add("", "x", "y")
    j.add("z", "x", "y")
    assert "Hypothesis: (not stated)" in j.for_prompt() and "3 attempts did not fix it. Step back" in j.for_prompt()
    assert DJ.hypothesis("**Cause:** the sign is wrong\n```python```") == "the sign is wrong"
    assert DJ.hypothesis("no cause here") == ""


def test_the_fix_flow_writes_the_journal_and_the_next_attempt_sees_it(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    m = Streaming(script=[caused("guess 1", WRONG[0]), caused("the subtraction is reversed", GOOD_BALANCE)], seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed" and res.steps == 2
    second = m.seen[1]["last"]
    assert "Hypothesis: guess 1" in second and "taken back" in second and "Step back" not in second
    assert "Start with one line `Cause:" in m.seen[0]["last"]            # every reply names its hypothesis
    journal = (tmp_path / ".codemitra" / "debug.md").read_text(encoding="utf-8")
    assert journal.count("## Attempt") == 1 and "Hypothesis: guess 1" in journal


def test_two_attempts_without_progress_end_the_fix_flow_with_both_in_the_journal(tmp_path):
    """D-111 W3: retries follow progress, so the fix flow stops after 2 tries that did not help (the step-back note
    after 3 attempts still serves the chat's rounds; see the Journal test above)."""
    ws = _fix_only(tmp_path, UTILS)
    m = Streaming(script=[caused(f"guess {i}", code) for i, code in enumerate(WRONG, 1)]
                  + [caused("the subtraction is reversed", GOOD_BALANCE)], seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "stuck" and res.steps == 2
    journal = (tmp_path / ".codemitra" / "debug.md").read_text(encoding="utf-8")
    assert journal.count("## Attempt") == 2 and "Hypothesis: guess 2" in journal


def test_a_first_fix_that_passes_writes_no_journal(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    X.fix("fix test_balance", ws, Streaming(script=[caused("sign", GOOD_BALANCE)], seen=[]),
          record_path=tmp_path / "r.jsonl")
    assert not (tmp_path / ".codemitra" / "debug.md").exists()


def test_the_chat_round_note_carries_the_journal_and_asks_for_the_cause(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    from tests.test_chat_core import fake_hooks
    hooks, _ = fake_hooks()
    s = C.ChatSession(workspace=ws.root, llm=None, hooks=hooks)
    s._prev_user_full = "fix the balance"
    (ws.root / "src" / "shop" / "utils.py").write_text(UTILS.replace("paid + owed", "paid * owed"), encoding="utf-8")
    res = C.TurnResult(text="Cause: it adds instead of subtracting")
    first = s._test_after_change(res, 1)
    assert "Round 1 of 3" in first and "Hypothesis: it adds instead of subtracting" in first
    assert "write one line `Cause:" in first
    res.text = "Cause: maybe the order"
    s._test_after_change(res, 2)
    last = s._test_after_change(res, 3)
    assert "still fail after 3 rounds" in last and "Hypothesis: maybe the order" in last
    assert (ws.root / ".codemitra" / "debug.md").read_text(encoding="utf-8").count("## Attempt") == 3
