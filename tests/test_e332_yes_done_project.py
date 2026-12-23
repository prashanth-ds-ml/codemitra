"""E-332 .. E-335 (live 2026-12-23, mitra-try, F-010 .. F-013): "yes" to "Phase 1 of the math visualization app" built
neon_chomp; four builds said "done" next to "2 errors"; each build's last test run opened another project's game
window; a spec CodeMitra knew was wrong was offered with "Go" first."""
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app import main
from app.core import chat as C
from app.core import handoff_note
from app.core import loop as L
from app.core import planner as P
from app.core import router
from app.core import specs as S
from app.core import tools as T
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_chat_core import Model, fake_hooks
from tests.test_s22_specs import Planner

OFFER = "We only touch math-viz/.\n\nShould I proceed with Phase 1 of the math visualization app now?"
F011 = """# Feature: Math Visualization Web App Phase 1 Setup

## Goal
A folder with the plan.

## Criteria
- AC-1: `README.md` lists the four phases · check: `python -m pytest -q tests/test_ac1_folder_structure.py`
- AC-2: `math-viz/requirements.txt` exists · check: `python -m pytest -q tests/test_ac2_requirements.py`
- AC-3: a developer reads `README.md` and finds the phases clear · check: manual review of `math-viz/README.md`

## Needs
- none

## Tasks

### T1: Create the folder and the plan
- Files: `math-viz/README.md`, `tests/test_ac1_folder_structure.py`, `tests/test_ac2_requirements.py`
- Kind: behaviour
- Criteria: AC-1, AC-2
- Do: first write the tests, then the files.
- Done when: `python -m pytest -q tests/test_ac1_folder_structure.py` passes
- Needs: -
"""


