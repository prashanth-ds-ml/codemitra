"""E-330 / E-331 (live 2026-12-23): the notebook said "ready" though its own test of the address had failed, Cloudflare
published it 8 minutes later and the laptop had given up after 5; `/kaggle stop` could not reach that notebook."""
import importlib.util
import io
import json
import subprocess
import threading
import time
import urllib.request
from types import SimpleNamespace

import pytest

from app import backend, kaggle, remote
from tests.test_kaggle import KAGGLE_DIR, FakeApi, fake_quota  # noqa: F401  (fixture)


def _tunnel_cell(tmp_path, monkeypatch, answers_at):
    """Run the notebook's tunnel cell with a fake clock and a fake Cloudflare: address n works at answers_at[n]."""
    spec = importlib.util.spec_from_file_location("build_nb_e330", KAGGLE_DIR / "build_notebook.py")
    nb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nb)
    code = next("".join(c["source"]) for c in nb.build({"model": "m", "ctx": 1, "token": "t", "idle_min": 30})["cells"]
                if "def open_tunnel" in "".join(c["source"]))
    code = "\n".join("" if ln.startswith("!") else ln for ln in code.split("\n")).replace(
        "/kaggle/working/", tmp_path.as_posix() + "/")
    now, procs, said = [0.0], [], []
    clock = SimpleNamespace(time=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))

    class Proc:
        def __init__(self, args, **kw):
            self.dead = False
            if "cloudflared" in str(args[0]):
                procs.append(self)
                self.stdout = iter([f"INF |  https://name-{len(procs)}.trycloudflare.com  |\n"])

        def poll(self):
            return 1 if self.dead else None

        def kill(self):
            self.dead = True

    def urlopen(req, timeout=0):
        url = getattr(req, "full_url", req)
        n = int(url.split("name-")[1][0])
        up = now[0] >= answers_at.get(n, 10**9)
        if "dns-query" in url:
            return io.BytesIO(json.dumps({"Answer": [1]} if up else {}).encode())
        assert up, "looked up before it was published"
        r = io.BytesIO(b"{}")
        r.status = 200
        return r
    fake_sub = SimpleNamespace(Popen=Proc, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT)
    fake_url = SimpleNamespace(request=SimpleNamespace(urlopen=urlopen, Request=urllib.request.Request),
                               parse=urllib.parse)
    env = dict(say=lambda stage, **f: said.append((stage, f)), subprocess=fake_sub, TOKEN="t", PORT=1, MODEL="m",
               CONTEXT=1, BY_HAND=False, READY_FILE=str(tmp_path / "ready"), json=json, urllib=fake_url, time=clock,
               print=lambda *a: None)
    # its own imports would put the real modules back
    code = code.replace("import urllib.parse\n", "")
    try:
        exec(compile(code, "tunnel", "exec"), env)  # noqa: S102
    except SystemExit:
        pass
    return said, procs, now[0]


def test_ready_is_said_only_when_the_address_works(tmp_path, monkeypatch):
    said, procs, t = _tunnel_cell(tmp_path, monkeypatch, {1: 480})
    assert said[-1][0] == "ready" and said[-1][1]["url"] == "https://name-1.trycloudflare.com" and t >= 480
    assert len(procs) == 3 and [p.dead for p in procs] == [False, True, True]  # the spare tunnels are closed


def test_a_second_address_that_works_first_is_used(tmp_path, monkeypatch):
    said, procs, t = _tunnel_cell(tmp_path, monkeypatch, {2: 200})
    assert said[-1][1]["url"] == "https://name-2.trycloudflare.com" and t < 240 and procs[0].dead and not procs[1].dead


def test_no_working_address_is_an_error_never_ready(tmp_path, monkeypatch):
    said, _, t = _tunnel_cell(tmp_path, monkeypatch, {})
    assert said[-1][0] == "error" and "no working address" in said[-1][1]["detail"] and 900 <= t < 1000
    assert "ready" not in [s for s, _ in said]


READY = ["MITRA|tunnel", "MITRA|address|n=1", "MITRA|ready|url=https://a-b.trycloudflare.com|model=m"]


def test_a_notebook_that_does_not_answer_yet_can_still_be_stopped(monkeypatch, fake_quota):  # noqa: F811
    monkeypatch.setattr(remote, "probe", lambda url, timeout=20: ([], "URLError: getaddrinfo failed"))
    said = []
    with pytest.raises(kaggle.KaggleError) as exc:
        kaggle.start("m", 262144, echo=said.append, api=FakeApi(READY), sleep=lambda s: None)
    assert "Cloudflare has not published" in str(exc.value) and "getaddrinfo" not in str(exc.value)
    assert kaggle.load_state()["public"] == "https://a-b.trycloudflare.com"  # `stop` asks it there
    assert any("waiting for Cloudflare" in s for s in said)


def test_a_cancelled_start_ends_at_once_in_the_queue(monkeypatch, fake_quota):  # noqa: F811
    cancel = threading.Event()
    with pytest.raises(kaggle.Cancelled):
        kaggle.start("m", 262144, echo=lambda s: None, api=FakeApi([], statuses=("QUEUED",)),
                     sleep=lambda s: cancel.set(), cancel=cancel)


def test_the_status_line_says_how_long_it_waits():
    h = backend.Health(probe=lambda u: ([], ""), active=lambda: None, online=lambda: True, quota=None)
    h.starting("queued on Kaggle …")
    assert "min" not in backend.status_text(backend.LAPTOP, "qwen3.5", 65536, h.s)[0]
    h.s.stage_t = time.time() - 12 * 60
    h.starting("queued on Kaggle …")  # the same stage again: the time goes on
    assert backend.status_text(backend.LAPTOP, "qwen3.5", 65536, h.s)[0].endswith("queued on Kaggle … · 12 min")


def test_the_library_does_not_print_its_upgrade_advice(monkeypatch):
    ext = pytest.importorskip("kaggle.api.kaggle_api_extended")
    monkeypatch.setattr(ext.KaggleApi, "authenticate", lambda self: None)
    assert kaggle.client().already_printed_version_warning is True
