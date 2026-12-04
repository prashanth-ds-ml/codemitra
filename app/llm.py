from __future__ import annotations

import json
import os
from urllib import error, request

from langchain_ollama import ChatOllama

_LOCAL_BASE_URL = "http://localhost:11434"


def _make_client_kwargs(api_key: str | None = None) -> dict | None:
    api_key = (api_key or os.getenv("OLLAMA_API_KEY", "")).strip()
    if not api_key:
        return None
    return {"headers": {"Authorization": f"Bearer {api_key}"}}


def get_llm(
    model: str,
    temperature: float = 0.2,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    num_ctx: int | None = None,
    num_gpu: int | None = None,
    num_predict: int | None = None,
    reasoning: bool | None = None,
    keep_alive: str | None = None,
    sampling: str | None = None,
) -> ChatOllama:
    """Return a ChatOllama instance for the given model name. `sampling`: a profile name (see sampling_kwargs)."""
    kwargs = {
        "model": model,
        "temperature": temperature,
    }
    if num_ctx:
        kwargs["num_ctx"] = num_ctx
    if num_gpu is not None:
        kwargs["num_gpu"] = num_gpu
    if num_predict is not None:
        kwargs["num_predict"] = num_predict
    if base_url:
        kwargs["base_url"] = base_url
    if reasoning is not None:
        kwargs["reasoning"] = reasoning
    if keep_alive:
        kwargs["keep_alive"] = keep_alive
    if sampling is not None:
        kwargs.update(sampling_kwargs(sampling, temperature))
    kwargs["client_kwargs"] = {**(_make_client_kwargs(api_key) or {}), "timeout": stream_timeout()}
    return (RemoteChatOllama if is_remote_url(base_url) else SampledChatOllama)(**kwargs)


# D-094 A1 (E-200): Qwen3.5-9B model card, "Best Practices", thinking mode for precise coding. The old 0.2 is near
# greedy, which Qwen warns causes endless repetition; presence_penalty 0 is sent so Ollama's stored 1.5 does not apply
# (Ollama looks back only repeat_last_n = 64 tokens anyway, too short to stop a repeated paragraph).
CODING_SAMPLING = {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "extra_options": {"min_p": 0.0,
                                                                                         "presence_penalty": 0.0}}


def sampling_kwargs(sampling: str, temperature: float | None) -> dict:
    """ChatOllama fields for a sampling profile: "coding" = CODING_SAMPLING; "model" = send none of them, so the
    model's own stored settings apply (Ollama's qwen3.5: temperature 1, presence_penalty 1.5); "fixed" = the caller's
    temperature only (the behaviour before D-094)."""
    if sampling == "coding":
        return {k: (dict(v) if isinstance(v, dict) else v) for k, v in CODING_SAMPLING.items()}
    if sampling == "model":
        return {"temperature": None}
    if sampling == "fixed":
        return {"temperature": temperature}
    raise ValueError(f"unknown sampling profile {sampling!r} (coding, model, fixed)")


class SampledChatOllama(ChatOllama):
    """ChatOllama plus `extra_options`: Ollama options ChatOllama has no field for (min_p, presence_penalty), added to
    every request's options."""
    extra_options: dict | None = None

    def _chat_params(self, messages, stop=None, **kwargs):
        params = super()._chat_params(messages, stop=stop, **kwargs)
        if self.extra_options:
            params["options"] = {**self.extra_options, **(params.get("options") or {})}
        return params


REDACTED = "[REDACTED_SECRET]"


def is_remote_url(url: str | None) -> bool:
    """The model answers from another machine (a Kaggle tunnel, a server), not this one."""
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower() if url else ""
    return bool(host) and host not in ("localhost", "127.0.0.1", "::1", "0.0.0.0")


def redact(text: str) -> str:
    """Keys and tokens in `text` (scrub.secret_spans: known token formats, Bearer values, UPPER_CASE .env lines)
    replaced by [REDACTED_SECRET]."""
    from app.core.scrub import secret_spans
    spans = secret_spans(text) if text else []
    for s in reversed(spans):
        text = text[:s["start"]] + REDACTED + text[s["end"]:]
    return text


class RemoteChatOllama(SampledChatOllama):
    """E-194: a model on another machine. PIIMiddleware covered only the solve loop's last message and tool results;
    the system prompt (me.md, project memory), commit diffs, compaction and memory updates went out as they were.
    Here every message is redacted at the one place all of them pass, just before the request is built."""

    def _convert_messages_to_ollama_messages(self, messages):
        out = super()._convert_messages_to_ollama_messages(messages)
        for m in out:
            if isinstance(m.get("content"), str):
                m["content"] = redact(m["content"])
        return out


