"""E-211 (live 2026-12-05): CodeMitra started without Wi-Fi crashed before the prompt. The optional Kaggle check's
quota call raised requests' ConnectionError (DNS failed for api.kaggle.com); `_timed` turned only timeouts into a
KaggleError, `readiness` caught only KaggleError, and nothing around the start caught anything. CodeMitra is
local-first: no network must mean "this machine", never a traceback."""
import socket

import pytest
import requests

from app import kaggle as K
from app import main
from tests.test_backend_chat import Inputs, harness  # noqa: F401 - the driven chat fixture

REAL_QUOTA = K.quota  # the harness replaces it with a fake; the offline start needs the real call

DNS_FAIL = requests.exceptions.ConnectionError(
    "HTTPSConnectionPool(host='api.kaggle.com', port=443): Max retries exceeded (Caused by NameResolutionError("
    "\"Failed to resolve 'api.kaggle.com' ([Errno 11001] getaddrinfo failed)\"))")


class OfflineApi:
    """A KaggleApi with a key whose network calls fail like the live start without Wi-Fi."""

    def get_config_value(self, name):
        return "prash" if name == "username" else None

    def build_kaggle_client(self):
        raise DNS_FAIL

    def kernels_status(self, ref):
        raise DNS_FAIL


def test_no_network_is_a_kaggle_error_saying_so():
    for exc in (DNS_FAIL, requests.exceptions.ConnectTimeout("t"), socket.gaierror(11001, "getaddrinfo failed")):
        def call(e=exc):
            raise e
        with pytest.raises(K.KaggleError, match="no internet"):
            K._timed(call)


def test_an_answer_from_kaggle_is_not_called_offline():
    """run_status reads a 404 for a notebook never pushed: it must stay an answer (UNKNOWN), not 'offline'."""
    class Api:
        def kernels_status(self, ref):
            raise requests.exceptions.HTTPError("404 Client Error: Not Found")
    assert K.run_status(Api(), "u/x") == ("UNKNOWN", "HTTPError: 404 Client Error: Not Found")
    with pytest.raises(ValueError):
        K._timed(lambda: (_ for _ in ()).throw(ValueError("a bug stays a bug")))


def test_readiness_without_network_is_a_problem_line(monkeypatch):
    monkeypatch.setattr(K, "has_key", lambda: True)
    r = K.readiness(api_factory=OfflineApi)                          # crashed with ConnectionError before
    assert r["ok"] is False and r["problem"] == "Kaggle cannot be reached (no internet?): working on this machine"
    assert r["user"] == "prash"


def test_readiness_never_raises(monkeypatch):
    monkeypatch.setattr(K, "has_key", lambda: True)

    def broken():
        raise RuntimeError("something new in the kaggle package")
    r = K.readiness(api_factory=broken)
    assert "could not be checked (RuntimeError" in r["problem"]


def test_the_chat_starts_offline_and_says_so(harness, monkeypatch, tmp_path, capsys):  # noqa: F811
    """The live start: a key on the machine, Kaggle wanted when needed, no Wi-Fi."""
    from app import backend
    key = tmp_path / "kaggle.json"
    key.write_text('{"username": "prash", "key": "k"}', encoding="utf-8")
    monkeypatch.setattr(K, "key_path", lambda: key)
    backend.save_prefs(kaggle_use="when-needed")
    monkeypatch.setattr(K, "client", OfflineApi)
    monkeypatch.setattr(K, "quota", REAL_QUOTA)
    Inputs.script = ["exit"]
    main._chat()                                                     # raised ConnectionError before the fix
    out = capsys.readouterr().out
    assert "Kaggle cannot be reached (no internet?)" in out


def test_an_unexpected_error_in_the_kaggle_check_never_stops_the_start(harness, monkeypatch, tmp_path, capsys):  # noqa: F811
    from app import backend
    key = tmp_path / "kaggle.json"
    key.write_text('{"username": "prash", "key": "k"}', encoding="utf-8")
    monkeypatch.setattr(K, "key_path", lambda: key)
    backend.save_prefs(kaggle_use="when-needed")

    def boom():
        raise RuntimeError("new failure")
    monkeypatch.setattr(K, "readiness", boom)
    Inputs.script = ["exit"]
    main._chat()
    assert "Kaggle check failed (RuntimeError); working on this machine" in capsys.readouterr().out

