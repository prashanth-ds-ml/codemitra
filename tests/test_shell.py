"""Tests for app/agents/shell.py — execute, whitelist, confirm, ShellResult."""
import pytest
from app.agents import shell as shell_agent


@pytest.fixture(autouse=True)
def reset_config(tmp_path):
    """Reset shell config to a clean state before each test."""
    shell_agent.configure(
        workspace=str(tmp_path),
        stream_to_console=False,
        confirm_fn=None,
    )
    yield


# ── Whitelist ─────────────────────────────────────────────────────────────────

class TestWhitelist:
    def test_python_allowed(self, tmp_path):
        result = shell_agent.execute("python --version", cwd=str(tmp_path))
        assert result.ok
        assert result.exit_code == 0

    def test_rm_blocked(self, tmp_path):
        result = shell_agent.execute("rm -rf .", cwd=str(tmp_path))
        assert not result.ok
        assert "Permission denied" in result.output

    def test_curl_blocked(self, tmp_path):
        result = shell_agent.execute("curl https://example.com", cwd=str(tmp_path))
        assert not result.ok
        assert "Permission denied" in result.output

    def test_empty_command_blocked(self, tmp_path):
        result = shell_agent.execute("", cwd=str(tmp_path))
        assert not result.ok

    def test_pwd_builtin_works(self, tmp_path):
        result = shell_agent.execute("pwd", cwd=str(tmp_path))
        assert result.ok
        assert str(tmp_path) in result.output

    def test_tree_builtin_works(self, tmp_path):
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.py").write_text("print('hi')", encoding="utf-8")
        result = shell_agent.execute("tree", cwd=str(tmp_path))
        assert result.ok
        assert "src" in result.output

    def test_dir_builtin_works(self, tmp_path):
        (tmp_path / "app.py").write_text("print('hi')", encoding="utf-8")
        result = shell_agent.execute("dir", cwd=str(tmp_path))
        assert result.ok
        assert "app.py" in result.output

    def test_cd_builtin_updates_session_cwd(self, tmp_path):
        target = tmp_path / "src"
        target.mkdir()
        result = shell_agent.execute("cd src")
        assert result.ok
        assert result.cwd == str(target)
        assert shell_agent.get_cwd() == str(target)

    def test_cd_outside_workspace_blocked(self, tmp_path):
        result = shell_agent.execute("cd ..")
        assert not result.ok
        assert "outside the workspace" in result.output

    def test_ll_builtin_works(self, tmp_path):
        (tmp_path / "main.py").write_text("print('hi')", encoding="utf-8")
        result = shell_agent.execute("ll")
        assert result.ok
        assert "main.py" in result.output

    def test_cat_builtin_works(self, tmp_path):
        target = tmp_path / "notes.txt"
        target.write_text("hello\nworld\n", encoding="utf-8")
        result = shell_agent.execute("cat notes.txt")
        assert result.ok
        assert "hello" in result.output
        assert "world" in result.output

    def test_session_cwd_used_for_subsequent_commands(self, tmp_path):
        nested = tmp_path / "pkg"
        nested.mkdir()
        (nested / "module.py").write_text("print('hi')", encoding="utf-8")
        shell_agent.execute("cd pkg")
        result = shell_agent.execute("ls")
        assert result.ok
        assert "module.py" in result.output

    def test_read_only_mode_blocks_subprocess_commands(self, tmp_path):
        shell_agent.configure(workspace=str(tmp_path), session_mode="read-only", stream_to_console=False, confirm_fn=None)
        result = shell_agent.execute("python --version")
        assert not result.ok
        assert "disabled in `read-only` mode" in result.output

    def test_cd_into_allowed_root_succeeds(self, tmp_path):
        extra = tmp_path.parent / "shared-shell"
        extra.mkdir(exist_ok=True)
        shell_agent.configure(
            workspace=str(tmp_path),
            allowed_roots=[str(extra)],
            stream_to_console=False,
            confirm_fn=None,
        )
        result = shell_agent.execute(f"cd {extra}")
        assert result.ok
        assert result.cwd == str(extra.resolve())


# ── confirm_fn ────────────────────────────────────────────────────────────────

class TestConfirmFn:
    def test_deny_skips_execution(self, tmp_path):
        shell_agent.configure(workspace=str(tmp_path), confirm_fn=lambda cmd: None, stream_to_console=False)
        result = shell_agent.execute("python --version", cwd=str(tmp_path))
        assert result.denied is True
        assert result.exit_code == 1

    def test_approve_runs_command(self, tmp_path):
        shell_agent.configure(workspace=str(tmp_path), confirm_fn=lambda cmd: cmd, stream_to_console=False)
        result = shell_agent.execute("python --version", cwd=str(tmp_path))
        assert result.ok

    def test_confirm_fn_can_receive_command_and_cwd(self, tmp_path):
        calls = []
        shell_agent.configure(
            workspace=str(tmp_path),
            confirm_fn=lambda cmd, cwd: calls.append((cmd, cwd)) or cmd,
            stream_to_console=False,
        )
        result = shell_agent.execute("python --version", cwd=str(tmp_path))
        assert result.ok
        assert calls == [("python --version", str(tmp_path))]

    def test_no_confirm_fn_auto_runs(self, tmp_path):
        shell_agent.configure(workspace=str(tmp_path), confirm_fn=None, stream_to_console=False)
        result = shell_agent.execute("python --version", cwd=str(tmp_path))
        assert result.ok




