"""Shared test setup."""
import pytest


@pytest.fixture(autouse=True)
def _isolated_harness(tmp_path, monkeypatch):
    """Tests never read the user's ~/.codemitra/harness.toml (the self-improve loop writes it): default settings only."""
    monkeypatch.setenv("CODEMITRA_HARNESS", str(tmp_path / "no-harness.toml"))
    # nor write to the user's ~/.codemitra (the central store, D-041, mirrors every record written in a test)
    monkeypatch.setenv("CODEMITRA_HOME", str(tmp_path / "codemitra-home"))
    monkeypatch.setenv("CODEMITRA_NO_MIGRATE", "1")  # D-080: tests never move real folders
    monkeypatch.setenv("CODEMITRA_NO_UPDATE_CHECK", "1")  # D-084: nor ask GitHub for releases
    for old in ("MITRA_HOME", "MITRA_HARNESS"):
        monkeypatch.delenv(old, raising=False)
    # E-234: nor the user's own ~/.config/codemitra/codemitra.toml (config.load merges it as layer 1)
    from app import config
    monkeypatch.setattr(config, "_USER_CONFIG_FILE", tmp_path / "no-user-config.toml")
    # E-241: the model list comes from Ollama's HTTP API; tests never ask this machine's Ollama (they fake the CLI)
    monkeypatch.setattr(config, "_local_tag_rows", lambda: None)
    # D-113: leaving a chat never starts the real background process (it would call this machine's Ollama)
    from app.core import after_exit
    monkeypatch.setattr(after_exit, "start", lambda job: False)
    # the plan runner's RAM guard (PLAN 16) reads this machine's real free RAM; tests run with it off, and its own
    # test turns it on with a fake reading
    try:
        from app.core import plan_lc
        monkeypatch.setattr(plan_lc, "MIN_RUN_RAM_GB", 0.0)
    except ImportError:  # langgraph not installed: the classic runner has no guard
        pass
    # E-221: the start's context pick reads this machine's free RAM; chat tests start at the model's maximum, as
    # before (test_e221_context_fit keeps the real function and fakes the machine)
    from app import fit
    monkeypatch.setattr(fit, "best_context", lambda *a, **k: None)