def _projects(root):
    """mitra-try: two projects, an old feature's test at the top, and a test file that acts when it is loaded."""
    for name in ("calculator", "neon_chomp"):
        (root / name / "tests").mkdir(parents=True)
        (root / name / "tests" / f"test_{name}.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (root / "neon_chomp" / "test_movement.py").write_text(
        "import pathlib\npathlib.Path(__file__).with_name('window_opened').write_text('')\n", encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_ac2_requirements.py").write_text("def test_old():\n    assert True\n", encoding="utf-8")
    return root


# ── E-332: a yes is a yes to what was offered ───────────────────────────────────────────────────────────────────

def test_the_planner_gets_the_offer_and_the_project():
    talk = [HumanMessage(content="i want to see how tanh behaves"), AIMessage(content="Phase 1: sliders and a graph"),
            HumanMessage(content="Save it\n\nBuild what we discussed just before. What you said: old text"),
            AIMessage(content=OFFER)]
    offer = C.offered_phase(OFFER)[1]
    task = P.with_discussion("yes", talk, folder="math-viz", offer=offer)
    assert task.splitlines()[0] == "Proceed with Phase 1 of the math visualization app"  # the title everywhere
    assert "`math-viz/`" in task and "Phase 1: sliders" in task and "do not plan it again" in task
    assert "old text" not in task  # an earlier task's own discussion is not carried on


def test_a_yes_in_the_chat_plans_the_offer(harness, monkeypatch):  # noqa: F811
    _, ws = harness
    (ws / "codemitra.toml").write_text('architecture = "phased"\n', encoding="utf-8")
    monkeypatch.setattr(router, "edit_arm", lambda *a, **k: "change")

    def llm(model, temperature=0.2, *, base_url=None, num_ctx=None, **kw):
        m = Model(AIMessage(content=OFFER), *[AIMessage(content=f"answer {i}") for i in range(9)])
        m.base_url, m.model = base_url, model
        return m

    made = []
    monkeypatch.setattr(main, "get_local_llm", llm)
    monkeypatch.setattr(P, "make_spec", lambda llm, task, pack, **k: made.append(task) or (F011, ""))
    monkeypatch.setattr(main.ui.menu, "choose", lambda *a, **k: "cancel")
    Inputs.script = ["can you make sure that we dont use or open movement test", "yes", "exit"]
    main._chat()
    assert made and made[-1].startswith("Proceed with Phase 1 of the math visualization app")


def test_the_planner_is_not_shown_the_finished_plan_as_the_work(tmp_path):
    """With the real qwen3.5 the right project was planned, but its plan document a second time: the last plan and the
    old spec were in front of it."""
    (tmp_path / ".codemitra").mkdir()
    (tmp_path / ".codemitra" / "resume.md").write_text("# Plan: x\n- T1 create the plan document\n", encoding="utf-8")
    (tmp_path / "specs").mkdir()
    (tmp_path / "specs" / "F-013-math-visualization-app-phase-1.md").write_text("# Feature F-013: old\n", encoding="utf-8")
    task = P.with_discussion("yes", [AIMessage(content=OFFER)], offer=C.offered_phase(OFFER)[1])
    pack = P.context_pack(tmp_path, task)
    assert "create the plan document" not in pack and "Outline of specs/F-013" not in pack
    assert "create the plan document" in P.context_pack(tmp_path, "add a dark theme")


def test_a_new_project_leaves_the_last_one(tmp_path):
    s = C.ChatSession(workspace=_projects(tmp_path), llm=Model(AIMessage(content="ok"), AIMessage(content="ok")),
                      hooks=fake_hooks()[0])
    s.focus = "calculator"
    s.turn([HumanMessage(content="how do we only stick to this new project")])
    assert s.focus == "calculator"
    s.turn([HumanMessage(content="ok lets work on a new project")])
    assert s.focus == ""


# ── E-333: done only when the tests and the criteria hold ───────────────────────────────────────────────────────

@pytest.mark.parametrize("final, passed, before, not_met, said, only_old", [
    ("3 passed", True, None, [], 0, False),
    ("no tests ran in 0.01s", False, None, [], 0, False),
    ("1 warning, 2 errors in 45.29s", False, None, [], 1, False),
    ("2 failed", False, {"passed": True, "summary": "9 passed"}, [], 1, False),
    ("2 failed", False, {"passed": False, "summary": "2 failed, 7 passed"}, [], 1, True),
    ("2 failed", False, {"passed": False, "summary": "2 failed, 7 passed"}, ["AC-3"], 2, False),
    ("3 passed", True, None, ["AC-3"], 1, False),
    ("2 failed", False, {"passed": False, "summary": "no tests ran in 0.01s"}, [], 1, False)])
def test_what_keeps_a_build_from_being_done(final, passed, before, not_met, said, only_old):
    problems, old = P.end_problems(final, passed, before, not_met)
    assert len(problems) == said and old is only_old


def _build(harness, monkeypatch, **out):  # noqa: F811
    _, ws = harness
    (ws / "codemitra.toml").write_text('architecture = "phased"\n', encoding="utf-8")
    monkeypatch.setattr(P, "make_spec", lambda *a, **k: (F011, ""))
    monkeypatch.setattr(S, "verify", lambda spec, w: [
        {"id": c.id, "text": c.text, "check": c.check, "status": "you" if c.by_you else out.get("ac", "passed"),
         "summary": ""} for c in spec.criteria])
    monkeypatch.setattr(L, "run_plan", lambda text, w, llm, **kw: {
        "tasks": {"T1": {"status": "passed", "tests": "3 passed", "summary": ""}}, "passed_tasks": 1, "total_tasks": 1,
        "final_tests_passed": out.get("passed", False), "final_tests": out.get("final", "1 warning, 2 errors in 6.37s"),
        "tests_before": out.get("before", {}), "needs_help": [], "check_passes": []})
    monkeypatch.setattr(main.ui.menu, "choose",
                        lambda c, title, options, default=None: out.get("mine", "later") if "yours" in title else "go")
    Inputs.script = ["build a new feature: a page that shows math functions with sliders and graphs, with tests", "exit"]
    main._chat()
    return handoff_note.last(ws), (ws / ".codemitra" / "resume.md").read_text(encoding="utf-8")


def test_failing_tests_at_the_end_are_never_done(harness, monkeypatch):  # noqa: F811
    note, resume = _build(harness, monkeypatch)
    assert note.status == "failed" and "2 errors" in note.not_checked[0] and note.next != "nothing"
    assert "all tasks passed" not in resume


def test_a_criterion_that_does_not_hold_is_never_done(harness, monkeypatch):  # noqa: F811
    note, _ = _build(harness, monkeypatch, passed=True, final="3 passed", mine="no")
    assert note.status == "failed" and note.not_checked[0].startswith("not met: AC-3 (a developer reads")


def test_tests_that_failed_before_are_said_and_not_called_done(harness, monkeypatch):  # noqa: F811
    note, _ = _build(harness, monkeypatch, final="2 failed", before={"passed": False, "summary": "2 failed, 7 passed"})
    assert note.status == "not_checked" and "before this build too" in note.not_checked[0]


def test_done_says_what_is_yours_to_check(harness, monkeypatch):  # noqa: F811
    note, _ = _build(harness, monkeypatch, passed=True, final="3 passed")
    assert note.status == "done" and note.not_checked[0].startswith("yours to check: a developer reads")


@pytest.mark.parametrize("check, yours", [("you check", True), ("manual review of `a/README.md`", True),
                                          ("visual inspection", True), ("python -m pytest -q tests/test_a.py", False),
                                          ("review.py --all", False), ("grep -q x a.md", False)])
def test_a_manual_check_is_yours_not_a_command(check, yours):
    assert S.Criterion("AC-1", "x", check).by_you is yours


# ── E-334: only the spec's own project is tested ────────────────────────────────────────────────────────────────

def test_the_end_run_never_loads_another_projects_files(tmp_path):
    root = _projects(tmp_path)
    (root / "calculator_app").mkdir()
    two = "- Files: `calculator/audit.md`, `calculator_app/tests/test_x.py`\n"  # F-010: files in two folders
    cmd = P.full_tests(two, root)
    assert cmd == "python -m pytest -q calculator calculator_app"
    assert T.run_tests(T.Workspace(root), command=cmd).passed
    assert not (root / "neon_chomp" / "window_opened").exists()
    assert P.full_tests(F011, root) == ("python -m pytest -q math-viz tests/test_ac1_folder_structure.py "
                                        "tests/test_ac2_requirements.py")
    assert P.full_tests("no paths", root, focus="calculator") == "python -m pytest -q calculator"


def test_one_project_still_runs_everything(tmp_path):
    (tmp_path / "tests").mkdir()
    assert P.full_tests(F011, tmp_path) == "python -m pytest -q"


# ── E-335: a spec with a known problem ──────────────────────────────────────────────────────────────────────────

def test_code_puts_the_tests_inside_the_project(tmp_path):
    m = Planner(F011)
    text, problem = P.make_spec(m, "save the plan", "pack", root=_projects(tmp_path))
    assert problem == "" and len(m.asked) == 1  # no second model call
    assert "math-viz/tests/test_ac2_requirements.py" in text and "math-viz/math-viz" not in text
    assert P.spec_folder(text) == "math-viz"


def test_a_placeholder_copied_after_a_finished_line_is_dropped():
    done = P.extract_spec("# Feature: x\n- Do: write the page. <one or two sentences>\n- Do: <one or two sentences>\n")
    assert "write the page.\n" in done and "- Do: <one or two sentences>" in done  # an empty one stays a problem


def test_a_check_left_by_an_earlier_feature_is_a_problem(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ac2_requirements.py").write_text("", encoding="utf-8")
    assert "new file names" in P.old_checks(S.parse(F011), tmp_path)
    assert P.old_checks(S.parse(F011), tmp_path / "elsewhere") == ""


def test_a_known_problem_offers_the_fix_first(harness, monkeypatch):  # noqa: F811
    _, ws = harness
    (ws / "codemitra.toml").write_text('architecture = "phased"\n', encoding="utf-8")
    feedback, asked = [], []

    def make(llm, task, pack, *, feedback="", **k):
        said.append(feedback)
        return F011, "no task makes AC-3 true." if len(said) < 4 else ""

    said = feedback
    monkeypatch.setattr(P, "make_spec", make)

    def choose(console, title, options, default=None):
        asked.append(([o[0] for o in options], default))
        return default if default != "change" else "cancel"

    monkeypatch.setattr(main.ui.menu, "choose", choose)
    Inputs.script = ["build a new feature: a page that shows math functions with sliders and graphs, with tests", "exit"]
    main._chat()
    assert asked[0] == (["fix", "change", "full", "go", "save", "cancel"], "fix")
    assert "no task makes AC-3 true" in said[1]
    assert asked[2][1] == "change" and "fix" not in asked[2][0]  # tried twice: now it is your call
    assert not list((ws / ".codemitra" / "runs").glob("plan-*"))
