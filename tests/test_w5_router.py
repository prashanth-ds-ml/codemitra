"""D-111 W5: the router's shared rules: the small-edit trial and two jobs in priority order."""
import json

from app.core import router as R


def _rows(root):
    return [json.loads(x) for x in (root / ".codemitra" / R.TRIAL_FILE).read_text().splitlines()]


def test_the_trial_alternates_and_logs_each_edit_with_its_outcome(tmp_path):
    arms = []
    for i in range(4):
        arms.append(R.edit_arm(tmp_path, i, f"edit {i}"))
        R.log_outcome(tmp_path, "tests_passed", files=1)
    assert arms == ["direct", "change", "direct", "change"]
    rows = _rows(tmp_path)
    assert all(r["outcome"] == "tests_passed" and r["trial"] for r in rows)


def test_undo_after_an_edit_counts_against_it(tmp_path):
    R.edit_arm(tmp_path)
    R.log_outcome(tmp_path, "tests_passed")
    R.mark_undone(tmp_path)
    assert _rows(tmp_path)[-1]["undone"] is True


def _done(arm_results):
    return [{"arm": a, "outcome": o, "undone": False} for a, o in arm_results]


def test_after_thirty_the_better_arm_is_kept_or_change_when_close():
    assert R.decided(_done([("direct", "tests_passed")] * 10)) == ""
    direct_better = _done([("direct", "tests_passed")] * 15 + [("change", "tests_failed")] * 15)
    assert R.decided(direct_better) == "direct"
    close = _done([("direct", "tests_passed")] * 15 + [("change", "tests_passed")] * 14 + [("change", "error")])
    assert R.decided(close) == "change"


def test_a_decided_trial_keeps_using_its_arm(tmp_path):
    p = tmp_path / ".codemitra" / R.TRIAL_FILE
    p.parent.mkdir(parents=True)
    rows = _done([("direct", "tests_passed")] * 15 + [("change", "tests_failed")] * 15)
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert {R.edit_arm(tmp_path) for _ in range(3)} == {"direct"}


def test_two_jobs_are_split_fix_first():
    assert R.jobs("add a CSV export and fix the crash on an empty file") == [
        ("fix", "fix the crash on an empty file"), ("change", "add a CSV export")]
    assert R.jobs("fix the KeyError in load_rows, then add a total row") == [
        ("fix", "fix the KeyError in load_rows"), ("change", "add a total row")]


def test_one_job_or_a_traceback_is_not_split():
    assert R.jobs("add a CSV export") == []
    assert R.jobs("add a CSV export and a PDF export") == []
    assert R.jobs("Traceback (most recent call last):\n  File x\nKeyError: 'a' and add y") == []
    assert R.jobs("what is a KeyError and how do I read it") == []
