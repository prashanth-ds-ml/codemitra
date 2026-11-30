"""Stage 3: the spec benchmark (bench/specbench.py): items, hidden-check hashes, scoring from the records."""
import importlib.util
import json
import sys
from pathlib import Path

from app.core import specs

# by file path: other tests put bench/ on sys.path, where `bench` is bench/bench.py
_spec = importlib.util.spec_from_file_location(
    "specbench", Path(__file__).resolve().parents[1] / "bench" / "specbench.py")
S = importlib.util.module_from_spec(_spec)
sys.modules["specbench"] = S
_spec.loader.exec_module(S)


def test_every_hidden_check_is_hashed_and_unchanged():
    assert S.hash_problems() == []


def test_a_hidden_checks_hash_is_the_same_with_windows_or_unix_line_endings(tmp_path, monkeypatch):
    """E-183: a check written on Windows (CRLF) is stored by git as LF; a fresh clone on Kaggle must still match."""
    (tmp_path / "hidden").mkdir()
    f = tmp_path / "hidden" / "c.py"
    monkeypatch.setattr(S, "SPECS", tmp_path)
    f.write_bytes(b"def test_x():\r\n    assert 1\r\n")
    crlf = S.hidden_hashes()["hidden/c.py"]
    f.write_bytes(b"def test_x():\n    assert 1\n")
    assert S.hidden_hashes()["hidden/c.py"] == crlf
    f.write_bytes(b"def test_x():\n    assert 2\n")
    assert S.hidden_hashes()["hidden/c.py"] != crlf  # a real change still shows


def test_items_every_spec_passes_the_spec_rules_and_has_its_checks():
    items = S.load_items()
    assert len(items) == 23 and len({i.id for i in items}) == 23
    for i in items:
        _, problem = specs.check(i.spec_text)
        assert problem == "", (i.id, problem)
        assert i.split in ("learn", "held_out")
        if i.kind == "project":
            assert i.hidden.is_file() and (S.SPECS / "reference" / i.id / "ref.py").is_file(), i.id
            assert (S.SPECS / "projects" / i.project).is_dir() and i.packages
    assert {i.split for i in items if i.kind == "project"} == {"learn", "held_out"}


def test_a_skill_task_becomes_a_fail_first_one_task_spec():
    by = {i.id: i for i in S.load_items()}
    t = by["skill-discount"].spec_text
    assert "write the tests in `tests/test_ac1_discount.py`" in t and "first write the test" not in t
    sp = specs.parse(t)
    assert [c.id for c in sp.criteria] == ["AC-1", "AC-2"] and sp.criteria[1].by_you
    g = by["skill-greet-cli"].spec_text
    assert "<name>" not in g and "first write the test in `tests/test_ac1_greet_cli.py` (it fails now)" in g
    assert "- Files: `tests/test_ac1_greet_cli.py`, `greet.py`" in g


def test_claimed_done_needs_every_task_and_every_checked_criterion():
    ok = {"passed_tasks": 2, "total_tasks": 2,
          "criteria": [{"status": "passed"}, {"status": "passed"}, {"status": "you"}]}
    assert S.claimed_done(ok)
    assert not S.claimed_done({**ok, "passed_tasks": 1})
    assert not S.claimed_done({**ok, "criteria": [{"status": "passed"}, {"status": "failed"}]})
    assert not S.claimed_done({}) and not S.claimed_done({"passed_tasks": 0, "total_tasks": 0})


def _rec(path, rows):
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def test_process_from_the_step_records(tmp_path):
    _rec(tmp_path / "T1.jsonl", [{"kind": "start", "model": "qwen3.5:latest"}, {"kind": "model"},
                                 {"kind": "tool", "name": "write_file", "ok": True},
                                 {"kind": "tool", "name": "run_tests", "ok": True}, {"kind": "end"}])
    p = S.process(tmp_path)
    assert p == {"started": True, "ran": True, "checked": True, "process": 1.0, "model": "qwen3.5:latest",
                 "engine": "classic", "steps": 1}  # D-086: a start row without an engine is the classic loop
    _rec(tmp_path / "T2.jsonl", [{"kind": "start"}, {"kind": "tool", "name": "run_tests"},
                                 {"kind": "tool", "name": "edit_file", "ok": True}, {"kind": "end"}])
    assert S.process(tmp_path)["checked"] is False and S.process(tmp_path)["process"] == round(2 / 3, 3)
    assert S.process(None)["process"] == 0.0


def _row(item, n, passed, claimed=False, split="learn", kind="project"):
    return {"item": item, "repeat": n, "passed": passed, "claimed": claimed, "false_done": claimed and not passed,
            "split": split, "kind": kind, "process": 1.0, "seconds": 60, "tokens": 1000}


def test_summarize_scores_each_repeat_and_finds_false_done():
    rows = [_row("a", 1, True, True), _row("b", 1, False, True, "held_out"), _row("a", 2, True),
            _row("b", 2, True, split="held_out"), _row("a", 3, True), _row("b", 3, False, split="held_out"),
            {"item": "c", "repeat": 1, "error": "setup: x"}]
    s = S.summarize(rows)
    assert s["per_repeat"] == {1: 0.5, 2: 1.0, 3: 0.5} and s["score"] == round(2 / 3, 3) and s["spread"] == 0.5
    assert s["stable"] is False and s["done_line"] is False
    assert (s["claimed"], s["false_done"], s["false_done_rate"]) == (2, 1, 0.5)
    assert s["learn"] == 1.0 and s["held_out"] == round(1 / 3, 3) and s["errors"] == 1 and s["runs"] == 6


def test_the_done_line_is_stable_at_the_bar_with_no_false_done():
    rows = [_row(x, n, x != "d", x != "d" or n == 9) for n in (1, 2, 3) for x in "abcd"]
    s = S.summarize(rows)
    assert s["score"] == 0.75 and s["spread"] == 0.0 and s["stable"] and s["false_done"] == 0 and s["done_line"]
    assert not S.summarize([r for r in rows if r["repeat"] < 3])["stable"], "two repeats are not enough"


def test_report_marks_each_repeat():
    rows = [_row("a", 1, True), {**_row("a", 2, False, True), "detail": "AssertionError: x"},
            {"item": "a", "repeat": 3, "split": "learn", "error": "setup: uv"}]
    text = S.report(rows)
    assert "✓FE" in text and "AssertionError: x" in text and "false done 1/1" in text


def test_the_run_refuses_the_real_config_home(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(S.Path, "home", classmethod(lambda cls: tmp_path))
    assert S.main(["run", "--home", str(tmp_path / ".codemitra")]) == 2
    assert "never ~/.codemitra" in capsys.readouterr().out
