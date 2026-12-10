from app.agents import filesystem


def test_filesystem_keeps_only_the_git_tools_the_commands_use():
    """Audit 2026-12-10 (Batch 5): the chat's tools live in app/core/tools.py; filesystem.py's write, delete, move,
    venv and markdown @tools were reached only by tests and are gone. /review and the commit commands still read
    git through these two."""
    assert {tool.name for tool in filesystem._ALL_TOOLS} == {"git_status", "git_diff"}
    assert filesystem._DEFAULT_TOOLS == {"git_status", "git_diff"}
