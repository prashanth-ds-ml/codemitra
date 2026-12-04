"""D-096: the fix flow (app/core/fix_flow.py) and the failure capsule (tools.failures / capsule).
A small project shaped like Trip (src/ package, tests/ adding src to sys.path); scripted model replies."""
import json
import sys

from langchain_core.messages import AIMessage

from app.core import fix_flow as X
from app.core import solve_flow as F
from app.core import tools as T
from tests.test_stream_guard import Streaming

UTILS = '''def total(xs):
    return sum(xs)


def balance(paid, owed):
    return paid + owed


def pair(items):
    out = []
    for i in range(len(items) - 1):
        out.append((items[i], items[i + 2]))
    return out
'''

TESTS = '''import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from shop.utils import balance, pair, total


def test_total():
    assert total([1, 2]) == 3


def test_balance():
    got = balance(10, 4)
    assert got == 6


def test_pair():
    assert pair([1, 2, 3]) == [(1, 2), (2, 3)]
'''

GOOD_BALANCE = "def balance(paid, owed):\n    return paid - owed\n"
GOOD_PAIR = ("def pair(items):\n    out = []\n    for i in range(len(items) - 1):\n"
             "        out.append((items[i], items[i + 1]))\n    return out\n")


def _project(tmp_path, utils=UTILS):
    (tmp_path / "src" / "shop").mkdir(parents=True)
    (tmp_path / "src" / "shop" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "src" / "shop" / "utils.py").write_text(utils, encoding="utf-8")
    (tmp_path / "src" / "shop" / "cli.py").write_text("def main():\n    return 0\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_utils.py").write_text(TESTS, encoding="utf-8")
    return T.Workspace(tmp_path, test_command=f"{sys.executable} -m pytest -q -p no:cacheprovider")


def block(code):
    return AIMessage(content=f"```python\n{code}```")


def _rows(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]


# ── the capsule ────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_failing_run_becomes_a_capsule_with_the_test_the_line_and_the_frames(tmp_path):
    ws = _project(tmp_path)
    run = T.run_tests(ws)
    assert not run.passed and run.raw
    fs = {f.test_id.split("::")[-1]: f for f in T.failures(run.raw)}
    assert set(fs) == {"test_balance", "test_pair"}
    assert fs["test_balance"].test_id == "tests/test_utils.py::test_balance"
    assert fs["test_balance"].code == "assert got == 6" and "assert 14 == 6" in fs["test_balance"].errors
    pair_files = [p.replace("\\", "/") for p, _, _ in fs["test_pair"].frames]
    assert pair_files[-1].endswith("src/shop/utils.py")            # the traceback went into the code
    text = T.capsule(run.raw)
    assert "FAILED tests/test_utils.py::test_balance" in text and "E assert 14 == 6" in text
    assert "IndexError" in text and "2 failed, 1 passed" in text


def test_no_failure_sections_give_no_capsule():
    assert T.failures("3 passed in 0.1s") == [] and T.capsule("3 passed in 0.1s") == ""
    assert T.capsule("") == ""


# ── locate ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_locate_follows_the_traceback_into_the_code(tmp_path):
    ws = _project(tmp_path)
    fails = [f for f in T.failures(T.run_tests(ws).raw) if f.test_id.endswith("test_pair")]
    spots = X.locate(ws, fails)
    assert spots[0].file == "src/shop/utils.py" and spots[0].qual == "pair" and spots[0].why == "traceback"


def test_locate_finds_what_an_assertion_failure_calls(tmp_path):
    ws = _project(tmp_path)
    fails = [f for f in T.failures(T.run_tests(ws).raw) if f.test_id.endswith("test_balance")]
    spots = X.locate(ws, fails)
    assert [(s.qual, s.why) for s in spots] == [("balance", "called by the test")]  # not total, not pair
    assert "return paid + owed" in X.show(ws, spots[0])


def test_a_one_file_project_is_shown_whole(tmp_path):
    (tmp_path / "calc.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    (tmp_path / "test_calc.py").write_text("from calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n",
                                           encoding="utf-8")
    ws = T.Workspace(tmp_path, test_command=f"{sys.executable} -m pytest -q -p no:cacheprovider")
    spots = X.locate(ws, T.failures(T.run_tests(ws).raw))
    assert len(spots) == 1 and spots[0].file == "calc.py" and spots[0].name == ""


# ── applying a fix ─────────────────────────────────────────────────────────────────────────────────────────────

def test_a_fixed_function_replaces_the_one_with_its_name_and_keeps_the_rest(tmp_path):
    ws = _project(tmp_path)
    spots = X.spots_in(ws, "src/shop/utils.py")
    new, problem = X.apply_fix(ws, [s for s in spots if s.name == "balance"], GOOD_BALANCE)
    assert problem == ""
    text = new["src/shop/utils.py"]
    assert "return paid - owed" in text and "return sum(xs)" in text and "items[i + 2]" in text