# E-081 (must-have 13): a model stream with no read timeout waited forever when Ollama or the Kaggle tunnel stalled.
# The read limit is the longest gap between two pieces of the reply (the first piece included: loading the model and
# reading a long prompt on the laptop can take minutes), not the length of the whole answer.
STREAM_STALL_S = 300
CONNECT_S = 10


def stream_timeout():
    import httpx
    return httpx.Timeout(STREAM_STALL_S, connect=CONNECT_S)


STALL_MAX_S = 1200


def stall_for(tokens_per_s: float | None) -> int:
    """E-141: how long a laptop call may send nothing. Ollama sends a tool call only when it is complete, so a whole
    file in one call is silent until done: allow the longest reply (MAX_OUTPUT_TOKENS) at this machine's measured
    speed, with a margin; never less than STREAM_STALL_S, never more than STALL_MAX_S. Unknown speed: STREAM_STALL_S."""
    if not tokens_per_s or tokens_per_s <= 0:
        return STREAM_STALL_S
    return int(min(STALL_MAX_S, max(STREAM_STALL_S, 1.3 * MAX_OUTPUT_TOKENS / tokens_per_s)))


def set_stall(llm, seconds: float) -> bool:
    """Change the read timeout of an existing ChatOllama's HTTP client (it is fixed when the client is made)."""
    import httpx
    try:
        llm._client._client.timeout = httpx.Timeout(seconds, connect=CONNECT_S)
        return True
    except AttributeError:
        return False


def is_stalled(exc: BaseException) -> bool:
    """The model sent nothing for STREAM_STALL_S (httpx's read timeout), not a broken connection."""
    return type(exc).__name__ in ("ReadTimeout", "TimeoutException")


# E-099 (2026-11-11): with no output cap a looping small model generated 18,400 tokens for 36 minutes and every
# later request queued behind it. A long answer or a big file is far below this; thinking counts too.
MAX_OUTPUT_TOKENS = 8192


def get_local_llm(
    model: str,
    temperature: float = 0.2,
    *,
    base_url: str | None = None,
    num_ctx: int | None = None,
    num_gpu: int | None = None,
    num_predict: int | None = None,
    reasoning: bool | None | str = "auto",
    keep_alive: str | None = None,
    sampling: str = "auto",
) -> ChatOllama:
    """Return a client for the local Ollama daemon. `keep_alive` ("30m"): how long Ollama keeps the model loaded
    after a call (default: Ollama's own, 5 min).

    sampling (D-094 A2): "auto" = Qwen's coding profile when the model thinks (temperature 0.2 with thinking on looped,
    E-200), the given temperature when it does not; or a profile name for sampling_kwargs.

    reasoning="auto" turns thinking on for models that report the `thinking` capability, so the model's reasoning
    arrives separately (shown as the thinking line) instead of being dropped by langchain-ollama (E-016).
    """
    if reasoning == "auto":
        reasoning = model_supports_thinking(model)
    if sampling == "auto":
        sampling = "coding" if reasoning is True else "fixed"
    return get_llm(
        model,
        temperature,
        base_url=base_url or _LOCAL_BASE_URL,
        num_ctx=num_ctx,
        num_gpu=num_gpu,
        num_predict=num_predict if num_predict is not None else MAX_OUTPUT_TOKENS,
        reasoning=reasoning,
        keep_alive=keep_alive,
        sampling=sampling,
    )


def thinking_setting(value) -> bool | str:
    """codemitra.toml `thinking`: "on" -> think, "off" -> no thinking (faster), anything else -> auto (on for models
    that support it). D-020."""
    v = str(value or "auto").strip().lower()
    if v in ("on", "true", "yes"):
        return True
    if v in ("off", "false", "no"):
        return False
    return "auto"


def model_supports_thinking(model: str) -> bool | None:
    """True for thinking models, None (model default) when unknown or not a thinking model."""
    try:
        from app import config

        facts = config.get_model_facts(model)
    except Exception:
        return None
    if facts and "thinking" in (facts.get("capabilities") or ()):
        return True
    return None




# Legacy aliases kept for any existing call sites




def probe_ollama(base_url: str | None = None, timeout: float = 2.0) -> tuple[bool, str]:
    """Check whether the Ollama HTTP API is reachable."""
    target = (base_url or _LOCAL_BASE_URL).rstrip("/")
    try:
        with request.urlopen(f"{target}/api/tags", timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8") or "{}")
    except error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        return False, f"Unavailable: {reason}"
    except Exception as exc:
        return False, f"Unavailable: {exc}"

    models = payload.get("models") or []
    count = len(models)
    label = "model" if count == 1 else "models"
    return True, f"Connected: {count} local {label} detected"
