"""D-094 step 3: `solve` as a fixed flow (app/core/solve_flow.py). Scripted model replies; the harness checks."""
import json

from langchain_core.messages import AIMessage

from app.core import solve_flow as F
from app.core import tools as T
from tests.test_stream_guard import Streaming

TASK = """Implement `add` so that it returns the sum of two numbers.
For example, add(2, 3) returns 5.
Adding zero changes nothing: add(7, 0) returns 7."""

STUB = "def add(a, b):\n    pass\n"


def _ws(tmp_path, stub=STUB):
    (tmp_path / "calc.py").write_text(stub, encoding="utf-8")
    return T.Workspace(tmp_path, test_command="python -m pytest -q tests")


def _rows(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]


def block(code, after=""):
    return AIMessage(content=f"```python\n{code}```\n{after}")


ANCHORS = '''from calc import add


def test_example():
    # "add(2, 3) returns 5"
    assert add(2, 3) == 5


def test_zero():
    # "Adding zero changes nothing"
    assert add(7, 0) == 7


def test_guessed():
    # "negative numbers raise ValueError"
    import pytest
    with pytest.raises(ValueError):
        add(-1, 1)
'''


# ── the pieces ──────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_interface_is_read_from_the_starter_file():
    src = "def recite(start_verse, end_verse):\n    pass\n\nclass Game:\n    def __init__(self, board):\n        pass\n"
    i = F.read_interface("x.py", src)
    assert i.functions == {"recite": ["start_verse", "end_verse"]}
    assert i.classes == {"Game": {"__init__": ["self", "board"]}}


def test_the_interface_check_catches_renames_and_missing_names_but_allows_extras():
    want = F.read_interface("x.py", "def recite(start_verse, end_verse):\n    pass\n")
    assert F.check_interface(want, "def recite(start_verse, end_verse, sep=''):\n    return []\n\ndef helper():\n"
                                   "    pass\n") == []
    assert "must take" in F.check_interface(want, "def recite(start, end):\n    return []\n")[0]
    assert "missing" in F.check_interface(want, "def sing(a, b):\n    return []\n")[0]
    assert "does not parse" in F.check_interface(want, "def recite(:\n")[0]


def test_only_tests_that_quote_the_task_are_kept():
    source, kept, dropped = F.anchored_tests(ANCHORS, TASK)
    assert kept == ["test_example", "test_zero"]
    assert dropped == ["test_guessed"]                # the task never says that: a guess, not a check
    assert "test_guessed" not in source and "from calc import add" in source


def test_quoted_tests_inside_a_class_are_kept_and_guesses_dropped():
    src = ('import unittest\nfrom calc import add\n\n\nclass TestAdd(unittest.TestCase):\n'
           '    def test_a(self):\n        # "add(2, 3) returns 5"\n        self.assertEqual(add(2, 3), 5)\n\n'
           '    def test_b(self):\n        # "it returns a float always"\n        self.assertIsInstance(add(1, 1), float)\n')
    source, kept, dropped = F.anchored_tests(src, TASK)
    assert kept == ["TestAdd.test_a"] and dropped == ["TestAdd.test_b"]


def test_assumptions_and_code_blocks_are_read():
    reply = "```python\nx = 1\n```\nASSUMPTION: returns an int\nASSUMPTION: no input checks"
    assert F.code_block(reply) == "x = 1\n"
    assert F.assumptions(reply) == ["returns an int", "no input checks"]


def test_the_target_is_the_only_top_level_source_file(tmp_path):
    ws = _ws(tmp_path)
    (tmp_path / "test_x.py").write_text("", encoding="utf-8")
    assert F.target_file(ws) == "calc.py"
    (tmp_path / "other.py").write_text("", encoding="utf-8")
    assert F.target_file(ws) is None


# ── the flow ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_flow_writes_anchors_then_code_and_passes_with_a_report(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(script=[block(ANCHORS, "ASSUMPTION: inputs are numbers"),
                          block("def add(a, b):\n    return a + b\n")], seen=[])
    rec = tmp_path / "r.jsonl"
    res = F.solve(TASK, ws, m, record_path=rec)
    assert res.status == "passed", res.summary
    assert res.steps == 2                                         # two model calls, not ~35
    assert "Verified: 2 passed" in res.summary and "2 checks quote the task" in res.summary
    assert "Assumed (the task does not say): inputs are numbers" in res.summary
    anchors = (tmp_path / F.ANCHOR_FILE).read_text(encoding="utf-8")
    assert "test_guessed" not in anchors                          # the guess never became a check
    assert [s["reasoning"] for s in m.seen] == [True, True]       # both plan: tests, then the first version


