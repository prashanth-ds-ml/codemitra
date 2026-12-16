"""D-109 C1 (Qwen Code Q15): path-scoped project rules, given with the file's tool result once per turn."""
from langchain_core.messages import AIMessage, ToolMessage

from app.core import chat as C
from app.core import loop as L
from app.core import rules as R
from app.core import tools as T
from tests.test_chat_core import fake_hooks, tc
from tests.test_phased import Seen, _msgs


def _project(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "store.py").write_text("X = 1\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# demo\n", encoding="utf-8")
    rules = tmp_path / ".codemitra" / "rules"
    rules.mkdir(parents=True)
    (rules / "python.md").write_text("paths: app/**/*.py, tests/*.py\nUse pathlib, never os.path.\n", encoding="utf-8")
    (rules / "docs.md").write_text("---\npaths: '*.md'\n---\nWrite docs in plain English.\n", encoding="utf-8")
    (rules / "all.md").write_text("Never print secrets.\n", encoding="utf-8")
    return T.Workspace(tmp_path)


def test_rules_load_with_their_paths(tmp_path):
    _project(tmp_path)
    rules = {r.name: r for r in R.load(tmp_path)}
    assert rules["python"].globs == ("app/**/*.py", "tests/*.py") and rules["python"].text == "Use pathlib, never os.path."
    assert rules["docs"].globs == ("*.md",) and rules["all"].globs == ()
    names = lambda rel: sorted(r.name for r in R.matching(R.load(tmp_path), rel))  # noqa: E731
    assert names("app/store.py") == ["all", "python"]
    assert names("app/sub/deep.py") == ["all", "python"]
    assert names("docs/guide.md") == ["all", "docs"]          # "*.md" in any folder
    assert names("main.js") == ["all"]


def test_a_file_tool_carries_its_rules_once_per_turn(tmp_path):
    ws = _project(tmp_path)
    out, _ = L.run_tool(ws, "read_file", {"path": "app/store.py"})
    assert "project rule 'python' for app/store.py" in out and "Use pathlib" in out and "Never print secrets" in out
    again, _ = L.run_tool(ws, "edit_file", {"path": "app/store.py", "old": "X = 1", "new": "X = 2"})
    assert "project rule" not in again                          # already given this turn
    doc, _ = L.run_tool(ws, "read_file", {"path": "README.md"})
    assert "'docs'" in doc and "'python'" not in doc and "'all'" not in doc
    ws.rules_given.clear()                                        # the next turn
    assert "'python'" in L.run_tool(ws, "read_file", {"path": "app/store.py"})[0]


def test_a_failed_tool_or_a_folder_without_rules_adds_nothing(tmp_path):
    ws = _project(tmp_path)
    assert L.run_tool(ws, "read_file", {"path": "app/missing.py"})[0].startswith("✗")
    assert not ws.rules_given
    bare = T.Workspace(tmp_path / "app")
    assert "project rule" not in L.run_tool(bare, "read_file", {"path": "store.py"})[0]
    assert "No project rules" in R.listing(tmp_path / "app")
    assert "**python** (app/**/*.py, tests/*.py)" in R.listing(tmp_path)


def test_the_chat_gives_a_rule_again_in_the_next_turn(tmp_path):
    _project(tmp_path)
    m = Seen(AIMessage(content="", tool_calls=[tc("read_file", 1, path="app/store.py")]), AIMessage(content="X is 1."),
             AIMessage(content="", tool_calls=[tc("read_file", 2, path="app/store.py")]), AIMessage(content="Still 1."))
    hooks, _ = fake_hooks()
    s = C.ChatSession(workspace=tmp_path, llm=m, hooks=hooks)
    s.phased(_msgs("what is X in app/store.py?"))
    second = _msgs("and now?")
    s.phased(second)
    results = [x.content for x in second if isinstance(x, ToolMessage)]
    assert results and "project rule 'python'" in results[-1]   # cleared at the turn start, given again
