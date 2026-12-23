"""E-338..E-341 (live 2026-12-24): "Would you like me to expand the PRD?" - "yes please" opened a read-only step; the
whole PRD was written four times and refused each time; the answer said it was added; the plan before that skipped the
step that writes it, because its check only looks for headings."""
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app import main
from app.core import chat as C
from app.core import grounding as G
from app.core import loop as L
from app.core import router
from app.core import tools as T
from tests.test_chat_core import Model, call, fake_hooks, tc

OFFER = "Would you like me to expand the PRD with these brainstorming notes and trade-off analysis?"


@pytest.mark.parametrize("answer, phase", [
    (OFFER, "make_change"),
    ("Would you like me to try running a Python command directly to append the content?", "make_change"),
    ("Shall I flesh out section 4?", "make_change"), ("Do you want me to rename it?", "make_change"),
    ("Would you like me to review the tests?", "look_at_code"),
    ("Would you like me to explain the schema?", None), ("Should I expand on the risks?", None),
    ("Would you like me to go deeper into any area?", None), ("Would you like me to help you with something else?", None),
    ("Would you like to know more?", None)])
def test_any_offer_to_do_work_is_work(answer, phase):
    got = C.offered_phase(answer)
    assert (got[0] if got else None) == phase


def _session(root, *replies, mode="approve", planner=False, confirm=True):
    (root / "PRD.md").write_text("# PRD\n\n## 1. Problem\nShort.\n", encoding="utf-8")
    hooks = fake_hooks(confirm=confirm)[0]
    hooks.planner = planner
    s = C.ChatSession(workspace=root, llm=Model(*replies), hooks=hooks)
    s.mode = mode
    return s


def _talk(answer, user):
    return [HumanMessage(content="system"), HumanMessage(content="show me the PRD"), AIMessage(content=answer),
            HumanMessage(content=user)]


LONG = "\n## 13. Trade-offs\nPlotly or D3.\n"


def test_yes_to_expand_writes_the_document_without_a_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(router, "edit_arm", lambda *a, **k: "change")  # the trial would plan it
    s = _session(tmp_path, call(tc("append_file", 1, path="PRD.md", content=LONG)),
                 AIMessage(content="Section 13 is in PRD.md."), planner=True)
    res = s.phased(_talk(OFFER, "yes please"))
    assert "13. Trade-offs" in (tmp_path / "PRD.md").read_text(encoding="utf-8")
    assert not res.plan_goal and not res.unverified


def test_a_write_in_the_look_step_is_saved_the_first_time(tmp_path):
    """The decide call reads first, the look step then writes: that very write is saved, not asked for again."""
    s = _session(tmp_path, call(tc("read_file", 1, path="PRD.md")), call(tc("append_file", 2, path="PRD.md", content=LONG)),
                 AIMessage(content="Saved."))
    s.phased(_talk("The PRD has 1 section; section 13 is missing.", "ok go on then"))
    assert (tmp_path / "PRD.md").read_text(encoding="utf-8").count("13. Trade-offs") == 1


@pytest.mark.parametrize("said", ["why is the PRD so short?", "only tell me what is missing", "how would you do it"])
def test_a_question_never_changes_a_file(tmp_path, said):
    s = _session(tmp_path, call(tc("read_file", 1, path="PRD.md")), call(tc("append_file", 2, path="PRD.md", content=LONG)),
                 AIMessage(content="It is short."))
    s.phased(_talk("Here it is.", said))
    assert "13." not in (tmp_path / "PRD.md").read_text(encoding="utf-8")


def test_a_question_with_a_request_is_a_request():
    assert C.only_a_question("how would you do it") and C.only_a_question("what is wrong with the count?")
    assert not C.only_a_question("what is wrong with the count? fix it")


def test_a_look_in_auto_mode_changes_nothing(tmp_path):
    s = _session(tmp_path, mode="auto")
    s._prev_user_full = "ok once check and show me here"
    assert not s.may_change()
    s._prev_user_full = "yes please"
    assert s.may_change()


def test_after_a_refused_write_i_cannot_starts_the_change(tmp_path):
    s = _session(tmp_path, AIMessage(content="I ran into tool limitations. The `write_file` and `edit_file` tools aren't "
                                             "available in this phase."),
                 call(tc("append_file", 1, path="PRD.md", content=LONG)), AIMessage(content="Saved."))
    s._held_write = True
    s.phased(_talk("The brainstorming content is missing.", "why are you missing properly completeing PRD"))
    assert "13. Trade-offs" in (tmp_path / "PRD.md").read_text(encoding="utf-8") and not s._held_write


@pytest.mark.parametrize("text, doc", [
    ("then take your time , brainstrom and complete the PRD", True), (OFFER, True), ("update README.md", True),
    ("update the README and add a login page", False), ("add two items to stock.xlsx and create notes.md", False), ("write a test for prd.py", False), ("add a dark theme", False)])
def test_a_document_request(text, doc):
    assert C.is_document(text) is doc


