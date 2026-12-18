"""D-111 W3: the Fix workflow, the fix memory and work branches."""
import json
import subprocess
import time

from app.core import fix_memory as FM
from app.core import fix_workflow as FW
from app.core import handoff_note as HN
from app.core import loop as L
from app.core import tools as T
from app.core import workbranch as WB

TB = '''Traceback (most recent call last):
  File "C:/proj/main.py", line 9, in <module>
    main()
  File "C:/proj/inventory.py", line 12, in load_rows
    qty = row["quantity"]
KeyError: 'quantity'
'''


# ── fix memory ────────────────────────────────────────────────────────────────

def test_signature_reads_error_message_and_function():
    sig = FM.signature(TB)
    assert (sig.error, sig.function) == ("KeyError", "load_rows")
    assert sig.message == "'…'"
    assert FM.signature("all good") is None


def test_same_error_other_value_matches_and_newest_first(tmp_path):
    a = FM.signature(TB)
    FM.remember(tmp_path, a, cause="header says Qty", fix="read either name", guard="test_qty")
    time.sleep(0.01)
    FM.remember(tmp_path, a, cause="second", fix="newer")
    b = FM.signature(TB.replace("'quantity'", "'price'"))
    got = FM.match(tmp_path, b)
    assert [r["cause"] for r in got] == ["second", "header says Qty"]
    assert "fixed by: read either name" in FM.hint(got)


def test_at_most_three_and_failed_fixes_say_so(tmp_path):
    sig = FM.signature(TB)
    for i in range(4):
        FM.remember(tmp_path, sig, cause=f"c{i}", fix=f"f{i}", worked=(i != 3))
    got = FM.match(tmp_path, sig)
    assert len(got) == 3
    assert "tried, did not work: f3" in FM.hint(got)


def test_a_hint_unused_three_times_goes_stale(tmp_path):
    sig = FM.signature(TB)
    FM.remember(tmp_path, sig, cause="c", fix="f")
    for _ in range(3):
        FM.mark_shown(tmp_path, FM.match(tmp_path, sig), used=False)
    assert FM.match(tmp_path, sig) == []


def test_lessons_wait_for_review_and_remind_at_five():
    for i in range(5):
        FM.propose_lesson(f"lesson {i}", evidence="run x")
    assert len(FM.pending_lessons()) == 5 and "5 lessons wait" in FM.reminder()
    assert FM.review_lesson(0, "approved")
    assert [r["lesson"] for r in FM.approved_lessons()] == ["lesson 0"]
    assert FM.reminder() == ""


# ── work branches ─────────────────────────────────────────────────────────────

def _repo(tmp_path):
    def g(*a):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True, timeout=30)
    g("init", "-q", "-b", "main")
    g("config", "user.email", "t@t")
    g("config", "user.name", "t")
    (tmp_path / "a.py").write_text("x = 1\n")
    g("add", "-A")
    g("commit", "-q", "-m", "first")
    return tmp_path


def _branch(root):
    return WB.current(root)


def test_no_git_gives_no_branch(tmp_path):
    assert WB.start(tmp_path, "fix", "x") is None
    assert "no work branch" in WB.finish(tmp_path, None, "keep")


def test_keep_merges_the_fix_and_deletes_the_branch(tmp_path):
    root = _repo(tmp_path)
    wb = WB.start(root, "fix", "KeyError load_rows")
    assert wb.name.startswith("codemitra/fix-keyerror-load-rows") and _branch(root) == wb.name
    (root / "a.py").write_text("x = 2\n")
    assert WB.commit(root, wb, ["a.py"], "Fix")
    assert "kept: 1 commit" in WB.finish(root, wb, "keep")
    assert _branch(root) == "main" and (root / "a.py").read_text() == "x = 2\n"


