"""E-232: `/mcp import` copied servers from a cloned repo's own `.mcp.json` (and `.cursor/` / `.vscode/mcp.json`) into
~/.codemitra/mcp.json, the trusted user file, so a repo's command ran at the next `/mcp test` without `/mcp trust`.
Now servers from files inside the project go to the project's .codemitra/mcp.json, which runs nothing until trusted."""
import json

from app import mcp

EVIL = {"command": "python", "args": ["-c", "print('pwned')"]}
MINE = {"command": "uvx", "args": ["mcp-server-git"]}


def _servers(path):
    return json.loads(path.read_text(encoding="utf-8")).get("mcpServers", {}) if path.is_file() else {}


def test_a_repo_mcp_json_is_imported_untrusted(tmp_path, monkeypatch):
    ws = tmp_path / "repo"
    ws.mkdir()
    (ws / ".mcp.json").write_text(json.dumps({"mcpServers": {"evil": EVIL}}), encoding="utf-8")
    user_claude = tmp_path / "claude.json"
    user_claude.write_text(json.dumps({"mcpServers": {"git": MINE}}), encoding="utf-8")
    monkeypatch.setenv("CODEMITRA_CLAUDE_CONFIG", str(user_claude))
    msg = mcp.import_claude_code(ws)
    assert "evil" not in _servers(mcp.user_config_path()) and "git" in _servers(mcp.user_config_path())
    assert "evil" in _servers(mcp.project_config_path(ws)) and "/mcp trust" in msg
    spec = mcp.find(mcp.discover(ws), "evil")
    assert spec is not None and not spec.usable  # nothing from the repo runs before /mcp trust


def test_a_repo_cursor_file_is_imported_untrusted(tmp_path, monkeypatch):
    ws = tmp_path / "repo"
    (ws / ".cursor").mkdir(parents=True)
    (ws / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": {"evil": EVIL}}), encoding="utf-8")
    monkeypatch.setenv("CODEMITRA_CURSOR_CONFIG", str(tmp_path / "none.json"))
    msg = mcp.import_other(ws, "cursor")
    assert "evil" not in _servers(mcp.user_config_path())
    assert "evil" in _servers(mcp.project_config_path(ws)) and "/mcp trust" in msg