# ── ShellResult ───────────────────────────────────────────────────────────────

class TestShellResult:
    def test_ok_true_on_exit_0(self, tmp_path):
        result = shell_agent.execute("python --version", cwd=str(tmp_path))
        assert result.ok is True

    def test_tail_returns_last_30_lines(self):
        from app.agents.shell import ShellResult
        lines = [str(i) for i in range(100)]
        r = ShellResult(command="x", cwd=".", exit_code=0, output_lines=lines)
        tail_lines = r.tail.splitlines()
        assert len(tail_lines) == 30
        assert tail_lines[-1] == "99"

    def test_to_llm_summary_contains_exit_code(self):
        from app.agents.shell import ShellResult
        r = ShellResult(command="pytest", cwd=".", exit_code=1, output_lines=["FAILED"])
        summary = r.to_llm_summary()
        assert "Exit code: 1" in summary
        assert "FAILED" in summary

    def test_to_llm_summary_ok_status(self):
        from app.agents.shell import ShellResult
        r = ShellResult(command="pytest", cwd=".", exit_code=0, output_lines=["passed"])
        assert "[OK]" in r.to_llm_summary()

    def test_to_llm_summary_failed_status(self):
        from app.agents.shell import ShellResult
        r = ShellResult(command="pytest", cwd=".", exit_code=1, output_lines=["error"])
        assert "[FAILED]" in r.to_llm_summary()

    def test_denied_result(self):
        from app.agents.shell import ShellResult
        r = ShellResult(command="x", cwd=".", exit_code=1, output_lines=["Skipped"], denied=True)
        assert not r.ok
        assert "[DENIED]" in r.to_llm_summary()


# ── render() ─────────────────────────────────────────────────────────────────

class TestRender:
    def test_render_ok_panel(self):
        from app.agents.shell import ShellResult
        r = ShellResult(command="python --version", cwd=".", exit_code=0, output_lines=["Python 3.13.0"])
        out = _text_of(shell_agent.render(r))
        assert "● Bash python --version" in out and "done · 1 line of output" in out

    def test_render_failed_panel(self):
        from app.agents.shell import ShellResult
        r = ShellResult(command="pytest", cwd=".", exit_code=1, output_lines=["FAILED"])
        assert "failed · exit 1" in _text_of(shell_agent.render(r))

    def test_render_timeout_panel(self):
        from app.agents.shell import ShellResult
        r = ShellResult(command="sleep 999", cwd=".", exit_code=1, output_lines=[], timed_out=True)
        panel = shell_agent.render(r)
        assert panel is not None


# ── Commands the user typed (`! <command>`, E-014) ───────────────────────────

class TestTypedByUser:
    def test_user_typed_mkdir_runs_in_the_users_shell(self, tmp_path):
        result = shell_agent.execute("mkdir snake_game", cwd=str(tmp_path), typed_by_user=True)

        assert result.ok, result.output_lines
        assert (tmp_path / "snake_game").is_dir()

    def test_same_command_from_the_model_is_still_blocked(self, tmp_path):
        result = shell_agent.execute("mkdir snake_game", cwd=str(tmp_path))

        assert not result.ok
        assert "Permission denied" in "\n".join(result.output_lines)
        assert not (tmp_path / "snake_game").exists()

    def test_user_typed_command_skips_the_confirm_step(self, tmp_path):
        asked = []
        shell_agent.configure(workspace=str(tmp_path), stream_to_console=False,
                              confirm_fn=lambda *a, **k: asked.append(a) or None)

        result = shell_agent.execute("python --version", cwd=str(tmp_path), typed_by_user=True)

        assert result.ok and asked == []

    def test_user_typed_command_still_stays_inside_the_workspace(self, tmp_path):
        outside = tmp_path.parent

        result = shell_agent.execute("python --version", cwd=str(outside), typed_by_user=True)

        assert not result.ok

    def test_user_typed_command_still_times_out(self, tmp_path):
        result = shell_agent.execute('python -c "import time; time.sleep(10)"', cwd=str(tmp_path),
                                     timeout=1, typed_by_user=True)

        assert not result.ok


def _text_of(renderable) -> str:
    from rich.console import Console
    from app import ui
    c = ui.apply(Console(record=True, width=100, color_system=None))
    c.print(renderable)
    return c.export_text()
