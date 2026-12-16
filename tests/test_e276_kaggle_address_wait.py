"""E-276: `kaggle start` gave up on a ready notebook after ~30 s of retries while its new tunnel address was not yet
in this computer's DNS (live 2026-12-16: it resolved about 2 minutes later). It now waits up to 5 minutes."""
import pytest

from app import kaggle, remote
from tests.test_kaggle import FakeApi, fake_quota  # noqa: F401  (fixture)

READY = ["MITRA|loaded|model=m|gb=14.5|context=262144|where=fully on GPU",
         "MITRA|ready|url=https://a-b.trycloudflare.com|model=m"]
DNS = "URLError: <urlopen error [Errno 11001] getaddrinfo failed>"


def _probe(fails):
    calls = []

    def probe(url, timeout=20):
        calls.append(url)
        return ([], DNS) if len(calls) <= fails else ([{"name": "m"}], "")
    return probe, calls


def test_start_waits_minutes_for_a_new_address_to_resolve(monkeypatch, fake_quota):  # noqa: F811
    probe, calls = _probe(fails=9)  # 9 failed probes, 15 s apart: about 2 minutes, as live
    monkeypatch.setattr(remote, "probe", probe)
    said, slept = [], []
    data = kaggle.start("m", 262144, echo=said.append, api=FakeApi(READY), sleep=slept.append)
    assert data["url"].startswith("https://a-b.trycloudflare.com/") and remote.active()["name"] == "kaggle"
    assert len(calls) == 10 and any("new address" in s for s in said)
    remote.clear()


def test_start_still_gives_up_on_an_address_that_never_answers(monkeypatch, fake_quota):  # noqa: F811
    probe, calls = _probe(fails=10_000)
    monkeypatch.setattr(remote, "probe", probe)
    with pytest.raises(kaggle.KaggleError, match="address does not answer"):
        kaggle.start("m", 262144, echo=lambda s: None, api=FakeApi(READY), sleep=lambda s: None)
    assert len(calls) == kaggle.ADDRESS_TRIES + 1
    assert kaggle.ADDRESS_TRIES * kaggle.ADDRESS_GAP_S >= 5 * 60
