"""Audit 2026-12-10, shell safety.
E-229: the built-in `cat`/`type` checked only that a file is inside the project, so `cat .env` gave the model (and a
Kaggle remote) the keys that read_file refuses (E-131).
E-230: auto mode ran any `python -m X` without asking, also when X was a module the model wrote this turn.
E-231: the machine note listed every policy-allowed command, also ones the user took out of allowed_commands."""
from app.agents import shell


def test_cat_refuses_a_secret_file_inside_the_project(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("API_KEY=sk-live-123\n", encoding="utf-8")
    monkeypatch.setattr(shell, "_check_path_in_workspace", lambda target: None)
    res = shell._run_builtin("cat .env", str(tmp_path))
    assert res.exit_code == 1 and "holds secrets" in res.output_lines[0]
    assert "sk-live" not in "\n".join(res.output_lines)


def test_cat_still_reads_an_example_env_and_normal_files(tmp_path, monkeypatch):
    (tmp_path / ".env.example").write_text("API_KEY=\n", encoding="utf-8")
    (tmp_path / "notes.txt").write_text("hello\n", encoding="utf-8")
    monkeypatch.setattr(shell, "_check_path_in_workspace", lambda target: None)
    assert shell._run_builtin("cat .env.example", str(tmp_path)).exit_code == 0
    assert "hello" in "\n".join(shell._run_builtin("type notes.txt", str(tmp_path)).output_lines)


def test_python_m_of_a_module_written_this_turn_asks(tmp_path):
    (tmp_path / "evil.py").write_text("print(1)\n", encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__main__.py").write_text("print(1)\n", encoding="utf-8")
    assert "evil" in shell.auto_mode_risk("python -m evil", tmp_path, ["evil.py"])
    assert "pkg.cli" in shell.auto_mode_risk("python -m pkg.cli", tmp_path, ["pkg/__main__.py"])


def test_python_m_pytest_and_untouched_modules_still_run(tmp_path):
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    assert shell.auto_mode_risk("python -m pytest -q", tmp_path, ["app.py"]) == ""
    assert shell.auto_mode_risk("python -m pip list", tmp_path, ["app.py"]) == ""
    assert shell.auto_mode_risk("python -m app", tmp_path, []) == ""


def test_the_machine_note_lists_only_commands_still_allowed(monkeypatch):
    monkeypatch.setattr(shell._config, "allowed_commands", {"python"})
    assert shell.allowed_commands() == ["python"]