def test_a_failing_version_is_repaired_with_the_test_output(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(script=[block(ANCHORS),
                          block("def add(a, b):\n    return a - b\n"),
                          block("def add(a, b):\n    return a + b\n")], seen=[])
    res = F.solve(TASK, ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed" and res.steps == 3
    assert "The tests fail" in m.seen[2]["last"] and "assert" in m.seen[2]["last"]


def test_a_renamed_interface_is_refused_before_it_is_written(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(script=[block(ANCHORS),
                          block("def plus(x, y):\n    return x + y\n"),
                          block("def add(a, b):\n    return a + b\n")], seen=[])
    rec = tmp_path / "r.jsonl"
    res = F.solve(TASK, ws, m, record_path=rec)
    assert res.status == "passed"
    assert "interface check failed" in m.seen[2]["last"]
    assert any(r["kind"] == "interface_check" and not r["ok"] for r in _rows(rec))


def test_repairs_run_out_and_the_run_is_stuck_not_passed(tmp_path):
    ws = _ws(tmp_path)
    wrong = block("def add(a, b):\n    return 0\n")
    m = Streaming(script=[block(ANCHORS)] + [wrong] * (1 + F.MAX_REPAIRS), seen=[])
    res = F.solve(TASK, ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "stuck" and res.summary.startswith("Stuck: ")
    assert res.steps == 2 + F.MAX_REPAIRS


def test_no_quotable_check_and_no_tests_is_unverified_never_passed(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(script=[block("def test_x():\n    assert True\n"),       # quotes nothing: dropped
                          block("def add(a, b):\n    return a + b\n")], seen=[])
    res = F.solve(TASK, ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "unverified"


def test_a_looping_call_is_stopped_and_asked_again(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(script=[("loop",), block(ANCHORS), block("def add(a, b):\n    return a + b\n")], seen=[])
    rec = tmp_path / "r.jsonl"
    res = F.solve(TASK, ws, m, record_path=rec)
    assert res.status == "passed"
    assert [r["why"] for r in _rows(rec) if r["kind"] == "loop_abort"] == ["repetition"]
    assert m.seen[1]["reasoning"] is False


def test_the_model_never_gets_tools_and_never_edits_the_anchors(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(script=[block(ANCHORS), block("def add(a, b):\n    return a + b\n")], seen=[])
    F.solve(TASK, ws, m, record_path=tmp_path / "r.jsonl")
    before = (tmp_path / F.ANCHOR_FILE).read_text(encoding="utf-8")
    assert "def test_example" in before


# ── D-104 B2: the build flow's honest end lines ────────────────────────────────────────────────────────────────────

def test_a_passed_build_says_what_the_last_run_verified(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(script=[block(ANCHORS), block("def add(a, b):\n    return a + b\n")], seen=[])
    res = F.solve(TASK, ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed"
    assert res.verified.startswith("tests: 2 passed") and res.verified.endswith("(run after the last edit)")
    assert res.not_verified == ""


def test_a_stuck_build_names_the_files_no_passing_run_checked(tmp_path):
    ws = _ws(tmp_path)
    wrong = block("def add(a, b):\n    return 0\n")
    m = Streaming(script=[block(ANCHORS)] + [wrong] * (1 + F.MAX_REPAIRS), seen=[])
    res = F.solve(TASK, ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "stuck" and res.verified.startswith("nothing: the last test run failed")
    files = ", ".join(sorted([F.ANCHOR_FILE, "calc.py"]))   # the checks the flow wrote and the code
    assert res.not_verified == f"{files}: the last test run failed"


def test_an_unverified_build_says_no_test_ran(tmp_path):
    ws = _ws(tmp_path)
    m = Streaming(script=[block("def test_x():\n    assert True\n"), block("def add(a, b):\n    return a + b\n")],
                  seen=[])
    res = F.solve(TASK, ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "unverified"
    assert res.verified == "nothing: no test run"
    assert res.not_verified == "calc.py: no test run after the last change"
    assert res.to_json()["not_verified"] == res.not_verified
