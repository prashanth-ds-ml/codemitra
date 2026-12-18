"""D-100: the debug flow. A reported bug with no failing test is reproduced as one test (it must fail for the reported
reason), then the fix flow fixes from it and a fresh full run decides. Shaped like the live mitra-try calculator
(2026-12-05: "2π" errors pasted after "fixed" changes); scripted model replies."""
import json

import pytest
from langchain_core.messages import AIMessage

from app import main
from app.core import debug_flow as D
from app.core import tools as T
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_stream_guard import Streaming

ENGINE = '''import math


def evaluate(expr):
    expr = expr.replace("π", "pi")
    if "pi" in expr and "*" not in expr and expr != "pi":
        raise ValueError(f"cannot read {expr}")
    return eval(expr, {"__builtins__": {}}, {"pi": math.pi})
'''

TESTS = '''import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from calc.engine import evaluate


def test_add():
    assert evaluate("1+2") == 3
'''

REPRO = '''import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from calc.engine import evaluate


def test_two_pi():
    assert evaluate("2π") == 2 * math.pi
'''

PASSING = TESTS.replace("test_add", "test_add_again")
BROKEN_IMPORT = REPRO.replace("from calc.engine import evaluate", "from calc.nope import evaluate")

GOOD = '''def evaluate(expr):
    import re
    expr = expr.replace("π", "pi")
    expr = re.sub(r"(\\d)(pi)", r"\\1*\\2", expr)
    return eval(expr, {"__builtins__": {}}, {"pi": math.pi})
'''


def block(code):
    return AIMessage(content=f"```python\n{code}```")


def _project(tmp_path):
    (tmp_path / "src" / "calc").mkdir(parents=True)
    (tmp_path / "src" / "calc" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "src" / "calc" / "engine.py").write_text(ENGINE, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_engine.py").write_text(TESTS, encoding="utf-8")
    return T.Workspace(root=tmp_path, journal=[])


def _report(tmp_path):
    return ("pressing = after 2π shows this:\nException in Tkinter callback\nTraceback (most recent call last):\n"
            f'  File "{tmp_path / "src" / "calc" / "engine.py"}", line 7, in evaluate\n'
            '    raise ValueError(f"cannot read {expr}")\nValueError: cannot read 2pi')


def _rows(p):
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("text,kind,want", [
    ("Traceback (most recent call last):\n  File \"a.py\", line 3, in f\nValueError: bad", "small", True),
    ("the result is wrong for 2π", "small", True),
    ("the calculator crashes when I press =", "small", True),
    ("fix the typo in the readme", "small", False),
    ("add a dark mode", "small", False),
    ("why does it crash?", "question", False),
])
def test_which_requests_are_bug_reports(text, kind, want):
    assert D.wants(text, kind) is want


def test_a_reported_bug_is_reproduced_then_fixed_and_the_test_stays(tmp_path):
    ws = _project(tmp_path)
    m = Streaming(script=[block(REPRO), block(GOOD)], seen=[])
    rec = tmp_path / "r.jsonl"
    result, test, why = D.debug(_report(tmp_path), ws, m, record_path=rec)
    assert result is not None and result.status == "passed", (why, result and result.summary)
    assert test == "tests/test_repro_1.py" and (tmp_path / test).read_text(encoding="utf-8") == REPRO
    first = m.seen[0]["last"]
    assert "ValueError: cannot read 2pi" in first                      # your report
    assert 'raise ValueError(f"cannot read {expr}")' in first          # the code the traceback went through
    assert "from calc.engine import evaluate" in first                 # how the tests import the project
    assert T.run_tests(ws).passed                                      # the fresh run, repro included
    rows = _rows(rec)
    assert [r["ok"] for r in rows if r["kind"] == "reproduce"] == [True]
    assert any(e["path"].endswith("test_repro_1.py") for e in ws.journal)   # /undo takes the test back too


def test_a_test_that_passes_is_not_a_reproduction_and_nothing_is_left(tmp_path):
    ws = _project(tmp_path)
    m = Streaming(script=[block(PASSING), block(PASSING)], seen=[])
    result, test, why = D.debug(_report(tmp_path), ws, m, record_path=tmp_path / "r.jsonl")
    assert result is None and test == "" and "could not reproduce" in why
    assert "passes on the current code" in m.seen[1]["last"]           # the second call is told why
    assert not list((tmp_path / "tests").glob("test_repro_*.py")) and ws.journal == []
    assert (tmp_path / "src" / "calc" / "engine.py").read_text(encoding="utf-8") == ENGINE


def test_a_test_failing_for_another_reason_is_refused(tmp_path):
    ws = _project(tmp_path)
    m = Streaming(script=[block(BROKEN_IMPORT), block(REPRO), block(GOOD)], seen=[])
    result, test, _ = D.debug(_report(tmp_path), ws, m, record_path=tmp_path / "r.jsonl")
    assert "not with the reported ValueError" in m.seen[1]["last"] or "did not run" in m.seen[1]["last"]
    assert result.status == "passed" and test == "tests/test_repro_1.py"


def test_a_failing_test_goes_straight_to_the_fix_flow(tmp_path):
    ws = _project(tmp_path)
    (tmp_path / "tests" / "test_pi.py").write_text(REPRO.replace("test_two_pi", "test_pi_known"), encoding="utf-8")
    m = Streaming(script=[block(GOOD)], seen=[])
    result, test, _ = D.debug("2π fails", ws, m, record_path=tmp_path / "r.jsonl")
    assert result.status == "passed" and test == "" and len(m.seen) == 1   # no reproduce call


def test_tests_that_do_not_run_leave_it_to_the_normal_turn(tmp_path):
    ws = _project(tmp_path)
    (tmp_path / "tests" / "test_engine.py").write_text("import nothing_here_at_all\n", encoding="utf-8")
    result, _, why = D.debug(_report(tmp_path), ws, Streaming(script=[], seen=[]), record_path=tmp_path / "r.jsonl")
    assert result is None and why


def test_the_chat_sends_a_pasted_error_through_the_debug_flow(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    _project(ws)
    seen = {}

    def debug(report, w, llm, **kw):
        seen["root"] = w.root
        w.journal.append({"path": str(w.root / "src" / "calc" / "engine.py"), "before": ENGINE})
        r = D.L.RunResult(status="passed", summary="fixed src/calc/engine.py:evaluate; 2 passed",
                          changed=["src/calc/engine.py"])
        return r, "tests/test_repro_1.py", ""
    monkeypatch.setattr(D, "debug", debug)
    Inputs.script = [_report(ws), "exit"]  # D-111 W3: no terminal: the plan goes on unasked (recorded)
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert "Fix plan" in out and "[fix] done" in out
    assert "debug flow" in out and "Fixed and checked" in out and "test_repro_1.py" in out
    assert seen["root"] == ws.resolve()
