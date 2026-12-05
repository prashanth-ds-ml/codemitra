"""E-218: `/try` found no way to start 4 of the 6 apps in mitra-try: brick-breaker (brick_breaker.py),
calculator_app (gui/calculator_gui.py, html/app.py), and neon_chomp opened index.html, not its game neon_chomp.py."""
from app import main
from app.core import try_app as A
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture

GUARD = 'if __name__ == "__main__":\n    print("started")\n'


def _labels(root):
    return [s.label for s in A.entries(root)]


def test_a_script_named_after_its_folder(tmp_path):
    root = tmp_path / "brick-breaker"
    root.mkdir()
    (root / "brick_breaker.py").write_text("import sys\n\n" + GUARD, encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_game.py").write_text(GUARD, encoding="utf-8")
    assert _labels(root) == ["python brick_breaker.py"]


def test_the_python_game_comes_before_its_html_page(tmp_path):
    root = tmp_path / "neon_chomp"
    root.mkdir()
    (root / "neon_chomp.py").write_text(GUARD, encoding="utf-8")
    (root / "maze.py").write_text("def load():\n    pass\n", encoding="utf-8")      # a module, not a start
    (root / "index.html").write_text("<html></html>", encoding="utf-8")
    assert _labels(root) == ["python neon_chomp.py", "open index.html"]


def test_apps_one_folder_down(tmp_path):
    root = tmp_path / "calculator_app"
    (root / "gui").mkdir(parents=True)
    (root / "html").mkdir()
    (root / "engine.py").write_text("def evaluate(x):\n    return x\n", encoding="utf-8")
    (root / "gui" / "calculator_gui.py").write_text(GUARD, encoding="utf-8")
    (root / "html" / "app.py").write_text(GUARD, encoding="utf-8")
    (root / "html" / "backend.py").write_text("x = 1\n", encoding="utf-8")
    assert _labels(root) == ["python gui/calculator_gui.py", "python html/app.py"]


def test_many_exercise_scripts_are_not_an_app(tmp_path):
    for i in range(5):
        (tmp_path / f"problem_{i}.py").write_text(GUARD, encoding="utf-8")
    assert A.entries(tmp_path) == [] and A.entry(tmp_path) is None


def test_a_js_app_starts_with_npm_not_its_helper_scripts(tmp_path):
    (tmp_path / "package.json").write_text('{"scripts": {"dev": "vite", "start": "node x"}}', encoding="utf-8")
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "seed.py").write_text(GUARD, encoding="utf-8")
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
    assert _labels(tmp_path) == ["npm run dev", "open index.html"]


def test_two_ways_to_start_asks_once_a_session(harness, monkeypatch, capsys):  # noqa: F811
    state, ws = harness
    (ws / "gui").mkdir()
    (ws / "html").mkdir()
    (ws / "gui" / "calculator_gui.py").write_text(GUARD, encoding="utf-8")
    (ws / "html" / "app.py").write_text(GUARD, encoding="utf-8")
    asked = []

    def choose(console, q, opts, default=None):
        asked.append((q, [o[0] for o in opts]))
        return "python html/app.py"

    monkeypatch.setattr(main.ui.menu, "choose", choose)
    monkeypatch.setattr(main.sys.stdin, "isatty", lambda: True, raising=False)
    Inputs.script = ["/try", "/try", "exit"]
    main._chat()
    out = " ".join(capsys.readouterr().out.split())
    assert asked == [("This project starts more than one way. Which one?",
                      ["python gui/calculator_gui.py", "python html/app.py"])]
    assert out.count("▶ python html/app.py") == 2 and "calculator_gui" not in out.split("Which one?")[-1]
