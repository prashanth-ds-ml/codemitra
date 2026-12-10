"""E-225 (live 2026-12-09): a run pushed on 5 Dec still showed "queued" on Kaggle four days later and never ran.
`kaggle start` (and the background start of "when-needed") followed it for 2 hours and gave up, never pushing a new
run; the give-up message said `codemitra kaggle stop` cancels it, but `stop` only reaches a running notebook's address,
so it left the queued run where it was and said nothing about it."""
import time
from datetime import datetime, timezone

import pytest

from app import kaggle, remote
from tests.test_kaggle import FakeApi

READY = ["MITRA|loaded|model=m|gb=6|context=262144|where=fully on GPU",
         "MITRA|ready|url=https://new-run.trycloudflare.com|model=m"]


@pytest.fixture
def fake_quota(monkeypatch):
    q = {"used_h": 1.0, "total_h": 30.0, "left_h": 29.0, "refresh": datetime(2026, 12, 12, tzinfo=timezone.utc)}
    monkeypatch.setattr(kaggle, "quota", lambda api: dict(q))
    monkeypatch.setattr(kaggle, "internet_known", lambda user: True)
    monkeypatch.setattr(kaggle, "granted", lambda api, ref: {"enable_internet": True})
    return q


def _state(pushed_ago_s: float) -> dict:
    return {"ref": "someone/codemitra-gpu-server", "token": "tok", "model": "m", "ctx": 262144,
            "url": "https://www.kaggle.com/code/someone/codemitra-gpu-server", "pushed": time.time() - pushed_ago_s,
            "idle_min": 30}


def test_queued_too_long_is_past_the_follow_limit():
    now = 1_000_000.0
    assert not kaggle.queued_too_long({"pushed": now - 30 * 60}, now)
    assert kaggle.queued_too_long({"pushed": now - (kaggle.QUEUE_MAX_MIN + 1) * 60}, now)
    assert not kaggle.queued_too_long({}, now)  # an old state file without the push time: follow as before


def test_start_replaces_a_run_queued_for_days(monkeypatch, fake_quota):
    kaggle.save_state(_state(4 * 86400))
    api = FakeApi(READY, statuses=["QUEUED", "RUNNING"])  # the old run's status, then the new run's
    monkeypatch.setattr(remote, "probe", lambda url, timeout=20: ([{"name": "m"}], ""))
    said = []
    data = kaggle.start("m", echo=said.append, api=api, sleep=lambda s: None)
    assert len(api.pushed) == 1  # a new run, not 2 hours following the dead one
    assert any("never left Kaggle's queue" in s and "starting a new one" in s for s in said)
    assert not any("following it" in s for s in said)
    assert data["url"].startswith("https://new-run.trycloudflare.com/")
    remote.clear()


def test_start_still_follows_a_run_queued_a_short_while(monkeypatch, fake_quota):
    kaggle.save_state(_state(10 * 60))
    api = FakeApi(READY, statuses=["QUEUED", "RUNNING"])
    monkeypatch.setattr(remote, "probe", lambda url, timeout=20: ([{"name": "m"}], ""))
    said = []
    kaggle.start("m", echo=said.append, api=api, sleep=lambda s: None)
    assert api.pushed == [] and any("following it" in s for s in said)
    remote.clear()


def test_stop_says_it_cannot_cancel_a_queued_run(fake_quota):
    remote.clear()
    kaggle.save_state(_state(4 * 86400))
    said = []
    kaggle.stop(echo=said.append, api=FakeApi([], statuses=["QUEUED"]), sleep=lambda s: None)
    line = next(s for s in said if "still in Kaggle's queue" in s)
    assert "cannot cancel" in line and "codemitra-gpu-server" in line


def test_the_give_up_message_no_longer_promises_stop_cancels():
    class Clock:
        t = 0.0

        def __call__(self):
            return self.t

        def sleep(self, s):
            self.t += s

    clock = Clock()
    state = {"ref": "r", "token": "t", "url": "https://www.kaggle.com/code/someone/codemitra-gpu-server"}
    with pytest.raises(kaggle.KaggleError) as exc:
        kaggle._follow(FakeApi([], statuses=["QUEUED"]), "r", state, 262144, 20, lambda s: None, clock.sleep,
                       queue_min=5, clock=clock)
    assert "stop` cancels" not in str(exc.value) and "codemitra-gpu-server" in str(exc.value)


def test_status_says_how_long_a_dead_run_has_been_queued(monkeypatch, fake_quota):
    remote.clear()
    kaggle.save_state(_state(4 * 86400))
    monkeypatch.setattr(kaggle, "checklist", lambda api=None, probe=False: [])
    monkeypatch.setattr(kaggle, "render", lambda steps: [])
    said = []
    kaggle.status(echo=said.append, api=FakeApi([], statuses=["QUEUED"]))
    assert any("queued since" in s and "4 d ago" in s and "never started" in s for s in said)
