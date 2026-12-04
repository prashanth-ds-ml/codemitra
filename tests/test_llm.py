"""Tests for app/llm.py cloud/local client construction."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import app.llm as llm


class TestGetLocalLlm:
    def test_uses_local_base_url(self, monkeypatch):
        captured = {}

        def fake_chat_ollama(**kwargs):
            captured.update(kwargs)
            return kwargs

        monkeypatch.setattr(llm, "SampledChatOllama", fake_chat_ollama)
        monkeypatch.setattr("app.config.get_model_facts", lambda name: {"capabilities": ("completion", "tools")})

        llm.get_local_llm("qwen3.5:latest", temperature=0.1, num_ctx=32768)  # no thinking: the given temperature

        assert captured["model"] == "qwen3.5:latest"
        assert captured["temperature"] == 0.1
        assert captured["num_ctx"] == 32768
        assert captured["base_url"] == "http://localhost:11434"
        assert "headers" not in captured["client_kwargs"]           # no API key: no auth header
        assert captured["client_kwargs"]["timeout"].read == llm.STREAM_STALL_S  # E-081: always a stall limit

    def test_thinking_models_get_reasoning_on_so_thinking_is_not_dropped(self, monkeypatch):
        """E-016: with reasoning unset, langchain-ollama drops a thinking model's reasoning; CodeMitra looked frozen."""
        captured = {}
        monkeypatch.setattr(llm, "SampledChatOllama", lambda **kw: captured.update(kw) or kw)
        monkeypatch.setattr("app.config.get_model_facts", lambda name: {"capabilities": ("completion", "tools", "thinking")})

        llm.get_local_llm("qwen3.5:4b")

        assert captured["reasoning"] is True

    def test_non_thinking_models_keep_their_default(self, monkeypatch):
        captured = {}
        monkeypatch.setattr(llm, "SampledChatOllama", lambda **kw: captured.update(kw) or kw)
        monkeypatch.setattr("app.config.get_model_facts", lambda name: {"capabilities": ("completion", "tools")})

        llm.get_local_llm("llama3.1:8b")

        assert "reasoning" not in captured




class TestProbeOllama:
    def test_reports_connected_with_model_count(self, monkeypatch):
        class FakeResponse:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self):
                return b'{"models":[{"name":"qwen3:8b"},{"name":"qwen2.5-coder:14b"}]}'

        monkeypatch.setattr(llm.request, "urlopen", lambda *args, **kwargs: FakeResponse())

        ok, message = llm.probe_ollama()

        assert ok is True
        assert "2 local models" in message

    def test_reports_unavailable_on_url_error(self, monkeypatch):
        monkeypatch.setattr(
            llm.request,
            "urlopen",
            lambda *args, **kwargs: (_ for _ in ()).throw(llm.error.URLError("connection refused")),
        )

        ok, message = llm.probe_ollama()

        assert ok is False
        assert "Unavailable" in message


class TestSamplingProfile:
    """D-094 A1/A2 (E-200): thinking calls at temperature 0.2 looped to the output cap; Qwen's coding profile is sent."""

    @staticmethod
    def options(m):
        from langchain_core.messages import HumanMessage
        return m._chat_params([HumanMessage("hi")])["options"]

    def test_thinking_calls_get_qwens_coding_profile(self, monkeypatch):
        monkeypatch.setattr("app.config.get_model_facts", lambda name: {"capabilities": ("tools", "thinking")})
        opts = self.options(llm.get_local_llm("qwen3.5:latest"))
        assert opts["temperature"] == 0.6 and opts["top_p"] == 0.95 and opts["top_k"] == 20
        assert opts["min_p"] == 0.0
        assert opts["presence_penalty"] == 0.0  # sent, so Ollama's stored 1.5 does not apply

    def test_calls_without_thinking_keep_their_temperature(self):
        opts = self.options(llm.get_local_llm("qwen3.5:latest", temperature=0.3, reasoning=False))
        assert opts["temperature"] == 0.3
        assert "presence_penalty" not in opts and "top_k" not in opts

    def test_model_profile_sends_no_sampling_so_ollamas_stored_settings_apply(self):
        opts = self.options(llm.get_local_llm("qwen3.5:latest", reasoning=True, sampling="model"))
        assert not {"temperature", "top_p", "top_k", "presence_penalty"} & set(opts)

    def test_fixed_profile_is_the_old_behaviour(self):
        opts = self.options(llm.get_local_llm("qwen3.5:latest", reasoning=True, sampling="fixed"))
        assert opts["temperature"] == 0.2 and "presence_penalty" not in opts

    def test_remote_models_get_the_profile_too(self):
        m = llm.get_llm("qwen3.5:latest", base_url="https://example.com/t", reasoning=True, sampling="coding")
        assert isinstance(m, llm.RemoteChatOllama)
        assert self.options(m)["presence_penalty"] == 0.0

    def test_unknown_profile_is_refused(self):
        import pytest
        with pytest.raises(ValueError):
            llm.get_local_llm("qwen3.5:latest", reasoning=True, sampling="hot")
