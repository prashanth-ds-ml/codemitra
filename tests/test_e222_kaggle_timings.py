"""E-222 / I-42: a Kaggle start downloads Ollama, the model, SearXNG and cloudflared every time and kept no timings,
so there were no numbers to decide a cache with. The notebook now stamps each stage; CodeMitra shows and keeps them."""
import json

from app import kaggle, remote
from remote.kaggle import build_notebook
from tests.test_kaggle import FakeApi
from tests.test_kaggle_queue_e135 import Clock

LOG = ["MITRA|started|model=m|context=262144|t=0", "MITRA|net|ok=True|detail=|t=4",
       "MITRA|installing|gb=1.5|t=5", "MITRA|pulling|model=m|t=95",
       "MITRA|loading|model=m|context=262144|t=255", "MITRA|loaded|model=m|gb=6|context=262144|where=GPU|t=290",
       "MITRA|search|ok=True|results=9|t=300", "MITRA|tunnel|t=300",
       "MITRA|ready|url=https://run.trycloudflare.com|model=m|t=312"]


def test_the_notebook_stamps_every_stage_line():
    src = "".join("".join(c["source"]) for c in build_notebook.build({"model": "m", "ctx": 262144, "token": "t"})["cells"])
    assert 'kw.setdefault("t", round(_time.time() - T0))' in src and "T0 = _time.time()" in src


def test_stage_seconds_name_the_slow_part():
    marks = {"started": 0, "installing": 5, "pulling": 95, "loading": 255, "loaded": 290, "tunnel": 300, "ready": 312}
    got = dict(kaggle.stage_seconds(marks))
    assert got == {"set up": 5, "Ollama": 90, "model download": 160, "model load": 35, "web search wait": 10,
                   "tunnel": 12}
    assert kaggle.timing_line(30, marks).startswith("started in 5.7 min: queue 0.5 min · set up 0:05 · Ollama 1:30")


def test_a_start_shows_its_timings_and_keeps_them(monkeypatch, tmp_path):
    monkeypatch.setattr(kaggle, "_home", lambda: tmp_path)
    monkeypatch.setattr(remote, "probe", lambda url, timeout=20: ([{"name": "m"}], ""))
    clock = Clock()
    api = FakeApi(LOG, statuses=["QUEUED"] * 6 + ["RUNNING"])        # 1 min in the queue
    state = {"ref": "someone/codemitra-gpu-server", "token": "tok", "model": "m", "url": "u"}
    said = []
    kaggle._follow(api, state["ref"], state, 262144, 20, said.append, clock.sleep, clock=clock)
    line = next(s for s in said if "⏱" in s)
    assert "queue 1.0 min" in line and "model download 2:40" in line and "Ollama 1:30" in line
    rows = [json.loads(x) for x in (tmp_path / "kaggle-starts.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[0]["queue_s"] == 60 and rows[0]["stages"]["model download"] == 160
    assert kaggle.load_state()["timings"]["marks"]["ready"] == 312
    remote.clear()


def test_an_old_notebook_without_stamps_starts_as_before(monkeypatch, tmp_path):
    monkeypatch.setattr(kaggle, "_home", lambda: tmp_path)
    monkeypatch.setattr(remote, "probe", lambda url, timeout=20: ([{"name": "m"}], ""))
    clock = Clock()
    api = FakeApi([x.rsplit("|t=", 1)[0] for x in LOG], statuses=["RUNNING"])
    said = []
    data = kaggle._follow(api, "r", {"ref": "r", "token": "tok", "model": "m", "url": "u"}, 262144, 20, said.append,
                          clock.sleep, clock=clock)
    assert data["url"].endswith("/tok") and not any("⏱" in s for s in said)
    assert not (tmp_path / "kaggle-starts.jsonl").exists()
    remote.clear()
