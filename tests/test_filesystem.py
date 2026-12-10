"""Tests for app/agents/filesystem.py — PermissionGuard, destructive confirm, tools."""
import pytest
from app.agents import filesystem


@pytest.fixture(autouse=True)
def reset_guard(tmp_path):
    """Reset filesystem guard to a clean state before each test."""
    filesystem.configure(workspace=str(tmp_path), confirm_fn=None)
    yield
    filesystem.configure(workspace=None, confirm_fn=None)


# ── PermissionGuard.check_path ────────────────────────────────────────────────

class TestCheckPath:
    def test_path_inside_workspace_allowed(self, tmp_path):
        guard = filesystem.PermissionGuard(workspace=str(tmp_path))
        assert guard.check_path(str(tmp_path / "foo.py")) is None

    def test_path_outside_workspace_denied(self, tmp_path):
        guard = filesystem.PermissionGuard(workspace=str(tmp_path))
        err = guard.check_path("/etc/passwd")
        assert err is not None
        assert "Permission denied" in err

    def test_no_workspace_denies_instead_of_allowing(self, tmp_path):
        """E-003: fail closed; without a workspace nothing keeps the model inside the project."""
        guard = filesystem.PermissionGuard(workspace=None)
        err = guard.check_path("/etc/passwd")
        assert err is not None and "no workspace is set" in err

    def test_allowed_root_permits_extra_path(self, tmp_path):
        extra = tmp_path.parent / "shared"
        extra.mkdir(exist_ok=True)
        guard = filesystem.PermissionGuard(workspace=str(tmp_path), allowed_roots=[str(extra)])
        assert guard.check_path(str(extra / "notes.txt")) is None


# ── Destructive tools in _DEFAULT_TOOLS ──────────────────────────────────────

class TestMcpTools:
    def test_the_model_is_given_no_mcp_tools(self):
        """ROADMAP 4.1 (2026-12-06): mcp_find / mcp_call were never called in 432 recorded sessions; gone."""
        assert not {"mcp_find", "mcp_call"} & filesystem._DEFAULT_TOOLS
        assert not hasattr(filesystem, "mcp_call") and not hasattr(filesystem, "mcp_find")
