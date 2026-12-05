"""E-208 (live 2026-12-04/05, mitra-try, 18 turns building a calculator on be32791). The spec step wrote its
criteria tests at the workspace root (`tests/test_ac1_readme.py`, `tests/conftest.py`). A root `tests/` made
mitra-try look like ONE project, so the E-126 focus never switched on (0 focus rows in the session) and every test
run collected brick-breaker and neon_chomp together; their two `tests/test_game.py` clash ("import file mismatch"),
so all 9 runs of turns 12-18 failed on another project, and the true "24 passed" was judged a false claim."""
import json

from langchain_core.messages import AIMessage

from app import main
from app.core import loop as L
from app.core import planner as P
from app.core import tools as T
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture
from tests.test_live_20261113_b import TEST_OK, _rows, _msgs, _session
from tests.test_chat_core import tc
from tests.test_phased import Heard
from tests.test_s22_specs import SPEC, Planner


def _mitra_try(root):
    """The live layout: two game projects with clashing test names, the planner's tests at the root."""
    for proj in ("brick-breaker", "neon_chomp"):
        (root / proj / "tests").mkdir(parents=True)
        (root / proj / "tests" / "test_game.py").write_text(TEST_OK, encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "conftest.py").write_text("", encoding="utf-8")
    (root / "tests" / "test_ac1_readme.py").write_text(TEST_OK, encoding="utf-8")
    (root / "specs").mkdir()
    (root / "calculator").mkdir()
    (root / "calculator" / "engine.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    return root


# ── 1. a stray root tests/ no longer turns the folder of projects into one project ──────────────────────────────

def test_root_tests_do_not_hide_the_projects(tmp_path):
    ws = _mitra_try(tmp_path)
    assert T.is_multi_project(ws)                                     # False before the fix
    assert T.project_dir(ws, "calculator/engine.py") == "calculator"
    assert T.project_dir(ws, "tests/test_ac1_readme.py") == ""        # a shared folder is never a project
    assert T.project_dir(ws, "specs/F-001.md") == ""


def test_one_project_stays_one_project(tmp_path):
    one = tmp_path / "one"                                            # root tests + one package with its own tests
    (one / "tests").mkdir(parents=True)
    (one / "pkg" / "tests").mkdir(parents=True)
    assert not T.is_multi_project(one)
    cfg = tmp_path / "cfg"                                            # a settings file makes the root the project
    for proj in ("a", "b"):
        (cfg / proj / "tests").mkdir(parents=True)
    (cfg / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    assert not T.is_multi_project(cfg) and T.project_dir(cfg, "a/x.py") == ""


def test_a_calculator_change_runs_only_the_calculators_tests(tmp_path):
    """Live turn 18: the change was in calculator_app/, the tests that ran were every project's."""
    ws = _mitra_try(tmp_path)
    (ws / "calculator" / "tests").mkdir()
    (ws / "calculator" / "tests" / "test_engine.py").write_text(
        "from engine import add\n\ndef test_add():\n    assert add(2, 3) == 5\n", encoding="utf-8")
    (ws / "calculator" / "conftest.py").write_text("", encoding="utf-8")
    m = Heard(AIMessage(content="", tool_calls=[tc("make_change", 1, what="add")]),
              AIMessage(content="", tool_calls=[tc("read_file", 2, path="calculator/engine.py")]),
              AIMessage(content="", tool_calls=[tc("edit_file", 3, path="calculator/engine.py",
                                                   old="return a + b", new="return b + a")]),
              AIMessage(content="Changed calculator/engine.py:2; the calculator tests pass."))
    s = _session(ws, m)
    s.turn_no = 0
    s.phased(_msgs("change add in the calculator"))
    assert s.focus == "calculator"
    runs = [r for r in _rows(s) if r["kind"] == "tool" and r["name"] == "run_tests"]
    assert runs and all(r["ok"] for r in runs) and "1 passed" in runs[-1]["output"]
    assert not any("import file mismatch" in r["output"] for r in runs)


def test_a_project_run_finds_imports_from_the_workspace_root(tmp_path):
    """Live calculator_app/tests: `from calculator_app.engine import Calculator` passed from the root (24 passed)
    and failed inside the folder (No module named 'calculator_app'). Both import styles work in a project run."""
    ws = _mitra_try(tmp_path)
    (ws / "calc_app" / "tests").mkdir(parents=True)
    (ws / "calc_app" / "engine.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (ws / "calc_app" / "tests" / "test_root_style.py").write_text(
        "from calc_app.engine import add\n\ndef test_add():\n    assert add(2, 3) == 5\n", encoding="utf-8")
    (ws / "calc_app" / "tests" / "test_folder_style.py").write_text(
        "from engine import add\n\ndef test_add_too():\n    assert add(1, 1) == 2\n", encoding="utf-8")
    run = T.run_tests(T.Workspace(ws), folder="calc_app")
    assert run.passed and "2 passed" in run.summary, run.raw[-800:]


# ── 2. the spec puts its files inside one project folder ────────────────────────────────────────────────────────

CALC_SPEC = (SPEC.replace("tests/test_ac", "calculator/tests/test_ac").replace("`docs/how_it_works.md`",
                                                                               "`calculator/docs/how_it_works.md`")
             .replace("`README.md`", "`calculator/README.md`"))


def test_a_spec_at_the_root_of_a_folder_of_projects_is_a_problem(tmp_path):
    ws = _mitra_try(tmp_path)
    p = P.folder_problem(SPEC, ws)                                    # the live spec: tests/test_ac1_... at the top
    assert "not inside a project folder" in p and "tests/test_ac1_docs.py" in p
    assert P.folder_problem(CALC_SPEC, ws) == ""
    assert P.spec_folder(CALC_SPEC) == "calculator" and P.spec_folder(SPEC) == ""
    two = CALC_SPEC.replace("`calculator/README.md`", "`neon_chomp/README.md`")
    assert "2 project folders" in P.folder_problem(two, ws)
    single = tmp_path / "single"
    (single / "tests").mkdir(parents=True)
    assert P.folder_problem(SPEC, single) == ""                        # one project: the root is right


def test_the_planner_is_told_the_projects(tmp_path):
    ws = _mitra_try(tmp_path)
    pack = P.context_pack(ws, "a calculator")
    assert "## Projects" in pack and "brick-breaker/, neon_chomp/" in pack
    assert "tests/," not in pack.split("## Projects")[1].split(".")[0]  # shared folders are not listed as projects


def test_make_spec_moves_root_files_into_a_project(tmp_path):
    ws = _mitra_try(tmp_path)
    m = Planner(SPEC, CALC_SPEC)
    text, problem = P.make_spec(m, "a calculator", "pack", root=ws)
    assert problem == "" and len(m.asked) == 2 and P.spec_folder(text) == "calculator"
    assert "not inside a project folder" in m.asked[1][-1].content


# ── 3. after Go, the chat works on that folder and the full tests are that project's ────────────────────────────

def test_go_on_a_spec_focuses_the_chat_and_scopes_the_full_tests(harness, monkeypatch):  # noqa: F811
    state, ws = harness
    _mitra_try(ws)
    (ws / "codemitra.toml").write_text('architecture = "phased"\n', encoding="utf-8")
    monkeypatch.setattr(P, "make_spec", lambda llm, task, pack, **k: (CALC_SPEC, ""))
    monkeypatch.setattr(main.ui.menu, "choose", lambda *a, **k: "go")
    used = []
    monkeypatch.setattr(L, "run_plan", lambda *a, **k: used.append(k["full_test_command"])
                        or {"tasks": {}, "final_tests": "1 passed"})
    # the message does not name the folder (that would focus it already): the spec's folder must
    Inputs.script = ["build a new feature: a scientific number cruncher with a README and docs, with tests", "exit"]
    main._chat()
    assert used and set(used) == {"python -m pytest -q calculator"}
    rows = [json.loads(x) for f in (ws / ".codemitra" / "runs").glob("chat-*.jsonl")
            for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    assert any(r["kind"] == "focus" and r["folder"] == "calculator" and r["by"] == "spec" for r in rows)
