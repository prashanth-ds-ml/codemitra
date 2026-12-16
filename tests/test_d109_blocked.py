"""D-109 C5 (Qwen Code Q9): every record row says where it came from (user / tool / model / harness), and "I am
blocked" is accepted only for a user decision, an outside cause, or the same cause three turns running."""
import json

from app.core import chat as C
from app.core import finish_gate as FG
from app.core import loop as L
from tests.test_s24_finish_gate import _change, _gates

FAILED_TEST = (("run_tests", False, "FAILED tests/test_pay.py::test_pay - assert 5 == 6\n1 failed in 0.1s"),)
NO_NETWORK = (("run_command", False, "pip install fpdf\nERROR: Could not resolve host: pypi.org (ConnectionError)"),)


def _gate(tmp_path, text, tools=FAILED_TEST, turn=1, s=None):
    s = s or _change(tmp_path)
    s.turn_no, s.turn_tools, s._gate_done = turn, list(tools), set()
    s._prev_user_full = "fix test_pay"
    res = C.TurnResult(journal=[{"path": str(tmp_path / "pay.py"), "before": "a", "after": "b"}])
    return s, s._finish_gate(text, res, 1)


def _blocked_rows(s):
    return [json.loads(x) for x in s.rec.path.read_text(encoding="utf-8").splitlines()
            if json.loads(x)["kind"] == "blocked"]


def test_blocked_with_the_next_step_in_its_hands_is_sent_back(tmp_path):
    s, note = _gate(tmp_path, "I'm stuck: I cannot proceed with this fix.")
    assert "you said you are blocked" in note and "run_tests: FAILED tests/test_pay.py::test_pay" in note
    assert [g["check"] for g in _gates(s)] == ["blocked"] and _blocked_rows(s)[0]["accepted"] == ""


def test_a_user_decision_or_an_outside_cause_is_accepted(tmp_path):
    s, note = _gate(tmp_path, "I'm blocked: should I change the test's expected value or the code?")
    assert note == "" and _blocked_rows(s)[-1]["accepted"] == "user_decision"
    (tmp_path / "x").mkdir()
    s2, note2 = _gate(tmp_path / "x", "I cannot continue: the package index is unreachable.", NO_NETWORK)
    assert note2 == "" and _blocked_rows(s2)[-1]["accepted"] == "outside"
    assert "Could not resolve host" in _blocked_rows(s2)[-1]["cause"]


def test_the_same_cause_three_turns_running_is_accepted(tmp_path):
    s, first = _gate(tmp_path, "I am blocked.", turn=1)
    _, second = _gate(tmp_path, "I am blocked.", turn=2, s=s)
    _, third = _gate(tmp_path, "I am blocked.", turn=3, s=s)
    assert first and second and third == ""
    assert [r["accepted"] for r in _blocked_rows(s)] == ["", "", "same_cause"]
    other = (("run_tests", False, "FAILED tests/test_pay.py::test_tax - KeyError"),)
    _, fourth = _gate(tmp_path, "I am blocked.", other, turn=4, s=s)
    assert fourth                                                   # a new cause starts again


def test_plain_answers_are_not_blocked_claims():
    assert not FG.says_blocked("Fixed pay(); the tests pass.") and not FG.says_blocked("It blocks the UI thread.")
    assert FG.says_blocked("This cannot be fixed without the API.") and FG.says_blocked("I'm unable to complete it")
    assert FG.asks_decision("Do you want me to drop the column?") and not FG.asks_decision("Which one failed.")


def test_every_record_row_says_where_it_came_from(tmp_path):
    rec = L.Recorder(tmp_path / "r.jsonl", traces=False)
    for kind in ("turn_start", "tool", "model", "claim", "gate"):
        rec.write(kind, turn=1)
    rec.write("tool", source="user")                                   # a caller can say it outright
    rows = [json.loads(x) for x in (tmp_path / "r.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["source"] for r in rows] == ["user", "tool", "model", "model", "harness", "user"]
