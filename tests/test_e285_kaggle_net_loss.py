"""E-285 (W9, 2026-12-18): one failed status check while the run sat in Kaggle's queue ended `kaggle start`
("Kaggle cannot be reached"); the queued run then started with nobody following it."""
import pytest

from app import kaggle, remote
from tests.test_kaggle_queue_e135 import READY, Clock, fake_quota  # noqa: F401 - fixture
from tests.test_kaggle import FakeApi


def _flaky(real, fails):
    calls = {"n": 0}

    def status(api, ref):
        calls["n"] += 1
        if calls["n"] in fails:
            raise kaggle.KaggleError(kaggle.OFFLINE)
        return real(api, ref)
    return status


def test_a_short_network_loss_does_not_end_the_follow(monkeypatch, fake_quota):  # noqa: F811
    clock = Clock()
    api = FakeApi(READY, statuses=["QUEUED"] * 5 + ["RUNNING"])
    monkeypatch.setattr(kaggle, "run_status", _flaky(kaggle.run_status, {3, 4}))
    monkeypatch.setattr(remote, "probe", lambda url, timeout=20: ([{"name": "m"}], ""))
    state = {"ref": "someone/codemitra-gpu-server", "token": "tok", "model": "m", "url": "u"}
    data = kaggle._follow(api, state["ref"], state, 262144, 20, lambda s: None, clock.sleep, clock=clock)
    assert data["url"] == "https://new-run.trycloudflare.com/tok"


def test_a_long_network_loss_still_ends_it(monkeypatch, fake_quota):  # noqa: F811
    clock = Clock()
    api = FakeApi(READY, statuses=["QUEUED"] * 100)
    monkeypatch.setattr(kaggle, "run_status", _flaky(kaggle.run_status, set(range(2, 1000))))
    state = {"ref": "someone/codemitra-gpu-server", "token": "tok", "model": "m", "url": "u"}
    with pytest.raises(kaggle.KaggleError, match="cannot be reached"):
        kaggle._follow(api, state["ref"], state, 262144, 20, lambda s: None, clock.sleep, clock=clock)
