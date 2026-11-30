"""E-169: a caller that hangs up (Cloudflare 524, then a retry) left its generation running on Kaggle; dozens queued and
new requests waited 30-55 min. The proxy now closes the upstream connection, so Ollama stops. E-170: the idle stop
counted a long request as idle (last_request was touched only at the start) and ended the session mid-run."""
import importlib.util
import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

KAGGLE = Path(__file__).resolve().parents[1] / "remote" / "kaggle"


class SlowOllama(BaseHTTPRequestHandler):
    """Answers after `silent` s; records whether the proxy hung up on it first."""
    protocol_version = "HTTP/1.1"
    silent = 3.0
    hung_up: list = []
    answered: list = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        t0 = time.time()
        while time.time() - t0 < self.silent:
            time.sleep(0.05)
            try:  # like Ollama: a closed request context stops the generation
                self.connection.setblocking(False)
                if self.connection.recv(1, socket.MSG_PEEK) == b"":
                    SlowOllama.hung_up.append(time.time() - t0)
                    return
            except BlockingIOError:
                pass
            except OSError:
                SlowOllama.hung_up.append(time.time() - t0)
                return
            finally:
                self.connection.setblocking(True)
        body = json.dumps({"message": {"role": "assistant", "content": "ok"}, "done": True}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        SlowOllama.answered.append(time.time() - t0)


@pytest.fixture
def stack(tmp_path):
    spec = importlib.util.spec_from_file_location("kaggle_proxy_e169", KAGGLE / "proxy.py")
    proxy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(proxy)
    proxy.WATCH_S, proxy.BUSY_TOUCH_S, proxy.KEEPALIVE_S = 0.1, 0.2, 0.3
    SlowOllama.hung_up, SlowOllama.answered = [], []
    servers = [ThreadingHTTPServer(("127.0.0.1", 0), SlowOllama)]
    servers.append(proxy.serve("tok", 0, f"127.0.0.1:{servers[0].server_address[1]}", state_dir=str(tmp_path)))
    for srv in servers:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield servers[1].server_address[1], tmp_path
    for srv in servers:
        srv.shutdown()


def _post(port, payload: dict, wait: float):
    """A raw client that sends a chat request, waits `wait` s, then hangs up (as Cloudflare does at ~100 s)."""
    body = json.dumps(payload).encode()
    s = socket.create_connection(("127.0.0.1", port))
    s.sendall(b"POST /tok/api/chat HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nContent-Length: "
              + str(len(body)).encode() + b"\r\n\r\n" + body)
    time.sleep(wait)
    s.close()


@pytest.mark.parametrize("stream", [False, True])
def test_a_caller_that_hangs_up_stops_the_generation(stack, stream):
    port, _ = stack
    _post(port, {"model": "m", "messages": [], "stream": stream}, wait=0.5)
    time.sleep(1.5)
    assert SlowOllama.hung_up and SlowOllama.hung_up[0] < 2.0, "the proxy must close the upstream request"
    assert not SlowOllama.answered


def test_a_long_request_keeps_the_session_in_use(stack):
    import httpx
    port, state = stack
    SlowOllama.silent = 1.5
    try:
        t0 = time.time()
        r = httpx.post(f"http://127.0.0.1:{port}/tok/api/chat", json={"model": "m", "messages": [], "stream": False},
                       timeout=10)
        assert r.status_code == 200 and r.json()["message"]["content"] == "ok"
        touched = os.path.getmtime(state / "last_request")
        assert touched - t0 >= 0.8, "last_request must be touched while the request runs, not only at its start"
    finally:
        SlowOllama.silent = 3.0
