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
    assert "assert 40 == 6" in second and "taken back" in second    # what the attempt gave, and it was undone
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
    m = Streaming(script=[a, a, block(GOOD_BALANCE)], seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r2.jsonl")
    # D-111 W3: the repeat is refused without a test run, and is the 2nd try with no progress: the flow stops
    assert res.status == "stuck" and res.steps == 2
    rows = _rows(tmp_path / "r2.jsonl")
    assert any(r.get("kind") == "fix_refused" and "same change" in r.get("problem", "") for r in rows)
    assert any(r.get("kind") == "no_progress_stop" for r in rows)
    del b


def test_a_fix_that_breaks_the_file_is_refused_and_the_file_kept(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    m = Streaming(script=[block("def balance(paid, owed):\n    return (paid - owed\n"), block(GOOD_BALANCE)], seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed" and "not used" in m.seen[1]["last"]


def test_fixes_without_progress_stop_after_two_and_the_run_is_stuck_never_passed(tmp_path):
    """D-111 W3: retries follow progress: 2 tries in a row that do not make fewer tests fail end the flow."""
    ws = _fix_only(tmp_path, UTILS)
    script = [block(f"def balance(paid, owed):\n    return paid * owed + {i}\n") for i in range(X.MAX_FIXES)]
    m = Streaming(script=script, seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "stuck" and res.steps == X.NO_PROGRESS_STOP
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


# ── the second review of D-096 (E-207) ─────────────────────────────────────────────────────────────────────────

def test_a_wrong_fix_is_taken_back_so_a_stuck_run_leaves_the_code_as_it_was(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    before = (tmp_path / "src" / "shop" / "utils.py").read_text(encoding="utf-8")
    m = Streaming(script=[block(f"def balance(paid, owed):\n    return paid * {i}\n") for i in range(2, 6)], seen=[])
    res = X.fix("fix test_balance", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "stuck"
    assert (tmp_path / "src" / "shop" / "utils.py").read_text(encoding="utf-8") == before


def test_a_fix_that_makes_fewer_tests_fail_is_kept_and_the_next_one_builds_on_it(tmp_path):
    ws = _project(tmp_path)                                         # test_balance and test_pair fail
    m = Streaming(script=[block(GOOD_BALANCE), block(GOOD_PAIR)], seen=[])
    res = X.fix("fix the failing tests", ws, m, record_path=tmp_path / "r.jsonl")
    assert res.status == "passed" and res.steps == 2


def test_a_whole_file_reply_that_drops_functions_is_refused(tmp_path):
    (tmp_path / "app.py").write_text(UTILS, encoding="utf-8")
    ws = T.Workspace(tmp_path)
    spots = [X.Spot("app.py", "", "", 1, 12, 0, "the project's only file")]
    new, problem = X.apply_fix(ws, spots, GOOD_BALANCE)
    assert not new and "total" in problem and "pair" in problem


def test_two_defs_onto_one_place_are_refused(tmp_path):
    (tmp_path / "m.py").write_text("class Trip:\n    def total(self):\n        return 1\n", encoding="utf-8")
    ws = T.Workspace(tmp_path)
    spots = [X.Spot("m.py", "Trip", "Trip", 1, 3, 0, "called by the test")]
    code = "class Trip:\n    def total(self):\n        return 2\n\n\ndef total(self):\n    return 3\n"
    new, problem = X.apply_fix(ws, spots, code)
    assert not new and "overlap" in problem


def test_an_import_in_the_reply_is_added_to_the_file(tmp_path):
    (tmp_path / "m.py").write_text('"""Doc."""\nimport os\n\n\ndef share(a, b):\n    return a // b\n', encoding="utf-8")
    ws = T.Workspace(tmp_path)
    spots = [X.Spot("m.py", "share", "share", 5, 6, 0, "traceback")]
    new, problem = X.apply_fix(ws, spots, "import math\n\ndef share(a, b):\n    return math.ceil(a / b)\n")
    assert not problem
    assert new["m.py"].splitlines()[:3] == ['"""Doc."""', "import os", "import math"]
    compile(new["m.py"], "m.py", "exec")


def test_locate_shows_one_function_per_name_and_a_traceback_method_not_its_class(tmp_path):
    big = "class Trip:\n" + "".join(f"    def m{i}(self):\n        return {i}\n\n" for i in range(150)) + \
        "    def total(self):\n        return 0\n"
    (tmp_path / "trip.py").write_text(big, encoding="utf-8")
    (tmp_path / "report.py").write_text("def total(x):\n    return x\n", encoding="utf-8")
    ws = T.Workspace(tmp_path)
    end = len(big.splitlines())
    f = T.Failure("test_t", frames=[("tests/test_t.py", 5, ""), ("trip.py", end, "AssertionError")])
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_t.py").write_text("from trip import Trip\nfrom report import total\n\n\n"
                                                  "def test_t():\n    assert Trip().total() == total(1)\n",
                                                  encoding="utf-8")
    f.frames[0] = ("tests/test_t.py", 6, "")
    spots = X.locate(ws, [f])
    assert [(s.file, s.qual) for s in spots] == [("trip.py", "Trip.total")]


def test_a_venv_in_env_is_not_project_code(tmp_path):
    (tmp_path / "env" / "Lib" / "site-packages").mkdir(parents=True)
    (tmp_path / "env" / "Lib" / "site-packages" / "lib.py").write_text("def raises():\n    pass\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    assert X.source_files(T.Workspace(tmp_path)) == ["app.py"]


def test_a_build_task_is_not_turned_into_fixing_an_old_failing_test(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    first = T.run_tests(ws)
    assert not F.asks_for_fix("add a --csv option to the report", first)
    assert F.asks_for_fix("fix the balance bug", first)
    assert F.asks_for_fix("make test_balance pass", first)


def test_a_harness_bug_is_not_blamed_on_ollama(tmp_path):
    rows = []
    rec = type("R", (), {"write": lambda self, k, **d: rows.append((k, d))})()
    assert "Ollama" in F.crash_hint(ConnectionError("refused"), rec) and not rows
    try:
        [][1]
    except IndexError as exc:
        hint = F.crash_hint(exc, rec)
    assert "CodeMitra bug" in hint and rows[0][0] == "crash" and "IndexError" in rows[0][1]["traceback"]


def test_a_parametrized_id_with_a_dot_is_found_and_captured_output_is_not_a_frame():
    raw = ("=================================== FAILURES ===================================\n"
           "_______________________________ test_split[1.5] ________________________________\n"
           "\n"
           "tests/test_s.py:4: in test_split\n"
           "E       assert 1 == 2\n"
           "----------------------------- Captured stderr call -----------------------------\n"
           "src/app.py:12: UserWarning: careful\n"
           "=========================== short test summary info ============================\n"
           "FAILED tests/test_s.py::test_split[1.5] - assert 1 == 2\n")
    f = T.failures(raw)[0]
    assert f.test_id == "tests/test_s.py::test_split[1.5]"
    assert [p for p, _, _ in f.frames] == ["tests/test_s.py"]


# ── D-104 B2: the honest end lines in the fix flow ───────────────────────────────────────────────────────────────

def test_a_passed_fix_flow_says_what_the_last_run_verified(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    res = X.fix("fix test_balance", ws, Streaming(script=[block(GOOD_BALANCE)], seen=[]), record_path=tmp_path / "r.jsonl")
    assert res.status == "passed"
    assert res.verified.startswith("tests: 3 passed") and res.verified.endswith("(run after the last edit)")
    assert res.not_verified == ""
    assert res.to_json()["verified"] == res.verified


def test_a_stuck_fix_flow_verifies_nothing_and_names_the_kept_files(tmp_path):
    ws = _project(tmp_path)                                         # test_balance and test_pair fail
    bad_pairs = [block(f"def pair(items):\n    return [{i}]\n") for i in range(X.MAX_FIXES - 1)]
    res = X.fix("fix the failing tests", ws, Streaming(script=[block(GOOD_BALANCE), *bad_pairs], seen=[]),
                record_path=tmp_path / "r.jsonl")
    assert res.status == "stuck"
    assert res.verified.startswith("nothing: the last test run failed")
    assert res.not_verified == "src/shop/utils.py: the last test run failed"   # the kept balance fix, untested to pass


def test_a_stuck_fix_flow_that_kept_nothing_has_nothing_unverified(tmp_path):
    ws = _fix_only(tmp_path, UTILS)
    script = [block(f"def balance(paid, owed):\n    return paid * owed + {i}\n") for i in range(X.MAX_FIXES)]
    res = X.fix("fix test_balance", ws, Streaming(script=script, seen=[]), record_path=tmp_path / "r.jsonl")
    assert res.status == "stuck" and res.verified.startswith("nothing: the last test run failed")
    assert res.not_verified == ""
