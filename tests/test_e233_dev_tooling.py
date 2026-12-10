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