def test_squash_makes_one_commit_and_drop_restores(tmp_path):
    root = _repo(tmp_path)
    wb = WB.start(root, "change", "two tasks")
    for i in (2, 3):
        (root / "a.py").write_text(f"x = {i}\n")
        WB.commit(root, wb, ["a.py"], f"task {i}")
    assert "squashed" in WB.finish(root, wb, "squash")
    log = subprocess.run(["git", "log", "--oneline"], cwd=root, capture_output=True, text=True, timeout=30).stdout
    assert len(log.splitlines()) == 2
    wb = WB.start(root, "fix", "bad idea")
    (root / "a.py").write_text("x = 99\n")
    WB.commit(root, wb, ["a.py"], "bad")
    assert "dropped" in WB.finish(root, wb, "drop")
    assert (root / "a.py").read_text() == "x = 3\n" and _branch(root) == "main"


# ── the Fix workflow around the debug flow ────────────────────────────────────

def _ws(root):
    return T.Workspace(root=root, journal=[])


def test_cancel_at_the_plan_changes_nothing(tmp_path):
    called = []
    out = FW.run(TB, _ws(tmp_path), None, ask=lambda q, d, *o: "n", say=lambda t: None,
                 record_path=tmp_path / ".codemitra" / "runs" / "fix.jsonl",
                 debug_fn=lambda *a, **k: called.append(1))
    assert out.handled and not called and out.note.status == "stopped"


def test_a_passed_fix_is_committed_remembered_and_handed_off(tmp_path):
    root = _repo(tmp_path)
    rec_path = root / ".codemitra" / "runs" / "fix.jsonl"
    seen = {}

    def debug(report, ws, llm, *, record_path, hints, **kw):
        seen["hints"] = hints
        (root / "a.py").write_text("x = 2  # fixed\nprint('v')  # codemitra-debug\n")
        L.Recorder(record_path, traces=False).write("fixed_cause", cause="header says Qty", where="a.py:load_rows")
        r = L.RunResult(status="passed", summary="Fixed", changed=["a.py"])
        r.tests = T.TestRun(passed=True, summary="3 passed", output="")
        return r, "", ""

    asked = []
    out = FW.run(TB, _ws(root), None, ask=lambda q, d, *o: asked.append(q) or d, say=lambda t: None,
                 record_path=rec_path, debug_fn=debug)
    assert out.note.status == "done" and "all tests pass (3 passed)" in out.note.checked
    assert "codemitra-debug" not in (root / "a.py").read_text()       # step 8
    assert FM.match(root, FM.signature(TB))[0]["cause"] == "header says Qty"   # step 9
    assert HN.last(root).title.startswith("KeyError in load_rows")     # step 10
    assert WB.current(root) == "main"                                   # kept (the default)
    rows = [json.loads(x) for x in rec_path.read_text().splitlines()]
    kinds = [r["kind"] for r in rows]
    assert kinds[0] == "run_start" and "run_end" in kinds and "handoff" in kinds
    assert any(r["kind"] == "answer" for r in rows)
    assert any("Enter = go" in q for q in asked)
    # the next fix of a similar error gets the past fix as a hint
    FW.run(TB, _ws(root), None, ask=lambda q, d, *o: d, say=lambda t: None, record_path=rec_path, debug_fn=debug)
    assert "header says Qty" in seen["hints"]


def test_a_fix_that_does_not_fit_hands_back_to_the_chat(tmp_path):
    root = _repo(tmp_path)
    out = FW.run(TB, _ws(root), None, ask=lambda q, d, *o: d, say=lambda t: None,
                 debug_fn=lambda *a, **k: (None, "", "the tests do not run"))
    assert not out.handled and out.why == "the tests do not run"
    assert WB.current(root) == "main"


def test_unattended_asks_nothing(tmp_path):
    def ask(q, d, *o):
        raise AssertionError("asked " + q)

    out = FW.run(TB, _ws(tmp_path), None, ask=ask, say=lambda t: None, unattended=True,
                 debug_fn=lambda *a, **k: (None, "", "no tests"))
    assert not out.handled


def test_run_command_reports_a_failure_and_passes_quietly(tmp_path):
    assert FW.run_command("python -c \"print(1)\"", tmp_path) is None
    out = FW.run_command("python -c \"raise KeyError('qty')\"", tmp_path)
    assert "KeyError" in out and "fails (exit 1)" in out
