"""E-221 / I-41: the 192K estimate for qwen3.5:9b (formula: ~12.5 GB) was above the 256K measurement (12.0 GB),
and the start used the model's maximum context whatever memory was free."""
from types import SimpleNamespace

from app import config, fit, main
from app.core import roles as R

BEST = fit.best_context  # the real one: conftest stubs it for every other test


def test_estimates_follow_the_measured_points():
    est = {c: fit.estimate("qwen3.5:9b", c, file_gb=6.1, free_vram_gb=7.0) for c in fit.SIZES}
    totals = [est[c][0] for c in sorted(est)]
    assert totals == sorted(totals)                                   # more context never needs less
    assert est[196_608][0] < est[262_144][0] == 12.0 and est[196_608][2] == "from measured"
    assert all(e[1] <= e[0] for e in est.values())                    # the GPU part is never more than the whole
    assert fit.estimate("mimo-v2.6:9b", 65_536, file_gb=6.1, free_vram_gb=7.0)[2] == "estimate"  # no points: formula


def _machine(monkeypatch, free_ram):
    monkeypatch.setattr("app.remote.active", lambda: None)
    monkeypatch.setattr(config, "get_gpu_memory_info", lambda: SimpleNamespace(free_gib=7.0))
    monkeypatch.setattr(config, "get_local_model_inventory", lambda: [SimpleNamespace(name="qwen3.5:9b", size_gib=6.1)])
    monkeypatch.setattr(config, "get_available_system_memory_gib", lambda: free_ram)
    monkeypatch.setattr(fit, "_ollama_ps", lambda base_url: [])


def test_the_largest_comfortable_context_else_the_largest_that_fits(monkeypatch):
    _machine(monkeypatch, 11.0)
    assert BEST("qwen3.5:9b", 262_144)[0] == 262_144     # 6.8 GB needed, 4.2 left: comfortable
    _machine(monkeypatch, 8.0)
    size, f = BEST("qwen3.5:9b", 262_144)
    assert size == 131_072 and f.verdict == "ok"                       # 256K and 192K leave under 3 GB
    _machine(monkeypatch, 4.1)                                         # live 2026-12-06
    size, f = BEST("qwen3.5:9b", 262_144)
    assert size == 131_072 and f.verdict == "tight"
    _machine(monkeypatch, 1.0)
    assert BEST("qwen3.5:9b", 262_144) is None             # nothing fits: the line warns, as before


def test_the_start_uses_it_only_when_you_chose_no_context(monkeypatch):
    monkeypatch.setattr(config, "get_model_facts", lambda m: {"context": 262_144})
    monkeypatch.setattr(config, "load_context_choice", lambda m: 0)
    got = (131_072, fit.Fit("ok", "qwen3.5:9b", 131_072, 4.0, 5.5, 8.0, 4.0))
    cfg: dict = {}
    note = main._fit_context(cfg, "qwen3.5:9b", 262_144, best=lambda m, c, **k: got)
    assert "context 128K (not 256K)" in note and R.context_for("qwen3.5:9b", cfg) == 131_072
    assert R.context_for("qwen3.5:4b", cfg) == 262_144                # another model: its own maximum
    assert main._fit_context({"num_ctx": 65_536}, "qwen3.5:9b", 65_536, best=lambda *a, **k: got) == ""
    assert main._fit_context({"remote": "kaggle"}, "qwen3.5:9b", 262_144, best=lambda *a, **k: got) == ""
    monkeypatch.setattr(config, "load_context_choice", lambda m: 262_144)   # your /context choice is kept
    assert main._fit_context({}, "qwen3.5:9b", 262_144, best=lambda *a, **k: got) == ""