def test_a_method_comes_back_at_its_indentation(tmp_path):
    ws = _project(tmp_path, utils="class Box:\n    def size(self):\n        return 1 + 1\n\n    def name(self):\n"
                                  "        return 'box'\n")
    spot = next(s for s in X.spots_in(ws, "src/shop/utils.py") if s.qual == "Box")
    new, problem = X.apply_fix(ws, [spot], "def size(self):\n    return 2\n")
    assert problem == "" and "    def size(self):\n        return 2\n" in new["src/shop/utils.py"]
    assert "return 'box'" in new["src/shop/utils.py"]


def test_a_function_that_was_not_shown_is_refused(tmp_path):
    ws = _project(tmp_path)
    spots = [s for s in X.spots_in(ws, "src/shop/utils.py") if s.name == "balance"]
    new, problem = X.apply_fix(ws, spots, "def total(xs):\n    return 0\n")
    assert new == {} and "Only the functions shown can change" in problem and "balance" in problem
    assert X.apply_fix(ws, spots, "")[1].startswith("Your reply had no")
    assert "does not parse" in X.apply_fix(ws, spots, "def balance(:\n")[1]


# ── the flow ───────────────────────────────────────────────────────────────────────────────────────────────────

def _fix_only(tmp_path, utils):
    """The project with only test_balance failing."""
    return _project(tmp_path, utils=utils.replace("items[i + 2]", "items[i + 1]"))


def test_the_fix_flow_fixes_a_bug_from_the_failing_test_and_a_fresh_run_decides(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    m = Streaming(script=[block(GOOD_BALANCE)], seen=[])
    rec = tmp_path / "r.jsonl"
    res = F.solve("test_balance fails; fix it", ws, m, record_path=rec)
    assert res.status == "passed", res.summary
    assert res.steps == 1                                           # one model call
    assert "src/shop/utils.py:balance" in res.summary and "3 passed" in res.summary
    prompt = m.seen[0]["last"]
    assert "FAILED tests/test_utils.py::test_balance" in prompt     # the capsule
    assert "def test_balance():" in prompt                          # the failing test
    assert "return paid + owed" in prompt and "return sum(xs)" not in prompt  # only the code it runs
    assert (tmp_path / "tests" / "test_utils.py").read_text(encoding="utf-8") == TESTS  # tests untouched
    rows = _rows(rec)
    assert rows[0]["flow"] == "fix"
    assert [r["spots"] for r in rows if r["kind"] == "locate"] == [["src/shop/utils.py:balance:5-6 (called by the test)"]]


def test_a_wrong_fix_is_tested_and_the_next_call_sees_the_new_failure_and_the_attempt(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    m = Streaming(script=[block("def balance(paid, owed):\n    return paid * owed\n"), block(GOOD_BALANCE)], seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed" and res.steps == 2
    second = m.seen[1]["last"]
    assert "assert 40 == 6" in second                               # the new failure
    assert "Earlier attempts that did not fix it" in second and "+    return paid * owed" in second


def test_no_change_and_a_repeat_are_refused_without_a_test_run(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    m = Streaming(script=[block("def balance(paid, owed):\n    return paid + owed\n"), block(GOOD_BALANCE)], seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed" and res.steps == 2
    assert "the same as the current code" in m.seen[1]["last"]
    ws = _fix_only(tmp_path / "again", UTILS)
    a = block("def balance(paid, owed):\n    return paid * owed\n")
    b = block("def balance(paid, owed):\n    return owed - paid\n")
    m = Streaming(script=[a, b, a, block(GOOD_BALANCE)], seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r2.jsonl")
    assert res.status == "passed" and res.steps == 4
    assert "same change as an earlier attempt" in m.seen[3]["last"]


def test_a_fix_that_breaks_the_file_is_refused_and_the_file_kept(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    m = Streaming(script=[block("def balance(paid, owed):\n    return (paid - owed\n"), block(GOOD_BALANCE)], seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed" and "not used" in m.seen[1]["last"]


def test_fixes_run_out_and_the_run_is_stuck_never_passed(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    script = [block(f"def balance(paid, owed):\n    return paid * owed + {i}\n") for i in range(X.MAX_FIXES)]
    m = Streaming(script=script, seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "stuck" and res.steps == X.MAX_FIXES
    assert "fix attempts did not pass" in res.summary and "1 failed" in res.summary


def test_the_flow_fixes_a_bug_two_frames_deep(tmp_path):
    ws = _project(tmp_path, utils=UTILS.replace("return paid + owed", "return paid - owed"))
    m = Streaming(script=[block(GOOD_PAIR)], seen=[])
    res = X.fix("fix test_pair", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed", res.summary
    assert "`pair`, lines" in m.seen[0]["last"] and "traceback" in m.seen[0]["last"]


def test_a_passing_project_does_not_go_to_the_fix_flow(tmp_path):
    ws = _project(tmp_path, utils=UTILS.replace("paid + owed", "paid - owed").replace("i + 2", "i + 1"))
    res = F.solve("add a feature", ws, Streaming(script=[], seen=[]), record_path=tmp_path / "r.jsonl")
    assert res.status == "error" and "No fixed flow fits" in res.summary   # two source files: no build flow
    direct = X.fix("x", ws, Streaming(script=[], seen=[]), record_path=tmp_path / "r2.jsonl")
    assert direct.status == "error" and "no test fails" in direct.summary
