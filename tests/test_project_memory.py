"""I-41 / E-188 (live chat 2026-12-01): "lets continue our discussion on python practice problems" got "What specific
problem were we discussing last?". Project memory (.codemitra/memory.md) is read at every chat start: where the work
stands, each changed file with its last test verdict (from the record), and facts the user asked to remember."""
import json
from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from app import main
from app.core import chat as C
from app.core import project_memory as PM
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_chat_core import Model, fake_hooks, tc


class Notes:
    """The no-think model for the one "Where we are" call."""

    def __init__(self, reply):
        self.reply, self.asked = reply, []

    def invoke(self, msg):
        self.asked.append(msg)
        if isinstance(self.reply, Exception):
            raise self.reply
        return SimpleNamespace(content=self.reply)


def test_files_keep_one_line_each_with_the_newest_verdict(tmp_path):
    (tmp_path / "coding_test").mkdir()  # E-196: "tests pass" only for a file a test names
    (tmp_path / "coding_test" / "test_p6.py").write_text("from p6 import f\n", encoding="utf-8")
    PM.record_files(tmp_path, [str(tmp_path / "coding_test" / "p6.py"), str(tmp_path / "coding_test" / "t6.py")],
                    "untested")
    PM.record_files(tmp_path, [str(tmp_path / "coding_test" / "p6.py")], "tests_passed")
    files = PM.read(tmp_path)["Files"]
    assert len(files) == 2 and files[0].startswith("- `coding_test/p6.py`: tests pass")
    assert files[1].startswith("- `coding_test/t6.py`: no test covers it")
    assert "### Files" in PM.prompt_text(tmp_path) and PM.prompt_text(tmp_path / "none") == ""


def test_the_where_note_needs_a_task_line_and_a_failed_call_keeps_the_old_one(tmp_path):
    assert PM.parse_where("**Task:** practice problems 1-12\nDone: 1-8, each tested\nNext: problem 9 (Two Sum)") == [
        "Task: practice problems 1-12", "Next: problem 9 (Two Sum)"]            # E-196: "Done" never from the model
    assert PM.parse_where("Sure! Here is the note.") == [] and PM.parse_where("Task: <the overall task>") == []
    assert PM.update_where(tmp_path, Notes("Task: practice\nNext: problem 9"), "go on", "done", "changed p8.py")
    assert not PM.update_where(tmp_path, Notes(TimeoutError("slow")), "go on", "done", "")
    assert not PM.update_where(tmp_path, Notes("no labels here"), "go on", "done", "")
    assert PM.read(tmp_path)["Where we are"][:2] == ["Task: practice", "Next: problem 9"]


def test_remember_that_goes_to_the_project_or_to_me_md(tmp_path):
    assert PM.asked_to_remember("remember that we test with pytest -q") == "we test with pytest -q"
    assert PM.asked_to_remember("please remember: I use uv, never pip.") == "I use uv, never pip"
    assert PM.asked_to_remember("do you remember what we did?") == ""
    assert PM.remember(tmp_path, "we test with pytest -q", "auto").startswith("Saved to .codemitra/memory.md")
    assert PM.remember(tmp_path, "we test with pytest -q", "auto").startswith("Already")
    assert PM.remember(tmp_path, "I use uv, never pip", "auto").startswith("Saved to me.md")
    from app.core import signals
    assert "- I use uv, never pip" in signals.notes_files(tmp_path)[0].read_text(encoding="utf-8")
    assert PM.read(tmp_path)["Remembered"] == ["- we test with pytest -q"]


def test_first_start_seeds_the_files_from_the_chat_records(tmp_path):
    runs = tmp_path / ".codemitra" / "runs"
    runs.mkdir(parents=True)
    rows = [{"kind": "session"},
            {"kind": "turn_start", "turn": 5, "t": 1, "user": "plan and complete all the remaining 1 by 1"},
            {"kind": "turn_end", "turn": 5, "outcome": "tests_passed",
             "changed": [str(tmp_path / "coding_test" / "problem_06_factorial.py")]}]
    (runs / "chat-20261201.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    (tmp_path / "coding_test" / "test_p6.py").parent.mkdir()  # E-196: "tests pass" only for a file a test names
    (tmp_path / "coding_test" / "test_p6.py").write_text("from problem_06_factorial import f\n", encoding="utf-8")
    assert PM.seed_from_records(tmp_path) and not PM.seed_from_records(tmp_path)        # only once
    assert PM.read(tmp_path)["Files"][0].startswith("- `coding_test/problem_06_factorial.py`: tests pass")


def _session(tmp_path, m, notes):
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=fake_hooks()[0])
    s.keep_memory, s.memory_llm = True, (lambda: notes)
    return s


def test_a_work_turn_updates_the_memory_and_a_talk_turn_does_not(tmp_path):
    notes = Notes("Task: Python practice problems 1-12\nDone: problem 6\nNext: problem 7 (Fibonacci)")
    m = Model(AIMessage(content="", tool_calls=[tc("make_change", 1, what="problem 6")]),
              AIMessage(content="", tool_calls=[tc("write_file", 2, path="problem_06.py", content="x = 1\n")]),
              AIMessage(content="Problem 6 is written."),
              AIMessage(content="Hi! Good to see you."))
    s = _session(tmp_path, m, notes)
    s.phased([SystemMessage(content=C.PHASED_PROMPT), HumanMessage(content="solve problem 6")])
    mem = PM.read(tmp_path)
    assert mem["Where we are"][1] == "Next: problem 7 (Fibonacci)" and "problem_06.py" in mem["Files"][0]
    assert mem["Where we are"][2].startswith("Last turn: changed problem_06.py")   # E-196: from the record
    assert "changed problem_06.py" in notes.asked[0]                              # the record's facts go in
    s.phased([SystemMessage(content=C.PHASED_PROMPT), HumanMessage(content="hi there")])
    assert len(notes.asked) == 1


def test_remember_that_in_a_message_is_saved_by_code(tmp_path):
    s = _session(tmp_path, Model(AIMessage(content="Got it.")), Notes("unused"))
    s.phased([SystemMessage(content=C.PHASED_PROMPT), HumanMessage(content="remember that problem 12 can wait")])
    assert PM.read(tmp_path)["Remembered"] == ["- problem 12 can wait"]


def test_the_chat_starts_with_the_project_memory(harness, monkeypatch):  # noqa: F811
    """E-188: without the fix the first call had no memory, so 'continue' was answered with a question."""
    state, ws = harness
    PM.set_where(ws, ["Task: Python practice problems 1-12", "Next: problem 9 (Two Sum)"])
    seen = []
    real = Model.stream

    def stream(self, messages):
        seen.append(str(messages[0].content))
        return real(self, messages)

    monkeypatch.setattr(Model, "stream", stream)
    Inputs.script = ["lets continue our discussion", "exit"]
    main._chat()
    assert seen and "Next: problem 9 (Two Sum)" in seen[0]