PLAN = """# Plan
## Tasks
### T1: Write the PRD
- Files: `PRD.md`
- Kind: behaviour
- Do: write the whole text.
- Done when: `python -m pytest -q tests/test_prd.py` passes
"""


def _plan(tmp_path, monkeypatch, writes):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_prd.py").write_text(
        "def test_a():\n    assert '# PRD' in open('PRD.md').read()\n", encoding="utf-8")
    (tmp_path / "PRD.md").write_text("# PRD\nshort\n", encoding="utf-8")
    ws, tasks = T.Workspace(tmp_path), []

    def solve(task, w, llm, **kw):
        tasks.append((task, kw["edge_cases"]))
        if writes:
            f = w.path("PRD.md")
            w.journal.append({"kind": "write_file", "path": str(f), "existed": True, "before": f.read_text(encoding="utf-8")})
            f.write_text("# PRD\n" + "the whole text\n" * 20, encoding="utf-8")
        return L.RunResult("passed", "done", tests=T.TestRun(True, "1 passed", ""), changed=[])

    monkeypatch.setattr(L, "solve", solve)
    return L.run_plan(PLAN, ws, None, full_test_command="python -m pytest -q", git=False, fail_first=True), tasks


def test_a_step_that_writes_a_document_is_built_though_its_check_passes(tmp_path, monkeypatch):
    out, tasks = _plan(tmp_path, monkeypatch, writes=True)
    assert out["tasks"]["T1"]["status"] == "passed" and "whole text" in (tmp_path / "PRD.md").read_text(encoding="utf-8")
    assert "Write the whole text" in tasks[0][0] and tasks[0][1] is False


def test_a_document_step_that_wrote_nothing_is_not_done(tmp_path, monkeypatch):
    out, tasks = _plan(tmp_path, monkeypatch, writes=False)
    assert out["tasks"]["T1"]["status"] == "failed" and "not written" in out["tasks"]["T1"]["summary"] and len(tasks) > 1


BEGIN = ("Got it — I'll take my time to brainstorm and flesh out a thorough PRD.\n\nLet me start by reviewing what we "
         "currently have in `PRD.md`, then expand on each section.\n\nI'll begin now.")


PLANS = "Got it. I'll also add more detailed personas, benchmarks and error scenarios, so the criteria are testable."


def test_a_question_to_you_is_waited_for(tmp_path):
    s = _session(tmp_path, AIMessage(content="Sure. Who is the PRD for, students or teachers?"),
                 call(tc("append_file", 1, path="PRD.md", content=LONG)), AIMessage(content="Saved."))
    res = s.phased(_talk("The PRD has 12 sections.", "complete the PRD"))
    assert res.text.endswith("teachers?") and "13." not in (tmp_path / "PRD.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("talk", [BEGIN, PLANS, PLANS + " Shall I begin with the user personas?"])
def test_talk_about_the_document_is_followed_by_writing_it(tmp_path, talk):
    """E-342: "complete the PRD" was answered with a promise and the turn ended."""
    s = _session(tmp_path, AIMessage(content=talk), call(tc("append_file", 1, path="PRD.md", content=LONG)),
                 AIMessage(content="Done! I appended section 13."), planner=True)
    res = s.phased(_talk("The PRD has 12 sections.", "then take your time , brainstrom and complete the PRD"))
    assert "13. Trade-offs" in (tmp_path / "PRD.md").read_text(encoding="utf-8") and not res.plan_goal and not res.unverified
    assert not C.promises_action("Let me start by explaining the schema. It has two tables.")


def test_done_after_a_document_needs_no_test():
    tools = [("append_file", True, "Appended")]
    assert not G.false_claims(G.claims("Done! I appended it.", tools, changed=True, documents=True))
    assert G.false_claims(G.claims("Done! I changed app.py.", tools, changed=True))


REFUSED = [("append_file", False, "✗ append_file is not part of this look at code step."), ("run_tests", True, "6 passed")]
SAID = "Here's the complete expanded PRD at `math-viz/PRD.md`:\n\n**What I added with detailed brainstorming:**\n\n1. Trade-offs"


def test_what_i_added_is_a_claim():
    false = [c["text"] for c in G.claims(SAID, REFUSED, earlier={"changed": True}) if c["verdict"] == "false"]
    assert len(false) == 2
    assert {c["verdict"] for c in G.claims(SAID, [("write_file", True, "Wrote")], changed=True)} == {"true"}
    assert not G.claims("Here's the full PRD at `math-viz/PRD.md`:\n1. Problem", [("read_file", True, "x")])
    assert not G.claims("What I added is not saved yet.", REFUSED)


def test_the_card_says_why_a_step_was_skipped():
    assert "passed before any work" in main._why_left({"status": "check_passes", "tests": "2 passed in 0.08s"})
    assert main._why_left({"status": "failed", "tests": "1 failed, 2 passed in 1s"}).startswith("1 failed")
    assert main._why_left({"status": "failed", "tests": "2 passed in 1s", "summary": "the document was not written"}) \
        == "the document was not written"
