"""D-107: the default stays 128K; when the chat is about to compact and a bigger context fits free memory comfortably,
CodeMitra asks to grow for this session instead of summarising."""
from app import config, fit, main
from app.core import roles as R


def _fit(size, verdict="ok"):
    return fit.Fit(verdict, "qwen3.5:latest", size, 2.5, 5.2, 9.0, 6.5)


def _asked(answer, seen):
    def choose(console, question, options, default=None):
        seen.append((question, [k for k, _ in options], default))
        return answer
    return choose


def test_it_asks_and_grows_when_a_bigger_context_fits(monkeypatch):
    monkeypatch.setattr(config, "get_model_facts", lambda m: {"context": 262_144})
    seen: list = []
    cfg: dict = {}
    got = main._offer_bigger_context(cfg, "qwen3.5:latest", 131_072, best=lambda m, c, **k: (262_144, _fit(262_144)),
                                     choose=_asked("grow", seen))
    assert got == 262_144
    question, keys, default = seen[0]
    assert "128K" in question and "256K" in question and "9.0 GB free" in question
    assert keys == ["grow", "compact"] and default == "grow"


def test_a_no_compacts_and_it_does_not_ask_again(monkeypatch):
    monkeypatch.setattr(config, "get_model_facts", lambda m: {"context": 262_144})
    seen: list = []
    cfg: dict = {}
    best = lambda m, c, **k: (262_144, _fit(262_144))  # noqa: E731
    assert main._offer_bigger_context(cfg, "qwen3.5:latest", 131_072, best=best, choose=_asked("compact", seen)) == 0
    assert main._offer_bigger_context(cfg, "qwen3.5:latest", 131_072, best=best, choose=_asked("grow", seen)) == 0
    assert len(seen) == 1
    seen.clear()  # a cancelled menu (Esc) is a no too
    assert main._offer_bigger_context({}, "qwen3.5:latest", 131_072, best=best, choose=_asked(None, seen)) == 0


def test_no_question_when_nothing_bigger_fits_comfortably(monkeypatch):
    monkeypatch.setattr(config, "get_model_facts", lambda m: {"context": 262_144})
    seen: list = []
    ask = _asked("grow", seen)
    cfg: dict = {}
    for got in (None, (131_072, _fit(131_072)), (196_608, _fit(196_608, "tight"))):
        assert main._offer_bigger_context(cfg, "qwen3.5:latest", 131_072, best=lambda m, c, **k: got, choose=ask) == 0
    assert seen == [] and "_grow_asked" not in cfg  # it checks again at the next compaction

    def broken(*a, **k):
        raise OSError("nvidia-smi gone")
    assert main._offer_bigger_context(cfg, "qwen3.5:latest", 131_072, best=broken, choose=ask) == 0


def test_never_on_kaggle_with_a_fixed_size_or_at_the_maximum(monkeypatch):
    monkeypatch.setattr(config, "get_model_facts", lambda m: {"context": 262_144})
    seen: list = []
    best = lambda m, c, **k: (262_144, _fit(262_144))  # noqa: E731
    for cfg, ctx in (({"remote": "kaggle"}, 131_072), ({"num_ctx": 131_072}, 131_072), ({}, 262_144)):
        assert main._offer_bigger_context(cfg, "qwen3.5:latest", ctx, best=best, choose=_asked("grow", seen)) == 0
    assert seen == []


def test_the_grown_size_survives_a_role_switch_but_not_a_restart(monkeypatch):
    monkeypatch.setattr(config, "get_model_facts", lambda m: {"context": 262_144})
    monkeypatch.setattr(config, "load_context_choice", lambda m: 131_072)  # your /context 128k
    cfg = {"_grown_ctx": {"qwen3.5:latest": 262_144}}
    assert R.context_for("qwen3.5:latest", cfg) == 262_144
    assert R.context_for("qwen3.5:latest", {}) == 131_072              # a new start: back to the default
    assert R.context_for("qwen3.5:latest", {**cfg, "num_ctx": 65_536}) == 65_536  # codemitra.toml still wins
