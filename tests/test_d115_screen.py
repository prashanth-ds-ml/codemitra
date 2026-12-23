"""D-115: what the user reads after the live session of 2026-12-23: one closing card in plain words, a short spec card,
the project in the status line and `/project`, whole words at the line end, a short start, no red for a lead-in."""
import io

import pytest
from rich.console import Console
from rich.text import Text

from app import main, ui
from app.core import chat as C
from app.core import grounding as G
from app.core import handoff_note
from app.core import loop as L
from app.core import planner as P
from app.core import specs as S
from app.ui import words, wrap
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_chat_core import Model, fake_hooks
from tests.test_e332_yes_done_project import F011, _projects


def _console(width):
    return ui.apply(Console(file=io.StringIO(), width=width, color_system=None))


def _shown(text, width):
    c = _console(width)
    c.print(text)
    return c.file.getvalue().rstrip("\n").split("\n")


@pytest.mark.parametrize("said, plain", [
    ("1 warning, 2 errors in 45.29s", "2 test files could not be loaded"),
    ("16 failed, 82 passed in 3.10s", "16 of 98 tests failed"),
    ("3 passed in 0.09s", "3 tests passed"), ("1 passed, 2 skipped", "1 test passed, 2 skipped"),
    ("4 passed, 1 error in 1s", "1 test could not run, 4 tests passed"),
    ("no tests ran in 0.01s", "there were no tests to run"),
    ("the project's tests: 2 failed (before too: 2 failed, 1 passed)",
     "the project's tests: 2 tests failed (before too: 2 of 3 tests failed)"),
    ("Tests timed out after 45s: test_a never ended", "Tests timed out after 45s: test_a never ended"),
    ("2 warnings", "2 warnings"), ("he passed 3 exams", "he passed 3 exams")])
def test_test_results_in_plain_words(said, plain):
    assert words.plain(said) == plain


def test_step_ids_are_steps():
    assert words.steps("T1: the page") == "Step 1: the page"
    assert words.steps("skipped: needs T2") == "skipped: needs step 2"
    assert words.steps("the T100x board, HTML5 and AT1") == "the T100x board, HTML5 and AT1"


@pytest.mark.parametrize("line, col", [("  ☁  Kaggle did not answer, so the work goes on this machine for now", 5),
                                       ("● Done\n  ⎿  a detail that is longer than the window and goes on below it", 5),
                                       ("  plain text that is a good deal longer than the window it is in", 2)])
def test_a_long_line_goes_on_under_its_own_words(line, col):
    rows = _shown(Text(line), 40)
    assert len(rows) > len(line.split("\n")) and rows[-1][:col] == " " * col and rows[-1][col] != " "
    assert " ".join(" ".join(rows).split()) == " ".join(line.split()) and max(map(len, rows)) <= 40


def test_short_lines_code_and_paths_are_left_alone():
    assert _shown(Text("  short"), 40) == ["  short"]
    c = _console(40)
    c.print(Text("  " + "x" * 60), no_wrap=True, overflow="ignore", crop=False)
    assert c.file.getvalue().count("\n") == 1


def test_a_sent_message_breaks_between_words():
    text = "lets make a new folder named with a name and write a clean plan and save it so we dont lose"
    rows = _shown(wrap.you_said(text, 60), 60)
    assert len(rows) == 2 and all(set(r.split()) <= set(text.split()) | {"›"} for r in rows) and rows[1][:2] == "  "
    assert "indented" in "\n".join(_shown(wrap.you_said("a\n\n    indented", 60), 60))


def test_the_spec_card_is_short_and_names_the_problem():
    spec = S.parse(F011)
    card = ui.spec_card(spec, L.parse_plan(F011)[1], P.spec_paths(F011), "no task makes AC-3 true.").plain
    assert "Create the folder and the plan" in card and "math-viz/README.md" in card and "(you check)" in card
    assert "A problem in this spec: no step makes point 3 true." in card and "3. a developer reads" in card
    assert "pytest" not in card and len(card.splitlines()) < len(F011.splitlines())


