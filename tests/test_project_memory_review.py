"""Phase 2 of the 2026-12-01 review: project memory that stays true (E-196). Each test fails without its fix."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

from app.core import project_memory as PM


class Reply:
    def __init__(self, text, wait=0.0):
        self.text, self.wait = text, wait

    def invoke(self, msg):
        time.sleep(self.wait)
        return SimpleNamespace(content=self.text)


def test_your_own_sections_and_lines_are_kept_and_read(tmp_path):
    p = PM.path(tmp_path)
    p.parent.mkdir(parents=True)
    p.write_text("# Project memory\n\nmy own line on top\n\n## Notes\n- deploy on Fridays\n- staging is broken\n\n"
                 "## Remembered\n- uses pytest\n", encoding="utf-8")
    PM.record_files(tmp_path, [str(tmp_path / "a.md")], "changed")
    PM.remember(tmp_path, "the API lives in api/", "project")
    text = p.read_text(encoding="utf-8")
    assert "## Notes\n- deploy on Fridays\n- staging is broken" in text and "my own line on top" in text
    prompt = PM.prompt_text(tmp_path)
    assert "deploy on Fridays" in prompt and "my own line on top" in prompt


def test_each_file_gets_its_own_verdict(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_calc.py").write_text("from calc import add\n", encoding="utf-8")
    PM.record_files(tmp_path, [str(tmp_path / f) for f in ("calc.py", "README.md", "other.py")], "tests_passed")
    files = "\n".join(PM.read(tmp_path)["Files"])
    assert "`calc.py`: tests pass" in files
    assert "`README.md`: changed (not code)" in files
    assert "`other.py`: no test covers it" in files


def test_done_is_never_taken_from_the_model_and_last_turn_comes_from_the_record(tmp_path):
    ok = PM.update_where(tmp_path, Reply("Task: practice 1-12\nDone: all 12 solved, every test passes\nNext: none"),
                         "do them all", "All done!", "changed p9.py; the last test run failed (1 failed)")
    where = PM.read(tmp_path)["Where we are"]
    assert ok and not any(x.startswith("Done") for x in where)
    assert "Last turn: changed p9.py; the last test run failed (1 failed)" in where
    assert "Done:" not in PM.WHERE_PROMPT.split("Task:")[-1]


def test_a_request_is_not_saved_as_a_fact():
    assert PM.asked_to_remember("note that the function fails on empty input, fix it") == ""
    assert PM.asked_to_remember("remember that x is broken, then fix it") == ""
    assert PM.asked_to_remember("remember that we deploy on Fridays") == "we deploy on Fridays"


def test_project_facts_that_start_with_my_or_here_stay_in_the_project(tmp_path):
    assert PM.remember(tmp_path, "my tests use pytest", "auto").startswith("Saved to .codemitra/memory.md")
    assert PM.remember(tmp_path, "I use pytest here", "auto").startswith("Saved to .codemitra/memory.md")


def test_a_long_memory_cuts_the_file_list_never_your_facts(tmp_path):
    PM.remember(tmp_path, "never touch the payments module", "project")
    PM.record_files(tmp_path, [str(tmp_path / f"module_{i:02d}_with_a_long_name.py") for i in range(20)], "changed")
    out = PM.prompt_text(tmp_path, max_chars=400)
    assert "never touch the payments module" in out and len(out) <= 400


def test_writers_at_the_same_time_lose_nothing(tmp_path):
    threads = [threading.Thread(target=PM.remember, args=(tmp_path, f"fact number {i}", "project"))
               for i in range(15)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(PM.read(tmp_path)["Remembered"]) == 15


def test_a_slow_memory_update_gives_up_and_keeps_the_old_note(tmp_path):
    PM.set_where(tmp_path, ["Task: old task"])
    t0 = time.monotonic()
    assert not PM.update_where(tmp_path, Reply("Task: new", wait=3), "x", "y", "z", timeout_s=0.3)
    assert time.monotonic() - t0 < 2 and PM.read(tmp_path)["Where we are"][0] == "Task: old task"


def test_notes_from_the_old_context_md_move_in_once(tmp_path):
    assert PM.adopt_context_notes(tmp_path, "## Notes\n- we ship on Mondays")
    assert not PM.adopt_context_notes(tmp_path, "## Notes\n- we ship on Mondays")
    assert "we ship on Mondays" in PM.prompt_text(tmp_path)
    assert not PM.adopt_context_notes(tmp_path / "x", None)
