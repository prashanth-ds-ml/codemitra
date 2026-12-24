"""The rest of the live session of 2026-12-24 (E-352..E-358, E-361): questions, needless tests, untrue "tests passed"."""
import pytest

from app.core import chat as C
from app.core import loop as L
from app.core import planner as P
from app.core import specs
from app.core import tools as T
from tests.test_d121_delete import _phased, _session, proj  # noqa: F401

LIVE_QUESTION = ("i need you to check which is the one we are working on with respect to calculator we have 2 folders i want "
                 "to make sure which one we should keep and remove")


@pytest.mark.parametrize("said,asks", [
    (LIVE_QUESTION, True),  # E-355
    ("check if the tests pass", True),
    ("can you look why the count is wrong", True),
    ("check why the count is wrong and fix it", False),
    ("look at what fails, then update the parser", False),
    ("fix the parser", False),
])
def test_a_request_to_check_is_a_question(said, asks):
    assert C.only_a_question(said) is asks


@pytest.mark.parametrize("said", [LIVE_QUESTION, "first tell me what is that we are trying to do"])
def test_a_question_never_enters_the_change_phase(proj, said):  # noqa: F811
    """E-355, E-361: the model chose make_change for both; right after a stop it went on with the deletion."""
    from langchain_core.messages import AIMessage
    from tests.test_practice_run import tc
    s, say, asked = _phased(proj, [AIMessage(content="", tool_calls=[tc("make_change", 1, what="finish the job")]),
                                   "calculator_app/ is the one in use."], [])
    say(said)
    assert s.last_phase == "look_at_code" and not asked


@pytest.mark.parametrize("runs,open_", [
    ([({"folder": "a"}, False), ({"folder": "b"}, True)], True),   # E-356: another folder's pass clears nothing
    ([({}, False), ({"path": "tests/test_x.py"}, True)], True),    # nor does one file
    ([({"folder": "a"}, False), ({"folder": "a"}, True)], False),  # fixed
    ([({"path": "tests/test_x.py"}, False), ({}, True)], False),   # all tests pass
    ([({"folder": "a", "path": "t.py"}, False), ({"folder": "a"}, True)], False),
])
def test_a_failed_run_stays_open_until_it_passes(tmp_path, runs, open_):
    s, _ = _session(tmp_path)
    for args, ok in runs:
        s._note_tests(args, ok, "1 failed")
    assert bool(s._open_fails) is open_


SPEC = """# Feature: History

## Goal
Keeps a history. You can see it.

## Criteria
- AC-1: The app keeps a history · check: `python -m pytest -q tests/test_ac1_history.py`
- AC-2: {ac2}

## Tasks

### T1: history
- Files: `tests/test_ac1_history.py`, `history.py`
- Kind: behaviour
- Criteria: AC-1, AC-2
- Do: first write the test, then the code. {do}
- Done when: `python -m pytest -q tests/test_ac1_history.py` passes
- Needs: -
"""


@pytest.mark.parametrize("ac2,do,said", [
    ("The README names it · check: `python -m pytest -q tests/test_ac2_readme.py`", "", "needs no test file"),
    ("The old one is gone · check: `python -m pytest -q old/tests/test_ac2_x.py`", "Delete `old/` with delete_file.",
     "inside old/"),  # E-353
    ("The README names it · check: you check", "Update the README too.", ""),
    ("It is saved · check: `python -m pytest -q tests/test_ac2_saved.py`", "", ""),
])
def test_no_test_file_for_documents_or_inside_what_is_deleted(ac2, do, said):
    text = SPEC.format(ac2=ac2, do=do)
    got = P.needless_tests(text, specs.parse(text))
    assert (said in got) if said else got == ""


def test_the_planner_is_told_tests_are_for_code():
    assert "Tests are for code only" in P.SPEC_PROMPT and "a test that reads the file" not in P.SPEC_PROMPT


def test_rm_as_a_script_argument_is_not_a_success(tmp_path):
    """E-352, E-358: run_script(path=test_x.py, args="rm -rf calculator/") exited 0, three times, and read as done."""
    (tmp_path / "a.py").write_text("print('ok')\n", encoding="utf-8")
    ws = T.Workspace(tmp_path, journal=[])
    out, _ = L.run_tool(ws, "run_script", {"path": "a.py", "args": "rm -rf calculator/"})
    assert out.startswith("✗ Nothing ran") and "delete_file" in out
    assert L.run_tool(ws, "run_script", {"path": "a.py", "args": "--fast"})[0].startswith("✓")


def test_a_readme_test_in_a_steps_files_is_found_too():
    """The live plan: "README describes it (you check)", and the step still wrote tests/test_ac1_readme.py."""
    text = SPEC.format(ac2="The README names it · check: you check", do="").replace(
        "`history.py`", "`history.py`, `tests/test_ac1_readme.py`")
    assert "tests/test_ac1_readme.py is a test file for a document" in P.needless_tests(text, specs.parse(text))


OFFER = ("We should keep `calculator_app/`.\n\nThe question is: **Do you want me to remove the `calculator/` folder and keep "
         "only `calculator_app/`?**")


def test_yes_to_an_offer_to_delete_is_done_by_code(proj):  # noqa: F811
    s, say, asked = _phased(proj, [OFFER, "Deleted calculator/."], ["yes"])
    say("which one should we keep?")
    say("yes")
    assert asked == ["calculator/"] and not (proj / "calculator").exists() and (proj / "calculator_app").exists()
