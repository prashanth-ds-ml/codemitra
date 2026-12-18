"""D-111 W2: the handoff note every workflow ends with."""
import json
import time

import pytest

from app.core import handoff_note as HN
from app.core import loop as L


def _note(**kw):
    base = dict(workflow="fix", status="done", title="KeyError 'quantity' in load_rows",
                changed=["inventory.py", "1 commit on the fix branch"],
                checked=["15 of 15 tests pass", "new guard test test_load_rows_reads_qty"],
                not_checked=["sheets with other header names"], next="keep, squash or drop the commit")
    base.update(kw)
    return HN.Note(**base)


def test_short_is_five_lines_of_facts():
    text = HN.short(_note())
    assert text.splitlines() == [
        "[fix] done: KeyError 'quantity' in load_rows",
        "Changed: inventory.py, 1 commit on the fix branch",
        "Checked: 15 of 15 tests pass, new guard test test_load_rows_reads_qty",
        "Not checked: sheets with other header names",
        "Next: keep, squash or drop the commit",
    ]


def test_empty_parts_are_said_plainly():
    text = HN.short(_note(changed=[], checked=[], not_checked=[], next=""))
    assert "Changed: nothing" in text and "Checked: nothing" in text and "Next: nothing" in text


def test_the_models_why_is_labelled_and_only_in_full():
    n = _note(why="the sheet says Qty")
    assert "Qty" not in HN.short(n)
    assert "Why (the model's view, not checked): the sheet says Qty" in HN.full(n)


def test_unknown_status_is_refused():
    with pytest.raises(ValueError):
        _note(status="great")


def test_save_load_last_and_run_log_row(tmp_path):
    rec = L.Recorder(tmp_path / ".codemitra" / "runs" / "fix.jsonl", traces=False)
    HN.save(tmp_path, _note(title="first"), rec)
    HN.save(tmp_path, _note(title="second", facts={"traceback": "KeyError"}), rec)
    assert [n.title for n in HN.load(tmp_path)] == ["first", "second"]
    assert HN.last(tmp_path).facts == {"traceback": "KeyError"}
    rows = [json.loads(x) for x in (tmp_path / ".codemitra" / "runs" / "fix.jsonl").read_text().splitlines()]
    assert [r["kind"] for r in rows] == ["handoff", "handoff"]


def test_in_mind_keeps_last_three_fresh_notes(tmp_path):
    now = time.time()
    HN.save(tmp_path, _note(title="old", t=now - 13 * 3600))
    for i in range(4):
        HN.save(tmp_path, _note(title=f"n{i}", t=now - 60))
    block = HN.in_mind(tmp_path, now=now)
    assert "n0" not in block and "old" not in block
    assert "n1" in block and "n2" in block and "n3" in block


def test_nothing_in_mind_without_notes(tmp_path):
    assert HN.in_mind(tmp_path) == "" and HN.last(tmp_path) is None