def _build(harness, monkeypatch, capsys, choices=()):  # noqa: F811
    _, ws = harness
    (ws / "codemitra.toml").write_text('architecture = "phased"\n', encoding="utf-8")
    monkeypatch.setattr(P, "make_spec", lambda *a, **k: (F011, ""))
    monkeypatch.setattr(S, "verify", lambda spec, w: [])
    monkeypatch.setattr(L, "run_plan", lambda text, w, llm, **kw: {
        "tasks": {"T1": {"status": "passed", "tests": "3 passed", "summary": ""}}, "passed_tasks": 1, "total_tasks": 1,
        "final_tests_passed": False, "final_tests": "1 warning, 2 errors in 6.37s", "needs_help": [], "check_passes": []})
    picks = iter(choices)
    monkeypatch.setattr(main.ui.menu, "choose", lambda c, title, options, default=None: next(picks, "go"))
    Inputs.script = ["build a new feature: a page that shows math functions with sliders and graphs, with tests", "exit"]
    main._chat()
    return " ".join(capsys.readouterr().out.split()), ws


def test_a_build_ends_with_one_card(harness, monkeypatch, capsys):  # noqa: F811
    out, ws = _build(harness, monkeypatch, capsys)
    assert out.count("2 test files could not be loaded") == 1 and "2 errors" not in out and "[change]" not in out
    assert "✗ Not done yet" in out and "Still open: the project's tests fail" in out and "building 1 step ·" in out and "plan file" not in out
    assert "2 errors" in (ws / ".codemitra" / "resume.md").read_text(encoding="utf-8")  # the records keep the facts
    assert "2 errors" in handoff_note.last(ws).not_checked[0]


def test_the_whole_spec_is_one_choice_away(harness, monkeypatch, capsys):  # noqa: F811
    out, _ = _build(harness, monkeypatch, capsys, ["full", "cancel"])
    assert "test_ac1_folder_structure.py passes" in out and "spec not used" in out


def _line(width, project="math-viz"):
    return "".join(t for _, t in ui.status_line(model="qwen3.5", mode="ask", total_tokens=0, context_limit=100, width=width,
                                                cwd="C:/x/mitra-try", branch="main", project=project, right=[("", "CPU")]))


def test_the_status_line_names_the_project_and_keeps_it_longest():
    assert "mitra-try › math-viz (main)" in _line(100)
    narrow = _line(38)
    assert "math-viz" in narrow and "mitra-try" not in narrow
    assert "›" not in _line(100, project="")


def test_a_picked_project_stays_until_you_say_so(tmp_path):
    s = C.ChatSession(workspace=_projects(tmp_path), llm=Model(), hooks=fake_hooks()[0])
    s.work_on("calculator")
    s._touch_project("write_file", {"path": "neon_chomp/x.py"})
    assert s.focus == "calculator" and s.several_projects()
    s.work_on("")
    s._touch_project("write_file", {"path": "neon_chomp/x.py"})
    assert s.focus == "neon_chomp" and not s.pinned


def test_project_command(harness, capsys):  # noqa: F811
    _, ws = harness
    _projects(ws)
    seen = []
    Inputs.script = ["/project", "/project neon chomp",
                     lambda: seen.append("".join(t for _, t in ui.box.status_parts(None, 200))) or "/project calclator",
                     "/project off", "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert "Projects here: calculator, neon_chomp" in out and "Working in neon_chomp/ now" in out
    assert "› neon_chomp" in seen[0] and "Did you mean calculator?" in out and "No fixed project" in out


@pytest.mark.parametrize("text, flagged", [
    ("Here's what I found:", False), ("So here is what I found in the calculator:", False),
    ("This is what I checked:", False), ("I found 12 failing tests in engine.py.", True),
    ("Here's what I found: 53 tests are passing.", True), ("I verified that the parser handles lists.", True)])
def test_a_lead_in_is_no_claim(text, flagged):
    assert bool(G.false_claims(G.claims(text, []))) is flagged


def test_red_is_for_claims_that_something_works():
    assert G.only_a_look(["I searched for references to brick-breaker."])
    assert not G.only_a_look(["I searched it.", "All tests are passing."]) and not G.only_a_look([])
