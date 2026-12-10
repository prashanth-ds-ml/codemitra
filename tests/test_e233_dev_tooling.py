"""E-233: scripts/health_check.py reinstalled the `codemitra` tool from this dev folder (replacing the daily install
of codemitra-stable) and looked for the tool's Python under the old `mitra` name.
E-234: tests read the user's own ~/.config/codemitra/codemitra.toml (config.load merges it as layer 1), so results
could differ between this machine and CI."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _health_check():
    spec = importlib.util.spec_from_file_location("health_check", ROOT / "scripts" / "health_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_health_check_never_reinstalls_the_tool_from_the_dev_folder(monkeypatch):
    hc = _health_check()
    calls = []
    monkeypatch.setattr(hc, "run", lambda cmd, **kw: calls.append(cmd) or (0, ""))
    ok, note = hc.step_reinstall()
    assert ok and "codemitra-stable" in note
    assert not any("install" in " ".join(map(str, c)) for c in calls)


def test_health_check_looks_for_the_codemitra_tool_folder():
    text = (ROOT / "scripts" / "health_check.py").read_text(encoding="utf-8")
    assert '/ "mitra"' not in text and '/ "codemitra"' in text


def test_tests_never_read_the_users_own_config_file():
    from app import config
    real = Path.home() / ".config" / "codemitra" / "codemitra.toml"
    assert Path(config._USER_CONFIG_FILE) != real


from app.config import _local_tag_rows as REAL_TAG_ROWS  # noqa: E402 - before conftest patches it


def test_the_model_list_comes_from_the_api_not_a_subprocess(monkeypatch):
    """E-241: `ollama list` subprocesses before the banner could hang the start on Windows."""
    import subprocess

    from app import config, remote
    monkeypatch.setattr(config, "_local_tag_rows", REAL_TAG_ROWS)  # conftest fakes it
    monkeypatch.setattr(remote, "probe", lambda url, timeout=20: ([{"name": "qwen3.5:9b", "size": 6.6e9}], ""))
    monkeypatch.setattr(remote, "active", lambda: None)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("subprocess")))
    monkeypatch.setattr(config, "get_gpu_vram_gib", lambda: 8.0)
    monkeypatch.setattr(config, "get_model_facts", lambda name: {
        "family": "qwen35", "capabilities": ("completion", "tools"), "parameters": 9_650_000_000, "context": 262_144})
    assert [m.name for m in config.get_local_model_inventory()] == ["qwen3.5:9b"]


def test_every_cli_command_is_registered():
    """Audit 2026-12-10: after the D-104 split into app/commands/ nothing checked that every command still exists."""
    import typer.main as tm

    from app import main
    names = set(tm.get_command(main.cli).commands)
    for name in ("solve", "score", "kaggle", "remote", "improve", "coach", "night", "practice", "share", "status",
                 "trace", "update", "setup", "skills", "mcp", "models", "config", "init", "logs", "dashboard",
                 "harness", "report", "test", "cases"):
        assert name in names, name


def test_a_broken_config_file_is_named_and_skipped(tmp_path, capsys):
    """Audit 2026-12-10: a malformed codemitra.toml (or a non-UTF-8 .env) crashed every command."""
    from app import config
    bad = tmp_path / "codemitra.toml"
    bad.write_text("model = \n[oops", encoding="utf-8")
    assert config._load_config_layer(bad) == {}
    assert "codemitra.toml" in capsys.readouterr().err
    env = tmp_path / ".env"
    env.write_bytes(b"OLLAMA_API_KEY=\xff\xfe\n")
    assert "OLLAMA_API_KEY" in config._load_dotenv(env)
